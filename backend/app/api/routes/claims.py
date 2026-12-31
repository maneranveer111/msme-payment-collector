import hashlib
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, require_role
from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.invoice_helpers import (
    compute_invoice_eligibility,
    open_disputed_amount_for_invoice,
    today_ist,
)
from app.core.payment_helpers import (
    DerivedPaymentState,
    compute_invoice_ledger_bundle,
    derive_payment_status,
)
from app.core.rates_loader import load_rate_table
from app.core.storage import get_storage_backend
from app.db.session import get_db
from app.domain.eligibility import Eligibility
from app.domain.limitation import LimitationStatus, compute_limitation
from app.jobs.runner import enqueue
from app.jobs.scheduler import in_process_scheduler
from app.models.acceptance import AcceptanceEvent
from app.models.buyer import Buyer
from app.models.claim import Claim, ClaimEvent, ClaimInvoice, DebtAcknowledgement
from app.models.document import Document
from app.models.invoice import Invoice
from app.models.payment import Adjustment, AdjustmentVoid, Payment, PaymentAllocation, PaymentEvent
from app.models.interest_rate import InterestRate
from app.models.reminder import Reminder
from app.models.statement import StatementRow, StatementRowDecision
from app.schemas.claim import (
    ClaimCloseRequest,
    ClaimCreateRequest,
    ClaimEventCreate,
    ClaimEventResponse,
    ClaimFiledRequest,
    ClaimInvoiceResponse,
    ClaimListResponse,
    ClaimReadinessRequest,
    ClaimReadinessResponse,
    ClaimResponse,
    InvoiceReadinessItem,
)

router = APIRouter(prefix="/businesses/{business_id}/claims", tags=["claims"])


def _get_claim_or_404(
    db: Session, business_id: uuid.UUID, claim_id: uuid.UUID
) -> Claim:
    claim = db.execute(
        select(Claim).where(
            Claim.id == claim_id,
            Claim.business_id == business_id,
        )
    ).scalar_one_or_none()
    if claim is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found"
        )
    return claim


def _build_claim_response(db: Session, claim: Claim) -> ClaimResponse:
    ci_rows = (
        db.execute(
            select(ClaimInvoice).where(
                ClaimInvoice.business_id == claim.business_id,
                ClaimInvoice.claim_id == claim.id,
            )
        )
        .scalars()
        .all()
    )
    ev_rows = (
        db.execute(
            select(ClaimEvent)
            .where(
                ClaimEvent.business_id == claim.business_id,
                ClaimEvent.claim_id == claim.id,
            )
            .order_by(ClaimEvent.occurred_on.asc(), ClaimEvent.created_at.asc())
        )
        .scalars()
        .all()
    )
    resp = ClaimResponse.model_validate(claim)
    resp.claim_invoices = [ClaimInvoiceResponse.model_validate(r) for r in ci_rows]
    resp.events = [ClaimEventResponse.model_validate(e) for e in ev_rows]
    return resp


