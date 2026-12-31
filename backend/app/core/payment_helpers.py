import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.invoice_helpers import resolve_acceptance_date
from app.core.rates_loader import load_rate_table
from app.domain.dates import appointed_day as domain_appointed_day
from app.domain.dates import interest_start as domain_interest_start
from app.domain.interest import PartialPeriodMethod
from app.domain.ledger import (
    LedgerEvent,
    LedgerEventKind,
    LedgerResult,
    PaymentOrder,
    compute_ledger,
)
from app.domain.lifecycle import InvoiceStatus, derive_status
from app.models.acceptance import AcceptanceEvent
from app.models.claim import Claim, ClaimInvoice, InvoiceWriteOff
from app.models.dispute import Dispute
from app.models.invoice import Invoice
from app.models.payment import (
    Adjustment,
    AdjustmentVoid,
    Payment,
    PaymentAllocation,
    PaymentEvent,
)


class DerivedPaymentState(str, Enum):
    RECEIVED = "RECEIVED"
    DEPOSITED = "DEPOSITED"
    EFFECTIVE = "EFFECTIVE"
    BOUNCED = "BOUNCED"
    REVERSED = "REVERSED"


@dataclass(frozen=True)
class PaymentStatusInfo:
    state: DerivedPaymentState
    effective_on: date | None
    verified: bool
    verified_on: date | None
    has_deposited: bool
    has_cleared: bool
    has_bounced: bool
    has_reversed: bool


def derive_payment_status(
    payment: Payment, events: list[PaymentEvent]
) -> PaymentStatusInfo:
    """Derive payment state, effective date, and verified status from append-only events."""
    ordered = sorted(events, key=lambda e: (e.occurred_on, e.created_at))

    has_deposited = any(e.kind == "deposited" for e in ordered)
    cleared_events = [e for e in ordered if e.kind == "cleared"]
    has_cleared = len(cleared_events) > 0
    has_bounced = any(e.kind == "bounced" for e in ordered)
    has_reversed = any(e.kind == "reversed" for e in ordered)
    verified_events = [e for e in ordered if e.kind == "verified"]
    verified = len(verified_events) > 0
    verified_on = verified_events[-1].occurred_on if verified else None

    if has_reversed:
        state = DerivedPaymentState.REVERSED
        effective_on: date | None = None
    elif payment.mode != "cheque":
        state = DerivedPaymentState.EFFECTIVE
        effective_on = payment.received_on
    elif has_cleared:
        state = DerivedPaymentState.EFFECTIVE
        effective_on = cleared_events[-1].occurred_on
    elif has_bounced:
        state = DerivedPaymentState.BOUNCED
        effective_on = None
    elif has_deposited:
        state = DerivedPaymentState.DEPOSITED
        effective_on = None
    else:
        state = DerivedPaymentState.RECEIVED
        effective_on = None

    return PaymentStatusInfo(
        state=state,
        effective_on=effective_on,
        verified=verified,
        verified_on=verified_on,
        has_deposited=has_deposited,
        has_cleared=has_cleared,
        has_bounced=has_bounced,
        has_reversed=has_reversed,
    )


def get_payment_allocated_total(
    db: Session, business_id: uuid.UUID, payment_id: uuid.UUID
) -> Decimal:
    total = db.execute(
        select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
            PaymentAllocation.business_id == business_id,
            PaymentAllocation.payment_id == payment_id,
        )
    ).scalar_one()
    return Decimal(str(total)).quantize(Decimal("0.01"))


def get_payment_invoice_allocated_total(
    db: Session,
    business_id: uuid.UUID,
    payment_id: uuid.UUID,
    invoice_id: uuid.UUID,
) -> Decimal:
    total = db.execute(
        select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
            PaymentAllocation.business_id == business_id,
            PaymentAllocation.payment_id == payment_id,
            PaymentAllocation.invoice_id == invoice_id,
        )
    ).scalar_one()
    return Decimal(str(total)).quantize(Decimal("0.01"))


