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

    buyer_confirmed_dates = [
        e.occurred_on for e in events if e.kind == "buyer_confirmed"
    ]
    buyer_confirmed_on = max(buyer_confirmed_dates) if buyer_confirmed_dates else None

    objection_dates = [
        e.occurred_on for e in events if e.kind == "objection_raised"
    ]
    objection_on = min(objection_dates) if objection_dates else None

    objection_removed_on: date | None = None
    if objection_on is not None:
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


def derive_invoice_dates_and_status(
    db: Session, invoice: Invoice, as_of: date
) -> tuple[date | None, date | None, date | None, InvoiceStatus]:
    """Load acceptance events and derive acceptance_date, appointed_day, interest_start, status."""
    events = (
        db.execute(
            select(AcceptanceEvent).where(
                AcceptanceEvent.business_id == invoice.business_id,
                AcceptanceEvent.invoice_id == invoice.id,
            )
        )
        .scalars()
        .all()
    )
    acc_date = resolve_acceptance_date(invoice, list(events))
    app_day = (
        domain_appointed_day(
            acc_date,
            has_written_agreement=invoice.has_written_agreement,
            agreed_days=invoice.agreed_days,
        )
        if acc_date is not None
        else None
    )
    int_start = domain_interest_start(app_day) if app_day is not None else None

    # Payments & disputes do not exist yet; treat paid_total as 0 and has_open_dispute as False.
    paid_total = Decimal("0.00")
    balance_due = invoice.total_amount - paid_total
    status_val = derive_status(
        confirmed=invoice.confirmed_at is not None,
        cancelled=invoice.cancelled_at is not None,
        acceptance_date=acc_date,
        appointed_day=app_day,
        as_of=as_of,
        balance_due=balance_due,
        paid_total=paid_total,
        has_open_dispute=False,
    )
    return acc_date, app_day, int_start, status_val