def _evaluate_readiness(
    db: Session,
    ctx: BusinessContext,
    buyer: Buyer,
    invoice_ids: list[uuid.UUID],
    as_of: date,
    lock_invoices: bool = False,
) -> tuple[ClaimReadinessResponse, list[dict[str, Any]], list[dict[str, Any]], list[tuple[uuid.UUID, Decimal, Decimal]]]:
    """Evaluate readiness for a list of invoices and optionally build snapshot payloads."""
    settings = get_settings()
    seen: set[uuid.UUID] = set()
    unique_ids: list[uuid.UUID] = []
    for iid in invoice_ids:
        if iid not in seen:
            seen.add(iid)
            unique_ids.append(iid)

    stmt = select(Invoice).where(
        Invoice.business_id == ctx.business.id,
        Invoice.id.in_(unique_ids),
    )
    if lock_invoices:
        stmt = stmt.order_by(Invoice.id.asc()).with_for_update()
    inv_map = {inv.id: inv for inv in db.execute(stmt).scalars().all()}

    open_claim_inv_ids = set(
        db.execute(
            select(ClaimInvoice.invoice_id)
            .join(Claim, Claim.id == ClaimInvoice.claim_id)
            .where(
                Claim.business_id == ctx.business.id,
                ClaimInvoice.business_id == ctx.business.id,
                ClaimInvoice.invoice_id.in_(unique_ids),
                Claim.status != "closed",
            )
        )
        .scalars()
        .all()
    )

    all_rates = (
        db.execute(select(InterestRate).order_by(InterestRate.effective_from.asc()))
        .scalars()
        .all()
    )
    rate_meta_by_date = {
        r.effective_from: {
            "effective_from": r.effective_from.isoformat(),
            "bank_rate": str(r.bank_rate),
            "verified": r.verified,
            "source": r.source,
        }
        for r in all_rates
    }
    used_rate_dates: set[date] = set()

    items: list[InvoiceReadinessItem] = []
    snapshot_invoices: list[dict[str, Any]] = []
    claim_inv_tuples: list[tuple[uuid.UUID, Decimal, Decimal]] = []

    for iid in unique_ids:
        blockers: list[str] = []
        warnings: list[str] = []
        inv = inv_map.get(iid)
        if inv is None or inv.buyer_id != buyer.id:
            blockers.append("Invoice not found for this buyer and business")
            items.append(
                InvoiceReadinessItem(
                    invoice_id=iid,
                    invoice_number=inv.invoice_number if inv else None,
                    blockers=blockers,
                    warnings=warnings,
                )
            )
            continue

        if inv.confirmed_at is None or inv.cancelled_at is not None:
            blockers.append("Invoice must be confirmed and not cancelled")
        if inv.id in open_claim_inv_ids:
            blockers.append("Invoice already belongs to an open claim")

        bundle = None
        if not blockers:
            try:
                bundle = compute_invoice_ledger_bundle(db, inv, as_of=as_of)
            except ValueError as exc:
                blockers.append(f"ledger needs review: {exc}")

        if bundle is not None:
            if bundle.acceptance_date is None or bundle.appointed_day is None:
                blockers.append("Acceptance date is not established")
            else:
                balance_due = (
                    bundle.ledger.balance_due
                    if bundle.ledger is not None
                    else Decimal("0.00")
                )
                if balance_due <= Decimal("0.00"):
                    blockers.append("Invoice has zero balance due")

        # Warnings
        elig, elig_reasons = compute_invoice_eligibility(ctx.business, inv)
        if elig in (Eligibility.UNCERTAIN, Eligibility.LIKELY_NOT_ELIGIBLE):
            warnings.append(f"Eligibility is {elig.value}: {'; '.join(elig_reasons)}")

        open_disputed = open_disputed_amount_for_invoice(db, ctx.business.id, inv.id)
        if open_disputed > Decimal("0.00"):
            warnings.append(
                f"Open dispute of Rs {open_disputed} is excluded from the claim figure"
            )

        last_ack = db.execute(
            select(func.max(DebtAcknowledgement.acknowledged_on)).where(
                DebtAcknowledgement.business_id == ctx.business.id,
                DebtAcknowledgement.invoice_id == inv.id,
            )
        ).scalar_one_or_none()

        lim_dict: dict[str, Any] | None = None
        if bundle is not None and bundle.appointed_day is not None:
            lim = compute_limitation(
                appointed_day=bundle.appointed_day,
                last_payment_date=bundle.last_payment_date,
                last_acknowledgement_date=last_ack,
                as_of=as_of,
                years=settings.LIMITATION_YEARS,
            )
            lim_dict = {
                "start_date": lim.start_date.isoformat(),
                "expiry_date": lim.expiry_date.isoformat(),
                "days_left": lim.days_left,
                "status": lim.status.value,
            }
            if lim.status != LimitationStatus.OK:
                warnings.append(
                    f"Limitation status is {lim.status.value} ({lim.days_left} days left)"
                )

        doc_kinds = set(
            db.execute(
                select(Document.kind).where(
                    Document.business_id == ctx.business.id,
                    Document.invoice_id == inv.id,
                    Document.deleted_at.is_(None),
                )
            )
            .scalars()
            .all()
        )
        if not (doc_kinds & {"challan", "e_way_bill", "transport_receipt"}):
            warnings.append("No delivery proof document uploaded")
        if "invoice_copy" not in doc_kinds:
            warnings.append("No invoice_copy document uploaded")

        if not buyer.ap_email or not buyer.ap_phone:
            warnings.append("Buyer is missing email or phone (required by ODR portal)")
        if not ctx.business.udyam_number:
            warnings.append("Business Udyam number is not set")

        sent_count = int(
            db.execute(
                select(func.count(Reminder.id)).where(
                    Reminder.business_id == ctx.business.id,
                    Reminder.invoice_id == inv.id,
                    Reminder.status == "sent",
                )
            ).scalar_one()
        )
        if sent_count == 0:
            warnings.append("No sent reminders recorded for this invoice")

        working_snap: list[dict[str, Any]] = []
        if not blockers and bundle is not None and bundle.ledger is not None:
            for ln in bundle.ledger.lines:
                working_snap.append(
                    {
                        "kind": ln.kind,
                        "line_date": ln.line_date.isoformat(),
                        "period_start": ln.period_start.isoformat() if ln.period_start else None,
                        "period_end": ln.period_end.isoformat() if ln.period_end else None,
                        "bank_rate": str(ln.bank_rate) if ln.bank_rate is not None else None,
                        "annual_rate": str(ln.annual_rate) if ln.annual_rate is not None else None,
                        "interest_bearing_base": (
                            str(ln.interest_bearing_base)
                            if ln.interest_bearing_base is not None
                            else None
                        ),
                        "amount": str(ln.amount),
                        "is_partial": ln.is_partial,
                        "applied_to_interest": (
                            str(ln.applied_to_interest)
                            if ln.applied_to_interest is not None
                            else None
                        ),
                        "applied_to_principal": (
                            str(ln.applied_to_principal)
                            if ln.applied_to_principal is not None
                            else None
                        ),
                        "principal_after": str(ln.principal_after),
                        "interest_unpaid_after": str(ln.interest_unpaid_after),
                        "balance_after": str(ln.balance_after),
                    }
                )
                if ln.kind == "INTEREST" and ln.period_start is not None:
                    matching = [
                        rt for rt in all_rates if rt.effective_from <= ln.period_start
                    ]
                    if matching:
                        latest = matching[-1]
                        used_rate_dates.add(latest.effective_from)
                        if not latest.verified:
                            warnings.append(
                                f"Bank rate {latest.bank_rate}% (effective {latest.effective_from}) is unverified"
                            )

        items.append(
            InvoiceReadinessItem(
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                blockers=blockers,
                warnings=warnings,
            )
        )

        if not blockers and bundle is not None and bundle.ledger is not None:
            # Snapshot payments and adjustments for this invoice
            alloc_rows = db.execute(
                select(
                    PaymentAllocation.payment_id,
                    func.sum(PaymentAllocation.amount).label("net_amount"),
                )
                .where(
                    PaymentAllocation.business_id == ctx.business.id,
                    PaymentAllocation.invoice_id == inv.id,
                )
                .group_by(PaymentAllocation.payment_id)
            ).all()
            payments_snap: list[dict[str, Any]] = []
            for ar in alloc_rows:
                net_amt = Decimal(str(ar.net_amount)).quantize(Decimal("0.01"))
                if net_amt <= Decimal("0.00"):
                    continue
                pmt = db.execute(
                    select(Payment).where(
                        Payment.id == ar.payment_id,
                        Payment.business_id == ctx.business.id,
                    )
                ).scalar_one()
                pevs = list(
                    db.execute(
                        select(PaymentEvent).where(
                            PaymentEvent.payment_id == pmt.id,
                            PaymentEvent.business_id == ctx.business.id,
                        )
                    )
                    .scalars()
                    .all()
                )
                pinfo = derive_payment_status(pmt, pevs)
                if pinfo.state == DerivedPaymentState.EFFECTIVE and pinfo.effective_on:
                    matched_stmt_date = db.execute(
                        select(StatementRow.txn_date)
                        .join(
                            StatementRowDecision,
                            StatementRowDecision.row_id == StatementRow.id,
                        )
                        .where(
                            StatementRowDecision.business_id == ctx.business.id,
                            StatementRowDecision.payment_id == pmt.id,
                            StatementRowDecision.decision.in_(("matched", "created_payment")),
                        )
                        .order_by(StatementRowDecision.decided_at.desc())
                        .limit(1)
                    ).scalar_one_or_none()
                    verified_dates = [
                        ev.occurred_on for ev in pevs if ev.kind == "verified"
                    ]
                    payments_snap.append(
                        {
                            "payment_id": str(pmt.id),
                            "mode": pmt.mode,
                            "received_on": pmt.received_on.isoformat(),
                            "effective_on": pinfo.effective_on.isoformat(),
                            "amount": str(net_amt),
                            "reference": pmt.reference,
                            "cheque_number": pmt.cheque_number,
                            "bank_name": pmt.bank_name,
                            "state": pinfo.state.value,
                            "verified": pinfo.verified,
                            "verified_date": max(verified_dates).isoformat()
                            if verified_dates
                            else None,
                            "matched_statement_date": matched_stmt_date.isoformat()
                            if matched_stmt_date
                            else None,
                        }
                    )

            voided_ids = {
                r[0]
                for r in db.execute(
                    select(AdjustmentVoid.adjustment_id).where(
                        AdjustmentVoid.business_id == ctx.business.id
                    )
                ).all()
            }
            adjs = (
                db.execute(
                    select(Adjustment).where(
                        Adjustment.business_id == ctx.business.id,
                        Adjustment.invoice_id == inv.id,
                    )
                )
                .scalars()
                .all()
            )
            adjs_snap = [
                {
                    "adjustment_id": str(a.id),
                    "kind": a.kind,
                    "effective_on": a.effective_on.isoformat(),
                    "amount": str(a.amount),
                    "reason": a.reason,
                }
                for a in adjs
                if a.id not in voided_ids
            ]

            acc_events = (
                db.execute(
                    select(AcceptanceEvent).where(
                        AcceptanceEvent.business_id == ctx.business.id,
                        AcceptanceEvent.invoice_id == inv.id,
                    )
                )
                .scalars()
                .all()
            )
            delivery_dt = inv.delivery_date or inv.supply_date
            obj_dates = [
                ae.occurred_on for ae in acc_events if ae.kind == "objection_raised"
            ]
            first_obj = min(obj_dates) if obj_dates else None
            if (
                first_obj is not None
                and 0 <= (first_obj - delivery_dt).days <= 15
                and bundle.acceptance_date is not None
            ):
                acc_basis = f"end of written objection on {bundle.acceptance_date.strftime('%d/%m/%Y')}"
            elif bundle.acceptance_date is not None:
                acc_basis = f"deemed from delivery date {delivery_dt.strftime('%d/%m/%Y')}"
            else:
                acc_basis = "unremoved written objection"
            conf_dates = [
                ae.occurred_on for ae in acc_events if ae.kind == "buyer_confirmed"
            ]
            if conf_dates:
                acc_basis += (
                    f"; buyer confirmed on {min(conf_dates).strftime('%d/%m/%Y')}; "
                    "evidence of receipt, does not change the acceptance date"
                )

            snapshot_invoices.append(
                {
                    "invoice_id": str(inv.id),
                    "invoice_number": inv.invoice_number,
                    "invoice_date": inv.invoice_date.isoformat(),
                    "supply_date": inv.supply_date.isoformat(),
                    "acceptance_date": bundle.acceptance_date.isoformat()
                    if bundle.acceptance_date
                    else None,
                    "acceptance_basis": acc_basis,
                    "appointed_day": bundle.appointed_day.isoformat()
                    if bundle.appointed_day
                    else None,
                    "interest_start": bundle.interest_start.isoformat()
                    if bundle.interest_start
                    else None,
                    "taxable_value": str(inv.taxable_value),
                    "gst_amount": str(inv.gst_amount),
                    "total_amount": str(inv.total_amount),
                    "total_paid": str(bundle.total_paid),
                    "total_adjustments": str(bundle.total_adjustments),
                    "total_interest_charged": str(bundle.ledger.total_interest_charged),
                    "total_interest_paid": str(bundle.ledger.total_interest_paid),
                    "principal_remaining": str(bundle.ledger.principal_remaining),
                    "interest_unpaid": str(bundle.ledger.interest_unpaid_total),
                    "balance_due": str(bundle.ledger.balance_due),
                    "interest_working": working_snap,
                    "payments": payments_snap,
                    "adjustments": adjs_snap,
                    "eligibility": {"eligibility": elig.value, "reasons": elig_reasons},
                    "limitation": lim_dict,
                }
            )
            claim_inv_tuples.append(
                (inv.id, bundle.ledger.balance_due, bundle.ledger.interest_unpaid_total)
            )

    can_proceed = len(items) > 0 and all(len(it.blockers) == 0 for it in items)
    rates_used = [rate_meta_by_date[d] for d in sorted(used_rate_dates)]
    return (
        ClaimReadinessResponse(can_proceed=can_proceed, as_of=as_of, invoices=items),
        snapshot_invoices,
        rates_used,
        claim_inv_tuples,
    )