@dataclass(frozen=True)
class InvoiceLedgerBundle:
    ledger: LedgerResult | None
    interest_start: date | None
    appointed_day: date | None
    acceptance_date: date | None
    principal_base: Decimal
    non_interest_base: Decimal
    total_paid: Decimal
    verified_paid_total: Decimal
    unverified_paid_total: Decimal
    total_adjustments: Decimal
    interest_includes_gst: bool
    partial_period_method: str
    payment_order: str
    last_payment_date: date | None = None


def build_invoice_ledger_events(
    db: Session,
    business_id: uuid.UUID,
    invoice_id: uuid.UUID,
    extra_events: list[LedgerEvent] | None = None,
) -> tuple[list[LedgerEvent], Decimal, Decimal, Decimal, Decimal]:
    """Build LedgerEvent list from effective payment allocations and non-voided adjustments.

    Returns (events, total_paid, verified_paid_total, unverified_paid_total, total_adjustments).
    """
    alloc_rows = db.execute(
        select(
            PaymentAllocation.payment_id,
            func.sum(PaymentAllocation.amount).label("net_amount"),
        )
        .where(
            PaymentAllocation.business_id == business_id,
            PaymentAllocation.invoice_id == invoice_id,
        )
        .group_by(PaymentAllocation.payment_id)
    ).all()

    events: list[LedgerEvent] = []
    total_paid = Decimal("0.00")
    verified_paid = Decimal("0.00")
    unverified_paid = Decimal("0.00")
    seq = 0

    payment_ids = [r.payment_id for r in alloc_rows if Decimal(str(r.net_amount)) > Decimal("0")]
    if payment_ids:
        payments_map = {
            p.id: p
            for p in db.execute(
                select(Payment).where(
                    Payment.business_id == business_id,
                    Payment.id.in_(payment_ids),
                )
            )
            .scalars()
            .all()
        }
        all_pevents = (
            db.execute(
                select(PaymentEvent).where(
                    PaymentEvent.business_id == business_id,
                    PaymentEvent.payment_id.in_(payment_ids),
                )
            )
            .scalars()
            .all()
        )
        pevents_by_pid: dict[uuid.UUID, list[PaymentEvent]] = {}
        for pe in all_pevents:
            pevents_by_pid.setdefault(pe.payment_id, []).append(pe)

        for r in alloc_rows:
            net_amt = Decimal(str(r.net_amount)).quantize(Decimal("0.01"))
            if net_amt <= Decimal("0.00"):
                continue
            pmt = payments_map.get(r.payment_id)
            if pmt is None:
                continue
            info = derive_payment_status(pmt, pevents_by_pid.get(pmt.id, []))
            if info.state != DerivedPaymentState.EFFECTIVE or info.effective_on is None:
                continue
            seq += 1
            events.append(
                LedgerEvent(
                    event_date=info.effective_on,
                    amount=net_amt,
                    kind=LedgerEventKind.PAYMENT,
                    seq=seq,
                )
            )
            total_paid += net_amt
            if info.verified:
                verified_paid += net_amt
            else:
                unverified_paid += net_amt

    voided_ids = {
        row[0]
        for row in db.execute(
            select(AdjustmentVoid.adjustment_id).where(
                AdjustmentVoid.business_id == business_id
            )
        ).all()
    }
    adjustments = (
        db.execute(
            select(Adjustment)
            .where(
                Adjustment.business_id == business_id,
                Adjustment.invoice_id == invoice_id,
            )
            .order_by(Adjustment.effective_on.asc(), Adjustment.created_at.asc())
        )
        .scalars()
        .all()
    )
    total_adjustments = Decimal("0.00")
    for adj in adjustments:
        if adj.id in voided_ids:
            continue
        seq += 1
        kind = (
            LedgerEventKind.INTEREST_WAIVER
            if adj.kind == "interest_waiver"
            else LedgerEventKind.PRINCIPAL_ADJUSTMENT
        )
        amt = Decimal(str(adj.amount)).quantize(Decimal("0.01"))
        events.append(
            LedgerEvent(
                event_date=adj.effective_on,
                amount=amt,
                kind=kind,
                seq=seq,
            )
        )
        if kind == LedgerEventKind.PRINCIPAL_ADJUSTMENT:
            total_adjustments += amt

    if extra_events:
        for ev in extra_events:
            seq += 1
            events.append(
                LedgerEvent(
                    event_date=ev.event_date,
                    amount=ev.amount,
                    kind=ev.kind,
                    seq=seq,
                )
            )

    return events, total_paid, verified_paid, unverified_paid, total_adjustments


