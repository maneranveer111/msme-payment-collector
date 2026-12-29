import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, require_role
from app.core.config import get_settings
from app.core.invoice_helpers import resolve_acceptance_date, today_ist
from app.core.payment_helpers import DerivedPaymentState, derive_payment_status
from app.core.rates_loader import load_rate_table
from app.db.session import get_db
from app.domain.dashboard import (
    AgeingBucket,
    ageing_bucket,
    average_payment_delay,
    expected_collection_date,
)
from app.domain.dates import appointed_day as domain_appointed_day
from app.domain.dates import interest_start as domain_interest_start
from app.domain.interest import PartialPeriodMethod
from app.domain.ledger import (
    LedgerEvent,
    LedgerEventKind,
    PaymentOrder,
    compute_ledger,
)
from app.domain.lifecycle import InvoiceStatus, derive_status
from app.domain.limitation import LimitationStatus, compute_limitation
from app.domain.reminders import PromiseStatus, promise_status
from app.models.acceptance import AcceptanceEvent
from app.models.buyer import Buyer
from app.models.claim import Claim, ClaimInvoice, DebtAcknowledgement, InvoiceWriteOff
from app.models.dispute import Dispute
from app.models.invoice import Invoice
from app.models.payment import (
    Adjustment,
    AdjustmentVoid,
    Payment,
    PaymentAllocation,
    PaymentEvent,
)
from app.models.reminder import Promise
from app.schemas.dashboard import (
    AgeingBucketSummary,
    BuyerDashboardRow,
    CountAmountSummary,
    DashboardResponse,
    DashboardTotals,
    LimitationWarningItem,
    NeedsReviewItem,
    ReceivedLast30Days,
)

