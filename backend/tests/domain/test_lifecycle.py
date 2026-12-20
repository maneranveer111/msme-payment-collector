from datetime import date
from decimal import Decimal

from app.domain.lifecycle import InvoiceStatus, derive_status


def test_derive_status_cancelled_takes_highest_precedence() -> None:
    assert (
        derive_status(
            confirmed=True,
            cancelled=True,
            acceptance_date=date(2026, 8, 1),
            appointed_day=date(2026, 9, 15),
            as_of=date(2026, 10, 1),
            balance_due=Decimal("0.00"),
            paid_total=Decimal("100.00"),
            has_open_dispute=True,
        )
        == InvoiceStatus.CANCELLED
    )


def test_derive_status_draft_beats_settled_and_disputed() -> None:
    assert (
        derive_status(
            confirmed=False,
            cancelled=False,
            acceptance_date=None,
            appointed_day=None,
            as_of=date(2026, 10, 1),
            balance_due=Decimal("0.00"),
            paid_total=Decimal("0.00"),
            has_open_dispute=True,
        )
        == InvoiceStatus.DRAFT
    )


def test_derive_status_settled_beats_disputed_and_overdue() -> None:
    assert (
        derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=date(2026, 8, 1),
            appointed_day=date(2026, 9, 15),
            as_of=date(2026, 10, 1),
            balance_due=Decimal("0.00"),
            paid_total=Decimal("1000.00"),
            has_open_dispute=True,
        )
        == InvoiceStatus.SETTLED
    )


def test_derive_status_disputed_beats_awaiting_acceptance_part_paid_and_overdue() -> None:
    assert (
        derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=None,
            appointed_day=None,
            as_of=date(2026, 10, 1),
            balance_due=Decimal("500.00"),
            paid_total=Decimal("500.00"),
            has_open_dispute=True,
        )
        == InvoiceStatus.DISPUTED
    )


def test_derive_status_awaiting_acceptance_beats_part_paid() -> None:
    assert (
        derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=None,
            appointed_day=None,
            as_of=date(2026, 10, 1),
            balance_due=Decimal("500.00"),
            paid_total=Decimal("500.00"),
            has_open_dispute=False,
        )
        == InvoiceStatus.AWAITING_ACCEPTANCE
    )


def test_derive_status_part_paid_beats_overdue() -> None:
    assert (
        derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=date(2026, 8, 1),
            appointed_day=date(2026, 9, 15),
            as_of=date(2026, 10, 1),
            balance_due=Decimal("500.00"),
            paid_total=Decimal("500.00"),
            has_open_dispute=False,
        )
        == InvoiceStatus.PART_PAID
    )


def test_derive_status_overdue_when_as_of_after_appointed_day() -> None:
    assert (
        derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=date(2026, 8, 1),
            appointed_day=date(2026, 9, 15),
            as_of=date(2026, 9, 16),
            balance_due=Decimal("1000.00"),
            paid_total=Decimal("0.00"),
            has_open_dispute=False,
        )
        == InvoiceStatus.OVERDUE
    )


def test_derive_status_accepted_not_due_on_appointed_day() -> None:
    assert (
        derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=date(2026, 8, 1),
            appointed_day=date(2026, 9, 15),
            as_of=date(2026, 9, 15),
            balance_due=Decimal("1000.00"),
            paid_total=Decimal("0.00"),
            has_open_dispute=False,
        )
        == InvoiceStatus.ACCEPTED_NOT_DUE
    )


def test_derive_status_settled_beats_written_off_and_claim_filed() -> None:
    assert (
        derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=date(2026, 8, 1),
            appointed_day=date(2026, 9, 15),
            as_of=date(2026, 10, 1),
            balance_due=Decimal("0.00"),
            paid_total=Decimal("1000.00"),
            has_open_dispute=False,
            written_off=True,
            claim_filed=True,
        )
        == InvoiceStatus.SETTLED
    )


def test_derive_status_written_off_beats_claim_filed_and_disputed() -> None:
    assert (
        derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=date(2026, 8, 1),
            appointed_day=date(2026, 9, 15),
            as_of=date(2026, 10, 1),
            balance_due=Decimal("500.00"),
            paid_total=Decimal("0.00"),
            has_open_dispute=True,
            written_off=True,
            claim_filed=True,
        )
        == InvoiceStatus.WRITTEN_OFF
    )


def test_derive_status_claim_filed_beats_disputed_and_overdue() -> None:
    assert (
        derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=date(2026, 8, 1),
            appointed_day=date(2026, 9, 15),
            as_of=date(2026, 10, 1),
            balance_due=Decimal("500.00"),
            paid_total=Decimal("0.00"),
            has_open_dispute=True,
            written_off=False,
            claim_filed=True,
        )
        == InvoiceStatus.CLAIM_FILED
    )