def compute_invoice_ledger_bundle(
    db: Session,
    invoice: Invoice,
    as_of: date,
    extra_events: list[LedgerEvent] | None = None,
) -> InvoiceLedgerBundle:
    """Compute the full ledger bundle for an invoice as of a given date."""
    settings = get_settings()
    includes_gst = settings.INTEREST_INCLUDES_GST
    partial_method = PartialPeriodMethod(settings.PARTIAL_PERIOD_METHOD)
    payment_order = PaymentOrder(settings.PAYMENT_ORDER)

    if includes_gst:
        principal_base = invoice.total_amount
        non_interest_base = Decimal("0.00")
    else:
        principal_base = invoice.taxable_value
        non_interest_base = invoice.gst_amount

    acc_events = list(
        db.execute(
            select(AcceptanceEvent).where(
                AcceptanceEvent.business_id == invoice.business_id,
                AcceptanceEvent.invoice_id == invoice.id,
            )
        )
        .scalars()
        .all()
    )
    acc_date = resolve_acceptance_date(invoice, acc_events)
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

    ledger_events, total_paid, verified_paid, unverified_paid, total_adj = (
        build_invoice_ledger_events(
            db, invoice.business_id, invoice.id, extra_events=extra_events
        )
    )
    payment_dates = [
        ev.event_date for ev in ledger_events if ev.kind == LedgerEventKind.PAYMENT
    ]
    last_payment_date = max(payment_dates) if payment_dates else None

    ledger_res: LedgerResult | None = None
    if int_start is not None and invoice.cancelled_at is None:
        rate_table = load_rate_table(db)
        ledger_res = compute_ledger(
            principal=principal_base,
            non_interest_amount=non_interest_base,
            interest_start=int_start,
            as_of=as_of,
            rate_table=rate_table,
            events=ledger_events,
            partial_method=partial_method,
            payment_order=payment_order,
        )

    return InvoiceLedgerBundle(
        ledger=ledger_res,
        interest_start=int_start,
        appointed_day=app_day,
        acceptance_date=acc_date,
        principal_base=principal_base,
        non_interest_base=non_interest_base,
        total_paid=total_paid,
        verified_paid_total=verified_paid,
        unverified_paid_total=unverified_paid,
        total_adjustments=total_adj,
        interest_includes_gst=includes_gst,
        partial_period_method=partial_method.value,
        payment_order=payment_order.value,
        last_payment_date=last_payment_date,
    )


