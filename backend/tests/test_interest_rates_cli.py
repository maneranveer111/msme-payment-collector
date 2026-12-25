from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.models.interest_rate import InterestRate, InterestRateChange
from scripts.interest_rates import main as cli_main


def test_interest_rates_cli_list_format(db_session, capsys):
    rc = cli_main(["list"], session_factory=lambda: db_session)
    assert rc == 0
    out = capsys.readouterr().out
    assert "Date" in out
    assert "Annual (3x)" in out
    assert "2026-12-04" in out
    assert "6.25%" in out
    assert "18.75%" in out


def test_interest_rates_cli_add_and_duplicate_refused(db_session, capsys):
    rc = cli_main(
        [
            "add",
            "--date",
            "2025-05-01",
            "--bank-rate",
            "6.00",
            "--source",
            "RBI press release 01 May 2025",
            "--verified",
        ],
        session_factory=lambda: db_session,
    )
    assert rc == 0

    row = db_session.scalar(
        select(InterestRate).where(InterestRate.effective_from == date(2025, 5, 1))
    )
    assert row is not None
    assert row.bank_rate == Decimal("6.00")
    assert row.verified is True

    change = db_session.scalar(
        select(InterestRateChange).where(
            InterestRateChange.rate_id == row.id,
            InterestRateChange.action == "add",
        )
    )
    assert change is not None
    assert change.new_values["bank_rate"] == "6.00"

    # Duplicate refused
    capsys.readouterr()
    rc_dup = cli_main(
        [
            "add",
            "--date",
            "2025-05-01",
            "--bank-rate",
            "6.10",
            "--source",
            "Duplicate",
        ],
        session_factory=lambda: db_session,
    )
    assert rc_dup == 2
    assert "correct" in capsys.readouterr().err


def test_interest_rates_cli_bounds_and_future_limit(db_session, capsys):
    for bad_rate in ["0", "-1.00", "25.01", "6.123"]:
        rc = cli_main(
            [
                "add",
                "--date",
                "2026-12-11",
                "--bank-rate",
                bad_rate,
                "--source",
                "Test",
            ],
            session_factory=lambda: db_session,
        )
        assert rc == 2

    far_future = (date.today() + timedelta(days=30)).isoformat()
    rc_future = cli_main(
        [
            "add",
            "--date",
            far_future,
            "--bank-rate",
            "6.00",
            "--source",
            "Future",
        ],
        session_factory=lambda: db_session,
    )
    assert rc_future == 2
    assert "14 days" in capsys.readouterr().err


def test_interest_rates_cli_verify_and_verify_all(db_session, capsys):
    rc = cli_main(
        [
            "verify",
            "--date",
            "2026-12-04",
            "--source",
            "RBI press release 04 Dec 2026",
        ],
        session_factory=lambda: db_session,
    )
    assert rc == 0
    row = db_session.scalar(
        select(InterestRate).where(InterestRate.effective_from == date(2026, 12, 4))
    )
    assert row is not None and row.verified is True

    # verify-all without confirmation flag refuses
    rc_noflag = cli_main(["verify-all"], session_factory=lambda: db_session)
    assert rc_noflag == 2
    assert "--confirm-checked-against-rbi" in capsys.readouterr().err

    # verify-all with flag marks remaining unverified rows
    rc_ok = cli_main(
        ["verify-all", "--confirm-checked-against-rbi"],
        session_factory=lambda: db_session,
    )
    assert rc_ok == 0
    unverified = db_session.scalars(
        select(InterestRate).where(InterestRate.verified.is_(False))
    ).all()
    assert unverified == []


def test_interest_rates_cli_correct_and_append_only_log(db_session, capsys):
    # Empty note refused
    rc_nonote = cli_main(
        [
            "correct",
            "--date",
            "2026-12-04",
            "--bank-rate",
            "6.50",
            "--note",
            "   ",
        ],
        session_factory=lambda: db_session,
    )
    assert rc_nonote == 2

    capsys.readouterr()
    rc = cli_main(
        [
            "correct",
            "--date",
            "2026-12-04",
            "--bank-rate",
            "6.50",
            "--note",
            "Fix seeded typo",
        ],
        session_factory=lambda: db_session,
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "frozen claim snapshots" in out

    change = db_session.scalar(
        select(InterestRateChange).where(InterestRateChange.action == "correct")
    )
    assert change is not None
    assert change.old_values is not None
    assert change.new_values["bank_rate"] == "6.50"
    assert change.note == "Fix seeded typo"

    # Append-only trigger rejects UPDATE and DELETE on interest_rate_changes
    with pytest.raises(DBAPIError):
        db_session.execute(
            text("UPDATE interest_rate_changes SET note = 'tampered' WHERE id = :id"),
            {"id": change.id},
        )
    db_session.rollback()

    with pytest.raises(DBAPIError):
        db_session.execute(
            text("DELETE FROM interest_rate_changes WHERE id = :id"),
            {"id": change.id},
        )
    db_session.rollback()

    # Restore seeded rate so other tests in the worker see 6.25%
    db_session.execute(
        text(
            "UPDATE interest_rates SET bank_rate = 6.25, verified = false WHERE effective_from = :d"
        ),
        {"d": date(2026, 12, 4)},
    )
    db_session.commit()
