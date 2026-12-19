from datetime import date
from decimal import Decimal
from enum import Enum


class InvoiceStatus(str, Enum):
    DRAFT = "DRAFT"
    AWAITING_ACCEPTANCE = "AWAITING_ACCEPTANCE"
    ACCEPTED_NOT_DUE = "ACCEPTED_NOT_DUE"
    OVERDUE = "OVERDUE"
    PART_PAID = "PART_PAID"
    DISPUTED = "DISPUTED"
    SETTLED = "SETTLED"
    CANCELLED = "CANCELLED"


def derive_status(
    confirmed: bool,
    cancelled: bool,
    acceptance_date: date | None,
    appointed_day: date | None,
    as_of: date,
    balance_due: Decimal,
    paid_total: Decimal,
    has_open_dispute: bool,
) -> InvoiceStatus:
    """Derive the current lifecycle status of an invoice from stored facts."""
    if cancelled:
        return InvoiceStatus.CANCELLED
    if not confirmed:
        return InvoiceStatus.DRAFT
    if balance_due <= Decimal("0"):
        return InvoiceStatus.SETTLED
    if has_open_dispute:
        return InvoiceStatus.DISPUTED
    if acceptance_date is None or appointed_day is None:
        return InvoiceStatus.AWAITING_ACCEPTANCE
    if paid_total > Decimal("0") and balance_due > Decimal("0"):
        return InvoiceStatus.PART_PAID
    if as_of > appointed_day:
        return InvoiceStatus.OVERDUE
    return InvoiceStatus.ACCEPTED_NOT_DUE
