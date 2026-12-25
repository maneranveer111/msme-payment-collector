"""CLI for maintaining RBI Bank Rate entries in interest_rates.

Usage (from backend/):
    python scripts/interest_rates.py list
    python scripts/interest_rates.py add --date 2027-02-01 --bank-rate 6.00 --source "RBI press release 01 Feb 2027" [--verified]
    python scripts/interest_rates.py verify --date 2026-12-04 --source "RBI press release 04 Dec 2026"
    python scripts/interest_rates.py verify-all --confirm-checked-against-rbi
    python scripts/interest_rates.py correct --date 2026-12-04 --bank-rate 6.00 --note "Corrected typo"
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

# Allow running directly as `python scripts/interest_rates.py` from backend/
_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.db.session import get_session_factory  # noqa: E402
from app.models.interest_rate import InterestRate, InterestRateChange  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")


def _today_ist() -> date:
    return datetime.now(IST).date()


def _parse_date(raw: str) -> date:
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid date '{raw}'. Expected YYYY-MM-DD.") from exc


def _parse_bank_rate(raw: str) -> Decimal:
    try:
        val = Decimal(raw.strip())
    except InvalidOperation as exc:
        raise ValueError(f"Invalid bank rate '{raw}'.") from exc
    if not val.is_finite():
        raise ValueError(f"Invalid bank rate '{raw}'.")
    exp = val.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        raise ValueError("Bank rate must have at most 2 decimal places.")
    if val <= Decimal("0") or val > Decimal("25"):
        raise ValueError("Bank rate must be > 0 and <= 25.")
    return val.quantize(Decimal("0.01"))


def _rate_snapshot(row: InterestRate) -> dict[str, object]:
    return {
        "effective_from": row.effective_from.isoformat(),
        "bank_rate": f"{row.bank_rate:.2f}",
        "source": row.source,
        "verified": row.verified,
    }


def _print_table(rows: list[InterestRate]) -> None:
    print(f"{'Date':<12} {'Bank Rate':>10} {'Annual (3x)':>12} {'Verified':<9} Source")
    print("-" * 78)
    for r in rows:
        annual = (r.bank_rate * Decimal("3")).quantize(Decimal("0.01"))
        ver = "yes" if r.verified else "no"
        print(
            f"{r.effective_from.isoformat():<12} "
            f"{r.bank_rate:>9.2f}% "
            f"{annual:>11.2f}% "
            f"{ver:<9} "
            f"{r.source}"
        )


def _cmd_list(db: Session) -> int:
    rows = list(
        db.scalars(select(InterestRate).order_by(InterestRate.effective_from.asc())).all()
    )
    _print_table(rows)
    return 0


def _cmd_add(
    db: Session,
    *,
    date_str: str,
    bank_rate_str: str,
    source: str,
    verified: bool,
) -> int:
    eff_date = _parse_date(date_str)
    max_date = _today_ist() + timedelta(days=14)
    if eff_date > max_date:
        raise ValueError(
            f"Date {eff_date.isoformat()} cannot be more than 14 days in the future."
        )
    rate = _parse_bank_rate(bank_rate_str)
    src = source.strip()
    if not src:
        raise ValueError("Source is required.")

    existing = db.scalar(
        select(InterestRate).where(InterestRate.effective_from == eff_date)
    )
    if existing is not None:
        raise ValueError(
            f"Rate for {eff_date.isoformat()} already exists; use 'correct' instead."
        )

    new_row = InterestRate(
        effective_from=eff_date,
        bank_rate=rate,
        source=src,
        verified=verified,
    )
    db.add(new_row)
    db.flush()
    db.add(
        InterestRateChange(
            rate_id=new_row.id,
            action="add",
            old_values=None,
            new_values=_rate_snapshot(new_row),
            note=None,
            changed_by="cli",
        )
    )
    db.commit()
    print(f"Added rate {eff_date.isoformat()}: {rate:.2f}% (verified={verified})")
    return 0


def _cmd_verify(db: Session, *, date_str: str, source: str) -> int:
    eff_date = _parse_date(date_str)
    src = source.strip()
    if not src:
        raise ValueError("Source is required.")

    row = db.scalar(
        select(InterestRate).where(InterestRate.effective_from == eff_date)
    )
    if row is None:
        raise ValueError(f"No rate found for {eff_date.isoformat()}.")

    old_vals = _rate_snapshot(row)
    row.verified = True
    row.source = src
    db.add(
        InterestRateChange(
            rate_id=row.id,
            action="verify",
            old_values=old_vals,
            new_values=_rate_snapshot(row),
            note=None,
            changed_by="cli",
        )
    )
    db.commit()
    print(f"Verified rate {eff_date.isoformat()} ({row.bank_rate:.2f}%)")
    return 0


def _cmd_verify_all(db: Session, *, confirm: bool) -> int:
    if not confirm:
        raise ValueError(
            "Refusing to verify all rows without --confirm-checked-against-rbi."
        )

    rows = list(
        db.scalars(
            select(InterestRate)
            .where(InterestRate.verified.is_(False))
            .order_by(InterestRate.effective_from.asc())
        ).all()
    )
    if not rows:
        print("No unverified interest rates found.")
        return 0

    print("Unverified rows to mark as verified:")
    _print_table(rows)
    for row in rows:
        old_vals = _rate_snapshot(row)
        row.verified = True
        db.add(
            InterestRateChange(
                rate_id=row.id,
                action="verify",
                old_values=old_vals,
                new_values=_rate_snapshot(row),
                note="verify-all --confirm-checked-against-rbi",
                changed_by="cli",
            )
        )
    db.commit()
    print(f"Marked {len(rows)} row(s) as verified.")
    return 0


def _cmd_correct(
    db: Session,
    *,
    date_str: str,
    bank_rate_str: str,
    note: str,
) -> int:
    eff_date = _parse_date(date_str)
    rate = _parse_bank_rate(bank_rate_str)
    clean_note = note.strip()
    if not clean_note:
        raise ValueError("--note is required when correcting a rate.")

    row = db.scalar(
        select(InterestRate).where(InterestRate.effective_from == eff_date)
    )
    if row is None:
        raise ValueError(f"No rate found for {eff_date.isoformat()}.")

    old_vals = _rate_snapshot(row)
    row.bank_rate = rate
    db.add(
        InterestRateChange(
            rate_id=row.id,
            action="correct",
            old_values=old_vals,
            new_values=_rate_snapshot(row),
            note=clean_note,
            changed_by="cli",
        )
    )
    db.commit()
    print(f"Corrected {eff_date.isoformat()} from {old_vals['bank_rate']}% to {rate:.2f}%.")
    print(
        "WARNING: Existing interest figures and any frozen claim snapshots are NOT "
        "recalculated automatically (claim snapshots stay frozen by design)."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Maintain RBI Bank Rate table.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="List all interest rate rows.")

    p_add = sub.add_parser("add", help="Add a new bank rate row.")
    p_add.add_argument("--date", required=True, help="Effective date YYYY-MM-DD")
    p_add.add_argument("--bank-rate", required=True, help="Bank rate percentage (e.g. 6.00)")
    p_add.add_argument("--source", required=True, help="Source description / RBI release")
    p_add.add_argument("--verified", action="store_true", help="Mark as verified")

    p_ver = sub.add_parser("verify", help="Mark a rate row as verified.")
    p_ver.add_argument("--date", required=True, help="Effective date YYYY-MM-DD")
    p_ver.add_argument("--source", required=True, help="RBI source reference")

    p_vall = sub.add_parser("verify-all", help="Mark all unverified rows as verified.")
    p_vall.add_argument(
        "--confirm-checked-against-rbi",
        action="store_true",
        help="Required confirmation flag",
    )

    p_cor = sub.add_parser("correct", help="Correct an existing rate row.")
    p_cor.add_argument("--date", required=True, help="Effective date YYYY-MM-DD")
    p_cor.add_argument("--bank-rate", required=True, help="Corrected bank rate percentage")
    p_cor.add_argument("--note", required=True, help="Reason for correction")

    return parser


def main(
    argv: list[str] | None = None,
    session_factory: Callable[[], Session] | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    db = session_factory() if session_factory is not None else get_session_factory()()
    owns_session = session_factory is None

    try:
        if args.command == "list":
            return _cmd_list(db)
        if args.command == "add":
            return _cmd_add(
                db,
                date_str=args.date,
                bank_rate_str=args.bank_rate,
                source=args.source,
                verified=args.verified,
            )
        if args.command == "verify":
            return _cmd_verify(db, date_str=args.date, source=args.source)
        if args.command == "verify-all":
            return _cmd_verify_all(db, confirm=args.confirm_checked_against_rbi)
        if args.command == "correct":
            return _cmd_correct(
                db,
                date_str=args.date,
                bank_rate_str=args.bank_rate,
                note=args.note,
            )
        return 1
    except ValueError as exc:
        db.rollback()
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    finally:
        if owns_session:
            db.close()


if __name__ == "__main__":
    raise SystemExit(main())