@router.post("/readiness", response_model=ClaimReadinessResponse)
def check_claim_readiness(
    payload: ClaimReadinessRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> ClaimReadinessResponse:
    buyer = db.execute(
        select(Buyer).where(
            Buyer.id == payload.buyer_id,
            Buyer.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if buyer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Buyer not found"
        )
    as_of = payload.as_of or today_ist()
    readiness, _, _, _ = _evaluate_readiness(
        db, ctx, buyer, payload.invoice_ids, as_of, lock_invoices=False
    )
    return readiness


@router.post(
    "",
    response_model=ClaimResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_claim(
    payload: ClaimCreateRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    buyer = db.execute(
        select(Buyer).where(
            Buyer.id == payload.buyer_id,
            Buyer.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if buyer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Buyer not found"
        )

    as_of = payload.as_of or today_ist()
    readiness, snap_invoices, rates_used, claim_inv_tuples = _evaluate_readiness(
        db, ctx, buyer, payload.invoice_ids, as_of, lock_invoices=True
    )
    if not readiness.can_proceed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Claim readiness check failed",
                "invoices": [i.model_dump(mode="json") for i in readiness.invoices],
            },
        )

    snapshot = {
        "as_of": as_of.isoformat(),
        "business": {
            "id": str(ctx.business.id),
            "name": ctx.business.name,
            "udyam_number": ctx.business.udyam_number,
            "udyam_date": ctx.business.udyam_date.isoformat()
            if ctx.business.udyam_date
            else None,
            "enterprise_class": ctx.business.enterprise_class,
        },
        "buyer": {
            "id": str(buyer.id),
            "name": buyer.name,
            "gstin": buyer.gstin,
            "ap_email": buyer.ap_email,
            "ap_phone": buyer.ap_phone,
        },
        "rates_used": rates_used,
        "invoices": snap_invoices,
        "totals": {
            "invoice_count": len(claim_inv_tuples),
            "total_balance_due": str(sum((t[1] for t in claim_inv_tuples), Decimal("0.00"))),
            "total_interest_unpaid": str(sum((t[2] for t in claim_inv_tuples), Decimal("0.00"))),
        },
    }

    claim = Claim(
        business_id=ctx.business.id,
        buyer_id=buyer.id,
        status="draft",
        as_of=as_of,
        snapshot=snapshot,
        created_by=ctx.user.id,
    )
    db.add(claim)
    db.flush()

    for inv_id, bal, int_unpaid in claim_inv_tuples:
        db.add(
            ClaimInvoice(
                business_id=ctx.business.id,
                claim_id=claim.id,
                invoice_id=inv_id,
                balance_due=bal,
                interest_unpaid=int_unpaid,
            )
        )

    db.add(
        ClaimEvent(
            business_id=ctx.business.id,
            claim_id=claim.id,
            kind="created",
            occurred_on=as_of,
            detail={"invoice_count": len(claim_inv_tuples)},
            actor_user_id=ctx.user.id,
        )
    )
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="claim.created",
        entity_type="claim",
        entity_id=claim.id,
        payload={
            "buyer_id": str(buyer.id),
            "invoice_count": len(claim_inv_tuples),
            "as_of": as_of.isoformat(),
        },
    )
    db.commit()
    db.refresh(claim)
    return _build_claim_response(db, claim)


@router.post("/{claim_id}/generate-pack", response_model=ClaimResponse)
def generate_claim_pack(
    claim_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    claim = _get_claim_or_404(db, ctx.business.id, claim_id)
    if claim.status not in ("draft", "failed", "ready"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot generate pack when claim status is '{claim.status}'",
        )

    req_count = int(
        db.execute(
            select(func.count(ClaimEvent.id)).where(
                ClaimEvent.business_id == ctx.business.id,
                ClaimEvent.claim_id == claim.id,
                ClaimEvent.kind == "pack_requested",
            )
        ).scalar_one()
    )
    claim.status = "generating"
    claim.generation_error = None
    claim.updated_at = datetime.now(timezone.utc)

    db.add(
        ClaimEvent(
            business_id=ctx.business.id,
            claim_id=claim.id,
            kind="pack_requested",
            occurred_on=today_ist(),
            detail={"attempt": req_count + 1},
            actor_user_id=ctx.user.id,
        )
    )
    enqueue(
        db,
        "build_claim_pack",
        {"claim_id": str(claim.id)},
        business_id=ctx.business.id,
        dedupe_key=f"claim_pack:{claim.id}:{req_count}",
    )
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="claim.pack_requested",
        entity_type="claim",
        entity_id=claim.id,
        payload={"attempt": req_count + 1},
    )
    db.commit()
    db.refresh(claim)
    in_process_scheduler.notify_job_enqueued(delay_seconds=2.0)
    return _build_claim_response(db, claim)


@router.get("", response_model=ClaimListResponse)
def list_claims(
    status_filter: str | None = Query(default=None, alias="status"),
    buyer_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> ClaimListResponse:
    filters = [Claim.business_id == ctx.business.id]
    if status_filter:
        filters.append(Claim.status == status_filter)
    if buyer_id:
        filters.append(Claim.buyer_id == buyer_id)

    total = int(
        db.execute(select(func.count(Claim.id)).where(*filters)).scalar_one()
    )
    rows = (
        db.execute(
            select(Claim)
            .where(*filters)
            .order_by(Claim.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return ClaimListResponse(
        items=[_build_claim_response(db, c) for c in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{claim_id}", response_model=ClaimResponse)
def get_claim(
    claim_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    claim = _get_claim_or_404(db, ctx.business.id, claim_id)
    return _build_claim_response(db, claim)


@router.get("/{claim_id}/download")
def download_claim_pack(
    claim_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> Response:
    claim = _get_claim_or_404(db, ctx.business.id, claim_id)
    if claim.status not in ("ready", "filed", "closed") or not claim.pack_storage_key:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Claim pack is not ready for download",
        )

    data = get_storage_backend().get(claim.pack_storage_key)
    actual_sha256 = hashlib.sha256(data).hexdigest()
    if actual_sha256 != claim.pack_sha256:
        write_audit(
            db,
            business_id=ctx.business.id,
            actor_user_id=ctx.user.id,
            action="claim.integrity_error",
            entity_type="claim",
            entity_id=claim.id,
            payload={"expected": claim.pack_sha256, "actual": actual_sha256},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Claim pack integrity check failed",
        )

    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="claim-pack-{claim.id}.zip"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{claim_id}/filed", response_model=ClaimResponse)
def mark_claim_filed(
    claim_id: uuid.UUID,
    payload: ClaimFiledRequest,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    claim = _get_claim_or_404(db, ctx.business.id, claim_id)
    if claim.status != "ready":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Claim must be in 'ready' status to mark as filed",
        )
    if payload.filed_on > today_ist():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="filed_on cannot be in the future",
        )

    claim.status = "filed"
    claim.filed_on = payload.filed_on
    claim.portal_reference = payload.portal_reference
    claim.council_name = payload.council_name
    claim.updated_at = datetime.now(timezone.utc)

    db.add(
        ClaimEvent(
            business_id=ctx.business.id,
            claim_id=claim.id,
            kind="filed",
            occurred_on=payload.filed_on,
            detail={
                "portal_reference": payload.portal_reference,
                "council_name": payload.council_name,
            },
            actor_user_id=ctx.user.id,
        )
    )
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="claim.filed",
        entity_type="claim",
        entity_id=claim.id,
        payload={"filed_on": payload.filed_on.isoformat()},
    )
    db.commit()
    db.refresh(claim)
    return _build_claim_response(db, claim)


@router.post("/{claim_id}/events", response_model=ClaimEventResponse, status_code=status.HTTP_201_CREATED)
def add_claim_event(
    claim_id: uuid.UUID,
    payload: ClaimEventCreate,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> ClaimEventResponse:
    claim = _get_claim_or_404(db, ctx.business.id, claim_id)
    if claim.status != "filed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Claim events can only be added while claim status is 'filed'",
        )
    ev = ClaimEvent(
        business_id=ctx.business.id,
        claim_id=claim.id,
        kind=payload.kind,
        occurred_on=payload.occurred_on,
        detail=payload.detail,
        actor_user_id=ctx.user.id,
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ClaimEventResponse.model_validate(ev)


@router.post("/{claim_id}/close", response_model=ClaimResponse)
def close_claim(
    claim_id: uuid.UUID,
    payload: ClaimCloseRequest,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    claim = _get_claim_or_404(db, ctx.business.id, claim_id)
    if claim.status != "filed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only filed claims can be closed",
        )

    event_kind_map = {
        "settled": "settled",
        "withdrawn": "withdrawn",
        "award_received": "award",
        "other": "status_update",
    }
    claim.status = "closed"
    claim.closed_on = payload.closed_on
    claim.closed_reason = payload.closed_reason
    claim.updated_at = datetime.now(timezone.utc)

    db.add(
        ClaimEvent(
            business_id=ctx.business.id,
            claim_id=claim.id,
            kind=event_kind_map[payload.closed_reason],
            occurred_on=payload.closed_on,
            detail={"closed_reason": payload.closed_reason, "note": payload.note},
            actor_user_id=ctx.user.id,
        )
    )
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="claim.closed",
        entity_type="claim",
        entity_id=claim.id,
        payload={"closed_reason": payload.closed_reason},
    )
    db.commit()
    db.refresh(claim)
    return _build_claim_response(db, claim)