router = APIRouter(prefix="/businesses/{business_id}/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardResponse)
def get_business_dashboard(
    as_of: date | None = Query(default=None),
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> DashboardResponse:
    return compute_business_dashboard(db, ctx.business.id, as_of=as_of)


def compute_business_dashboard(
    db: Session,
    biz_id: uuid.UUID,
    as_of: date | None = None,
) -> DashboardResponse:
    effective_as_of = as_of or today_ist()
    settings = get_settings()
    includes_gst = settings.INTEREST_INCLUDES_GST
    partial_method = PartialPeriodMethod(settings.PARTIAL_PERIOD_METHOD)
    payment_order = PaymentOrder(settings.PAYMENT_ORDER)

    # Bulk load all relevant tables for this business (<= 25 SQL statements total)
    invoices = list(
        db.execute(
            select(Invoice).where(
                Invoice.business_id == biz_id,
                Invoice.confirmed_at.is_not(None),
                Invoice.cancelled_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    buyers = {
        b.id: b
        for b in db.execute(select(Buyer).where(Buyer.business_id == biz_id))
        .scalars()
        .all()
    }
    acc_events_by_inv: dict[uuid.UUID, list[AcceptanceEvent]] = {}
    for ae in db.execute(
        select(AcceptanceEvent).where(AcceptanceEvent.business_id == biz_id)
    ).scalars():
        acc_events_by_inv.setdefault(ae.invoice_id, []).append(ae)

    payments = {
        p.id: p
        for p in db.execute(select(Payment).where(Payment.business_id == biz_id))
        .scalars()
        .all()
    }
    pevents_by_pid: dict[uuid.UUID, list[PaymentEvent]] = {}
    for pe in db.execute(
        select(PaymentEvent).where(PaymentEvent.business_id == biz_id)
    ).scalars():
        pevents_by_pid.setdefault(pe.payment_id, []).append(pe)

    payment_info_by_pid = {
        pid: derive_payment_status(p, pevents_by_pid.get(pid, []))
        for pid, p in payments.items()
    }

    allocs_by_inv_pmt: dict[uuid.UUID, dict[uuid.UUID, Decimal]] = {}
    alloc_created_at_by_inv: dict[uuid.UUID, list[tuple[Decimal, object]]] = {}
    for al in db.execute(
        select(PaymentAllocation).where(PaymentAllocation.business_id == biz_id)
    ).scalars():
        pmap = allocs_by_inv_pmt.setdefault(al.invoice_id, {})
        pmap[al.payment_id] = (pmap.get(al.payment_id, Decimal("0.00")) + al.amount).quantize(
            Decimal("0.01")
        )
        alloc_created_at_by_inv.setdefault(al.invoice_id, []).append(
            (al.amount, al.created_at)
        )

    voided_adj_ids = {
        r[0]
        for r in db.execute(
            select(AdjustmentVoid.adjustment_id).where(AdjustmentVoid.business_id == biz_id)
        ).all()
    }
    adjs_by_inv: dict[uuid.UUID, list[Adjustment]] = {}
    for adj in db.execute(
        select(Adjustment)
        .where(Adjustment.business_id == biz_id)
        .order_by(Adjustment.effective_on.asc(), Adjustment.created_at.asc())
    ).scalars():
        if adj.id not in voided_adj_ids:
            adjs_by_inv.setdefault(adj.invoice_id, []).append(adj)

    open_disputes_by_inv: dict[uuid.UUID, Decimal] = {}
    open_dispute_count = 0
    open_dispute_total = Decimal("0.00")
    for disp in db.execute(
        select(Dispute).where(Dispute.business_id == biz_id, Dispute.status == "open")
    ).scalars():
        open_dispute_count += 1
        open_dispute_total += disp.disputed_amount
        open_disputes_by_inv[disp.invoice_id] = (
            open_disputes_by_inv.get(disp.invoice_id, Decimal("0.00")) + disp.disputed_amount
        )

    written_off_ids = {
        r[0]
        for r in db.execute(
            select(InvoiceWriteOff.invoice_id).where(InvoiceWriteOff.business_id == biz_id)
        ).all()
    }
    filed_claim_inv_ids = {
        r[0]
        for r in db.execute(
            select(ClaimInvoice.invoice_id)
            .join(Claim, Claim.id == ClaimInvoice.claim_id)
            .where(
                Claim.business_id == biz_id,
                ClaimInvoice.business_id == biz_id,
                Claim.status == "filed",
            )
        ).all()
    }

    last_ack_by_inv: dict[uuid.UUID, date] = {}
    for ack in db.execute(
        select(DebtAcknowledgement).where(DebtAcknowledgement.business_id == biz_id)
    ).scalars():
        prev = last_ack_by_inv.get(ack.invoice_id)
        if prev is None or ack.acknowledged_on > prev:
            last_ack_by_inv[ack.invoice_id] = ack.acknowledged_on

    promises = list(
        db.execute(
            select(Promise).where(
                Promise.business_id == biz_id, Promise.cancelled_at.is_(None)
            )
        )
        .scalars()
        .all()
    )

    rate_table = load_rate_table(db) if invoices else None

    # Pre-compute dates so we can apply the >1000 guard ordered by appointed_day
    inv_dates: dict[uuid.UUID, tuple[date | None, date | None, date | None]] = {}
    for inv in invoices:
        acc_dt = resolve_acceptance_date(inv, acc_events_by_inv.get(inv.id, []))
        app_dt = (
            domain_appointed_day(
                acc_dt,
                has_written_agreement=inv.has_written_agreement,
                agreed_days=inv.agreed_days,
            )
            if acc_dt is not None
            else None
        )
        int_st = domain_interest_start(app_dt) if app_dt is not None else None
        inv_dates[inv.id] = (acc_dt, app_dt, int_st)

    truncated = False
    if len(invoices) > 1000:
        truncated = True
        invoices.sort(key=lambda i: (inv_dates[i.id][1] or date.max, i.invoice_date))
        invoices = invoices[:1000]

    # Aggregates
    principal_outstanding = Decimal("0.00")
    interest_unpaid = Decimal("0.00")
    balance_due_total = Decimal("0.00")
    overdue_amount = Decimal("0.00")
    due_next_7 = Decimal("0.00")
    due_next_30 = Decimal("0.00")

    bucket_amounts = {b: Decimal("0.00") for b in AgeingBucket}
    bucket_counts = {b: 0 for b in AgeingBucket}
    lim_warnings: list[LimitationWarningItem] = []

    buyer_delay_samples: dict[uuid.UUID, list[tuple[Decimal, date, date]]] = {}
    buyer_agg: dict[uuid.UUID, dict] = {}
    open_invoice_projections: list[tuple[uuid.UUID, date | None, Decimal]] = []
    needs_review_count = 0
    needs_review_items: list[NeedsReviewItem] = []

    for inv in invoices:
        acc_dt, app_dt, int_st = inv_dates[inv.id]
        principal_base = inv.total_amount if includes_gst else inv.taxable_value
        non_interest_base = Decimal("0.00") if includes_gst else inv.gst_amount

        events: list[LedgerEvent] = []
        total_paid = Decimal("0.00")
        total_adj = Decimal("0.00")
        seq = 0
        last_pmt_date: date | None = None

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
            if last_pmt_date is None or pinfo.effective_on > last_pmt_date:
                last_pmt_date = pinfo.effective_on
            if app_dt is not None:
                buyer_delay_samples.setdefault(inv.buyer_id, []).append(
                    (net_amt, pinfo.effective_on, app_dt)
                )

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

        if int_st is not None and rate_table is not None:
            try:
                ledger_res = compute_ledger(
                    principal=principal_base,
                    non_interest_amount=non_interest_base,
                    interest_start=int_st,
                    as_of=effective_as_of,
                    rate_table=rate_table,
                    events=events,
                    partial_method=partial_method,
                    payment_order=payment_order,
                )
            except ValueError:
                needs_review_count += 1
                if len(needs_review_items) < 10:
                    needs_review_items.append(
                        NeedsReviewItem(invoice_id=inv.id, invoice_number=inv.invoice_number)
                    )
                continue
            inv_princ = ledger_res.principal_remaining
            inv_int = ledger_res.interest_unpaid_total
            inv_bal = ledger_res.balance_due
        else:
            inv_princ = principal_base
            inv_int = Decimal("0.00")
            inv_bal = max(Decimal("0.00"), inv.total_amount - total_paid - total_adj)

        is_wo = inv.id in written_off_ids
        is_cf = inv.id in filed_claim_inv_ids
        open_disp = open_disputes_by_inv.get(inv.id, Decimal("0.00"))
        inv_status = derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=acc_dt,
            appointed_day=app_dt,
            as_of=effective_as_of,
            balance_due=inv_bal,
            paid_total=total_paid,
            has_open_dispute=open_disp > Decimal("0.00"),
            written_off=is_wo,
            claim_filed=is_cf,
        )

        # Write-offs and settled invoices carry no balance
        if inv_status in (InvoiceStatus.SETTLED, InvoiceStatus.WRITTEN_OFF) or inv_bal <= Decimal("0.00"):
            continue

        principal_outstanding += inv_princ
        interest_unpaid += inv_int
        balance_due_total += inv_bal

        days_overdue = (
            (effective_as_of - app_dt).days if app_dt is not None else 0
        )
        if days_overdue > 0:
            overdue_amount += inv_bal
        elif app_dt is not None:
            days_until = (app_dt - effective_as_of).days
            if 0 <= days_until <= 7:
                due_next_7 += inv_bal
            if 0 <= days_until <= 30:
                due_next_30 += inv_bal

        bkt = ageing_bucket(days_overdue)
        bucket_amounts[bkt] += inv_bal
        bucket_counts[bkt] += 1

        buyer = buyers.get(inv.buyer_id)
        if buyer is not None:
            agg = buyer_agg.setdefault(
                buyer.id,
                {
                    "buyer_name": buyer.name,
                    "pending": Decimal("0.00"),
                    "overdue": Decimal("0.00"),
                    "oldest": 0,
                    "sensitive": buyer.relationship_sensitive,
                },
            )
            agg["pending"] += inv_bal
            if days_overdue > 0:
                agg["overdue"] += inv_bal
                if days_overdue > agg["oldest"]:
                    agg["oldest"] = days_overdue

        open_invoice_projections.append((inv.buyer_id, app_dt, inv_bal))

        if app_dt is not None:
            lim = compute_limitation(
                appointed_day=app_dt,
                last_payment_date=last_pmt_date,
                last_acknowledgement_date=last_ack_by_inv.get(inv.id),
                as_of=effective_as_of,
                years=settings.LIMITATION_YEARS,
            )
            if lim.status in (
                LimitationStatus.WARN_90,
                LimitationStatus.WARN_30,
                LimitationStatus.EXPIRED,
            ):
                lim_warnings.append(
                    LimitationWarningItem(
                        invoice_id=inv.id,
                        invoice_number=inv.invoice_number,
                        buyer_name=buyer.name if buyer else "",
                        expiry_date=lim.expiry_date,
                        days_left=lim.days_left,
                        status=lim.status.value,
                        balance_due=inv_bal,
                    )
                )

    lim_warnings.sort(key=lambda x: x.days_left)
    lim_warnings = lim_warnings[:10]

    # Payments received in last 30 days + pending cheques (# VERIFY 30-day window)
    window_start = effective_as_of - timedelta(days=30)
    verified_30 = Decimal("0.00")
    unverified_30 = Decimal("0.00")
    pending_count = 0
    pending_amount = Decimal("0.00")
    for pid, p in payments.items():
        pinfo = payment_info_by_pid[pid]
        if pinfo.state == DerivedPaymentState.EFFECTIVE and pinfo.effective_on is not None:
            if window_start <= pinfo.effective_on <= effective_as_of:
                if pinfo.verified:
                    verified_30 += p.amount
                else:
                    unverified_30 += p.amount
        elif pinfo.state in (DerivedPaymentState.RECEIVED, DerivedPaymentState.DEPOSITED):
            pending_count += 1
            pending_amount += p.amount

    # Promises due in next 7 days and missed promises
    promises_due_7 = 0
    missed_promises = 0
    for pr in promises:
        paid_after = sum(
            (
                amt
                for amt, cat in alloc_created_at_by_inv.get(pr.invoice_id, [])
                if cat >= pr.created_at
            ),
            Decimal("0.00"),
        )
        p_stat = promise_status(
            promised_on=pr.promised_on,
            balance_at_promise=pr.balance_at_promise,
            promised_amount=pr.promised_amount,
            paid_after_promise=paid_after,
            as_of=effective_as_of,
        )
        if p_stat == PromiseStatus.MISSED:
            missed_promises += 1
        elif p_stat == PromiseStatus.OPEN and effective_as_of <= pr.promised_on <= effective_as_of + timedelta(days=7):
            promises_due_7 += 1

    # Buyers table & expected incoming in next 30 days
    buyer_rows: list[BuyerDashboardRow] = []
    avg_delay_by_buyer: dict[uuid.UUID, tuple[Decimal | None, int]] = {}
    for bid, agg in buyer_agg.items():
        samples = buyer_delay_samples.get(bid, [])
        avg_delay = average_payment_delay(samples)
        avg_delay_by_buyer[bid] = (avg_delay, len(samples))
        buyer_rows.append(
            BuyerDashboardRow(
                buyer_id=bid,
                buyer_name=agg["buyer_name"],
                pending=agg["pending"],
                overdue=agg["overdue"],
                oldest_days_overdue=agg["oldest"],
                average_actual_delay=avg_delay,
                delay_sample_count=len(samples),
                relationship_sensitive=agg["sensitive"],
            )
        )
    buyer_rows.sort(key=lambda r: r.pending, reverse=True)

    expected_30 = Decimal("0.00")
    excluded_unknown = Decimal("0.00")
    horizon = effective_as_of + timedelta(days=30)
    for bid, app_dt, bal in open_invoice_projections:
        avg_delay, sample_count = avg_delay_by_buyer.get(bid, (None, 0))
        if sample_count < 2 or avg_delay is None:
            excluded_unknown += bal
            continue
        proj_date = expected_collection_date(app_dt, avg_delay, effective_as_of)
        if proj_date is not None and effective_as_of <= proj_date <= horizon:
            expected_30 += bal

    return DashboardResponse(
        as_of=effective_as_of,
        truncated=truncated,
        totals=DashboardTotals(
            principal_outstanding=principal_outstanding,
            interest_unpaid=interest_unpaid,
            balance_due=balance_due_total,
            overdue_amount=overdue_amount,
            due_next_7_days=due_next_7,
            due_next_30_days=due_next_30,
        ),
        ageing_buckets=[
            AgeingBucketSummary(
                bucket=b.value, amount=bucket_amounts[b], count=bucket_counts[b]
            )
            for b in AgeingBucket
        ],
        received_last_30_days=ReceivedLast30Days(
            verified=verified_30,
            unverified=unverified_30,
            total=verified_30 + unverified_30,
        ),
        pending_realisation=CountAmountSummary(
            count=pending_count, amount=pending_amount
        ),
        open_disputes=CountAmountSummary(
            count=open_dispute_count, amount=open_dispute_total
        ),
        promises_due_next_7_days=promises_due_7,
        missed_promises=missed_promises,
        limitation_warnings=lim_warnings,
        buyers=buyer_rows,
        expected_incoming_next_30_days=expected_30,
        excluded_unknown_delay_amount=excluded_unknown,
        needs_review_count=needs_review_count,
        needs_review=needs_review_items,
    )