def invoice_write_off_and_claim_flags(
    db: Session, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> tuple[bool, bool]:
    """Return (written_off, claim_filed) for an invoice."""
    wo = db.execute(
        select(InvoiceWriteOff.id).where(
            InvoiceWriteOff.business_id == business_id,
            InvoiceWriteOff.invoice_id == invoice_id,
        )
    ).scalar_one_or_none()
    cf = db.execute(
        select(Claim.id)
        .join(ClaimInvoice, ClaimInvoice.claim_id == Claim.id)
        .where(
            Claim.business_id == business_id,
            ClaimInvoice.business_id == business_id,
            ClaimInvoice.invoice_id == invoice_id,
            Claim.status == "filed",
        )
    ).scalar_one_or_none()
    return (wo is not None, cf is not None)


def compute_bulk_invoice_snapshots(
    db: Session,
    business_id: uuid.UUID,
    invoices: list[Invoice],
    as_of: date,
) -> dict[uuid.UUID, tuple[str, str | None, Decimal | None]]:
    """Compute (status, needs_review_warning, balance_due) for many invoices in a fixed number of SQL queries."""
    if not invoices:
        return {}

    settings = get_settings()
    includes_gst = settings.INTEREST_INCLUDES_GST
    partial_method = PartialPeriodMethod(settings.PARTIAL_PERIOD_METHOD)
    payment_order = PaymentOrder(settings.PAYMENT_ORDER)

    inv_ids = [inv.id for inv in invoices]
    acc_events_by_inv: dict[uuid.UUID, list[AcceptanceEvent]] = {}
    for ae in db.execute(
        select(AcceptanceEvent).where(
            AcceptanceEvent.business_id == business_id,
            AcceptanceEvent.invoice_id.in_(inv_ids),
        )
    ).scalars():
        acc_events_by_inv.setdefault(ae.invoice_id, []).append(ae)

    allocs_by_inv_pmt: dict[uuid.UUID, dict[uuid.UUID, Decimal]] = {}
    payment_ids_set: set[uuid.UUID] = set()
    for al in db.execute(
        select(PaymentAllocation).where(
            PaymentAllocation.business_id == business_id,
            PaymentAllocation.invoice_id.in_(inv_ids),
        )
    ).scalars():
        pmap = allocs_by_inv_pmt.setdefault(al.invoice_id, {})
        pmap[al.payment_id] = (pmap.get(al.payment_id, Decimal("0.00")) + al.amount).quantize(
            Decimal("0.01")
        )
        payment_ids_set.add(al.payment_id)

    payment_info_by_pid: dict[uuid.UUID, PaymentStatusInfo] = {}
    if payment_ids_set:
        pids = list(payment_ids_set)
        payments: dict[uuid.UUID, Payment] = {}
        pevents_by_pid: dict[uuid.UUID, list[PaymentEvent]] = {}
        for pmt, pe in db.execute(
            select(Payment, PaymentEvent)
            .outerjoin(
                PaymentEvent,
                (PaymentEvent.payment_id == Payment.id)
                & (PaymentEvent.business_id == business_id),
            )
            .where(
                Payment.business_id == business_id,
                Payment.id.in_(pids),
            )
        ).all():
            payments[pmt.id] = pmt
            if pe is not None:
                pevents_by_pid.setdefault(pmt.id, []).append(pe)
        payment_info_by_pid = {
            pid: derive_payment_status(p, pevents_by_pid.get(pid, []))
            for pid, p in payments.items()
        }

    adjs_by_inv: dict[uuid.UUID, list[Adjustment]] = {}
    for adj, void_id in db.execute(
        select(Adjustment, AdjustmentVoid.adjustment_id)
        .outerjoin(
            AdjustmentVoid,
            (AdjustmentVoid.adjustment_id == Adjustment.id)
            & (AdjustmentVoid.business_id == business_id),
        )
        .where(
            Adjustment.business_id == business_id,
            Adjustment.invoice_id.in_(inv_ids),
        )
        .order_by(Adjustment.effective_on.asc(), Adjustment.created_at.asc())
    ).all():
        if void_id is None:
            adjs_by_inv.setdefault(adj.invoice_id, []).append(adj)

    open_dispute_inv_ids: set[uuid.UUID] = set()
    for disp in db.execute(
        select(Dispute.invoice_id).where(
            Dispute.business_id == business_id,
            Dispute.invoice_id.in_(inv_ids),
            Dispute.status == "open",
        )
    ).scalars():
        open_dispute_inv_ids.add(disp)

    written_off_ids = {
        r[0]
        for r in db.execute(
            select(InvoiceWriteOff.invoice_id).where(
                InvoiceWriteOff.business_id == business_id,
                InvoiceWriteOff.invoice_id.in_(inv_ids),
            )
        ).all()
    }
    filed_claim_inv_ids = {
        r[0]
        for r in db.execute(
            select(ClaimInvoice.invoice_id)
            .join(Claim, Claim.id == ClaimInvoice.claim_id)
            .where(
                Claim.business_id == business_id,
                ClaimInvoice.business_id == business_id,
                ClaimInvoice.invoice_id.in_(inv_ids),
                Claim.status == "filed",
            )
        ).all()
    }

    rate_table = load_rate_table(db)
    results: dict[uuid.UUID, tuple[str, str | None, Decimal | None]] = {}

    for inv in invoices:
        if inv.cancelled_at is not None:
            results[inv.id] = (InvoiceStatus.CANCELLED.value, None, None)
            continue
        if inv.confirmed_at is None:
            results[inv.id] = (InvoiceStatus.DRAFT.value, None, None)
            continue

        acc_date = resolve_acceptance_date(inv, acc_events_by_inv.get(inv.id, []))
        app_day = (
            domain_appointed_day(
                acc_date,
                has_written_agreement=inv.has_written_agreement,
                agreed_days=inv.agreed_days,
            )
            if acc_date is not None
            else None
        )
        int_start = domain_interest_start(app_day) if app_day is not None else None

        events: list[LedgerEvent] = []
        total_paid = Decimal("0.00")
        total_adj = Decimal("0.00")
        seq = 0
        for pid, net_amt in allocs_by_inv_pmt.get(inv.id, {}).items():
            if net_amt <= Decimal("0.00"):
                continue
            pinfo = payment_info_by_pid.get(pid)
            if pinfo is None or pinfo.state != DerivedPaymentState.EFFECTIVE or pinfo.effective_on is None:
                continue
            seq += 1
            events.append(
                LedgerEvent(
                    event_date=pinfo.effective_on,
                    amount=net_amt,
                    kind=LedgerEventKind.PAYMENT,
                    seq=seq,
                )
            )
            total_paid += net_amt

        for adj in adjs_by_inv.get(inv.id, []):
            seq += 1
            kind = (
                LedgerEventKind.INTEREST_WAIVER
                if adj.kind == "interest_waiver"
                else LedgerEventKind.PRINCIPAL_ADJUSTMENT
            )
            amt = Decimal(str(adj.amount)).quantize(Decimal("0.01"))
            events.append(
                LedgerEvent(
                    event_date=adj.effective_on,
                    amount=amt,
                    kind=kind,
                    seq=seq,
                )
            )
            if kind == LedgerEventKind.PRINCIPAL_ADJUSTMENT:
                total_adj += amt

        principal_base = inv.total_amount if includes_gst else inv.taxable_value
        non_interest_base = Decimal("0.00") if includes_gst else inv.gst_amount

        try:
            if int_start is not None:
                led = compute_ledger(
                    principal=principal_base,
                    non_interest_amount=non_interest_base,
                    interest_start=int_start,
                    as_of=as_of,
                    rate_table=rate_table,
                    events=events,
                    partial_method=partial_method,
                    payment_order=payment_order,
                )
                balance_due = led.balance_due
            else:
                balance_due = max(Decimal("0.00"), inv.total_amount - total_paid - total_adj)
        except ValueError as exc:
            results[inv.id] = (InvoiceStatus.NEEDS_REVIEW.value, str(exc), None)
            continue

        status_val = derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=acc_date,
            appointed_day=app_day,
            as_of=as_of,
            balance_due=balance_due,
            paid_total=total_paid,
            has_open_dispute=inv.id in open_dispute_inv_ids,
            written_off=inv.id in written_off_ids,
            claim_filed=inv.id in filed_claim_inv_ids,
        )
        results[inv.id] = (status_val.value, None, balance_due)

    return results


def compute_bulk_invoice_statuses(
    db: Session,
    business_id: uuid.UUID,
    invoices: list[Invoice],
    as_of: date,
) -> dict[uuid.UUID, tuple[str, str | None]]:
    """Compute (status, needs_review_warning) for many invoices in a fixed number of SQL queries."""
    snapshots = compute_bulk_invoice_snapshots(db, business_id, invoices, as_of)
    return {iid: (st, warn) for iid, (st, warn, _) in snapshots.items()}
