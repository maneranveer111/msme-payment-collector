import uuid
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.dates import acceptance_date as domain_acceptance_date
from app.domain.dates import appointed_day as domain_appointed_day
from app.domain.dates import interest_start as domain_interest_start
from app.domain.eligibility import Eligibility, check_eligibility
from app.domain.lifecycle import InvoiceStatus, derive_status
from app.models.acceptance import AcceptanceEvent
from app.models.business import Business
from app.models.dispute import Dispute
from app.models.invoice import Invoice

IST = ZoneInfo("Asia/Kolkata")


def today_ist() -> date:
    """Return today's calendar date in Asia/Kolkata."""
    return datetime.now(IST).date()


def compute_financial_year(invoice_date: date) -> str:
    """Compute Indian financial year (April-March) in 'YYYY-YY' format."""
    start_year = invoice_date.year if invoice_date.month >= 4 else invoice_date.year - 1
    return f"{start_year}-{(start_year + 1) % 100:02d}"


def resolve_acceptance_date(
    invoice: Invoice, events: list[AcceptanceEvent]
) -> date | None:
    """Derive acceptance date using domain acceptance_date() and stored events."""
    delivery_dt = invoice.delivery_date or invoice.supply_date

    objection_dates = [
        e.occurred_on for e in events if e.kind == "objection_raised"
    ]
    objection_on = min(objection_dates) if objection_dates else None

    buyer_confirmed_on: date | None = None
    objection_removed_on: date | None = None
    if objection_on is not None:
        if 0 <= (objection_on - delivery_dt).days <= 15:
            buyer_confirmed_dates = [
                e.occurred_on
                for e in events
                if e.kind == "buyer_confirmed" and e.occurred_on >= objection_on
            ]
            if buyer_confirmed_dates:
                buyer_confirmed_on = min(buyer_confirmed_dates)
        removal_dates = [
            e.occurred_on
            for e in events
            if e.kind == "objection_removed" and e.occurred_on >= objection_on
        ]
        if removal_dates:
            objection_removed_on = max(removal_dates)

    return domain_acceptance_date(
        delivery_date=delivery_dt,
        buyer_confirmed_on=buyer_confirmed_on,
        objection_on=objection_on,
        objection_removed_on=objection_removed_on,
    )


def compute_invoice_eligibility(
    business: Business, invoice: Invoice
) -> tuple[Eligibility, list[str]]:
    """Compute MSMED eligibility using domain check_eligibility()."""
    if business.udyam_date is None:
        return (
            Eligibility.LIKELY_NOT_ELIGIBLE,
            ["Business Udyam registration date is not set."],
        )
    contract_dt = invoice.contract_date or invoice.po_date
    return check_eligibility(
        enterprise_class=business.enterprise_class,
        activity=business.activity,
        udyam_date=business.udyam_date,
        supply_date=invoice.supply_date,
        contract_date=contract_dt,
    )


def open_disputed_amount_for_invoice(
    db: Session, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> Decimal:
    """Sum of open disputed amounts for an invoice."""
    from sqlalchemy import func

    total = db.execute(
        select(func.coalesce(func.sum(Dispute.disputed_amount), 0)).where(
            Dispute.business_id == business_id,
            Dispute.invoice_id == invoice_id,
            Dispute.status == "open",
        )
    ).scalar_one()
    return Decimal(str(total)).quantize(Decimal("0.01"))
