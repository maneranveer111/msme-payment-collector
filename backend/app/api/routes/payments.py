import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, get_business_context, require_role
from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.invoice_helpers import today_ist
from app.core.payment_helpers import (
    DerivedPaymentState,
    compute_invoice_ledger_bundle,
    derive_payment_status,
    get_payment_allocated_total,
    get_payment_invoice_allocated_total,
)
from app.domain.ledger import LedgerEvent, LedgerEventKind, OverpaymentError, format_inr
from app.db.session import get_db
from app.models.buyer import Buyer
from app.models.invoice import Invoice
from app.models.payment import (
    Adjustment,
    AdjustmentVoid,
    Payment,
    PaymentAllocation,
    PaymentEvent,
)
from app.schemas.payment import (
    AdjustmentCreate,
    AdjustmentResponse,
    AdjustmentVoidRequest,
    AllocationInput,
    AutoAllocateItem,
    AutoAllocateResponse,
    InvoiceLedgerResponse,
    LedgerLineResponse,
    PaymentAllocationResponse,
    PaymentCreate,
    PaymentEventCreate,
    PaymentEventResponse,
    PaymentListResponse,
    PaymentReceiptInvoice,
    PaymentReceiptResponse,
    PaymentResponse,
)

router = APIRouter(tags=["payments"])


def _short_note(text: str | None) -> str | None:
    if text is None:
        return None
    return text[:200]


def _build_payment_response(
    db: Session,
    payment: Payment,
    warnings: list[str] | None = None,
    include_details: bool = True,
) -> PaymentResponse:
    events = list(
        db.execute(
            select(PaymentEvent)
            .where(
                PaymentEvent.business_id == payment.business_id,
                PaymentEvent.payment_id == payment.id,
            )
            .order_by(PaymentEvent.occurred_on.asc(), PaymentEvent.created_at.asc())
        )
        .scalars()
        .all()
    )
    allocations = list(
        db.execute(
            select(PaymentAllocation)
            .where(
                PaymentAllocation.business_id == payment.business_id,
                PaymentAllocation.payment_id == payment.id,
            )
            .order_by(PaymentAllocation.created_at.asc())
        )
        .scalars()
        .all()
    )
    info = derive_payment_status(payment, events)
    alloc_total = sum((a.amount for a in allocations), Decimal("0.00")).quantize(
        Decimal("0.01")
    )
    alloc_items: list[PaymentAllocationResponse] = []
    if include_details and allocations:
        inv_ids = list({a.invoice_id for a in allocations})
        inv_num_map = {
            row[0]: row[1]
            for row in db.execute(
                select(Invoice.id, Invoice.invoice_number).where(
                    Invoice.business_id == payment.business_id,
                    Invoice.id.in_(inv_ids),
                )
            ).all()
        }
        for a in allocations:
            item = PaymentAllocationResponse.model_validate(a)
            item.invoice_number = inv_num_map.get(a.invoice_id)
            alloc_items.append(item)

    return PaymentResponse(
        id=payment.id,
        business_id=payment.business_id,
        buyer_id=payment.buyer_id,
        mode=payment.mode,
        amount=payment.amount,
        received_on=payment.received_on,
        reference=payment.reference,
        cheque_number=payment.cheque_number,
        cheque_date=payment.cheque_date,
        bank_name=payment.bank_name,
        note=payment.note,
        state=info.state.value,
        effective_on=info.effective_on,
        verified=info.verified,
        allocated_total=alloc_total,
        unallocated_amount=payment.amount - alloc_total,
        warnings=warnings or [],
        events=[PaymentEventResponse.model_validate(e) for e in events]
        if include_details
        else [],
        allocations=alloc_items,
        created_at=payment.created_at,
    )


def _get_payment_or_404(
    db: Session, business_id: uuid.UUID, payment_id: uuid.UUID
) -> Payment:
    pmt = db.execute(
        select(Payment).where(
            Payment.id == payment_id,
            Payment.business_id == business_id,
        )
    ).scalar_one_or_none()
    if pmt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )
    return pmt


def _get_locked_confirmed_invoice(
    db: Session, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> Invoice:
    inv = db.execute(
        select(Invoice)
        .where(
            Invoice.id == invoice_id,
            Invoice.business_id == business_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found",
        )
    if inv.confirmed_at is None or inv.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invoice must be confirmed and not cancelled",
        )
    return inv


class ConflictDetailError(Exception):
    """409 error carrying machine-readable code and max_allowed alongside detail."""

    def __init__(self, detail: str, code: str, max_allowed: Decimal) -> None:
        self.detail = detail
        self.code = code
        self.max_allowed = max_allowed
        super().__init__(detail)


def _apply_allocation_checked(
    db: Session,
    ctx: BusinessContext,
    payment: Payment,
    info,
    invoice: Invoice,
    amount: Decimal,
) -> PaymentAllocation:
    if info.state != DerivedPaymentState.EFFECTIVE or info.effective_on is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot allocate payment in state '{info.state.value}'; payment must be EFFECTIVE",
        )
    if invoice.buyer_id != payment.buyer_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invoice buyer does not match payment buyer",
        )
    allocated_now = get_payment_allocated_total(db, ctx.business.id, payment.id)
    if allocated_now + amount > payment.amount:
        rem = payment.amount - allocated_now
        raise ConflictDetailError(
            detail=f"Allocation exceeds unallocated payment amount ({format_inr(rem)}).",
            code="EXCEEDS_UNALLOCATED_PAYMENT",
            max_allowed=rem,
        )

    # Dry-run ledger check as of max(payment.effective_on, today_ist()) so interest is consistent
    as_of = info.effective_on
    extra = [LedgerEvent(info.effective_on, amount, LedgerEventKind.PAYMENT, seq=999999)]
    try:
        compute_invoice_ledger_bundle(db, invoice, as_of=as_of, extra_events=extra)
    except OverpaymentError as exc:
        raise ConflictDetailError(
            detail=str(exc),
            code="OVERPAYMENT",
            max_allowed=exc.max_allowed,
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    alloc = PaymentAllocation(
        business_id=ctx.business.id,
        payment_id=payment.id,
        invoice_id=invoice.id,
        amount=amount,
        created_by=ctx.user.id,
    )
    db.add(alloc)
    db.flush()
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="payment.allocated",
        entity_type="payment_allocation",
        entity_id=alloc.id,
        payload={
            "payment_id": str(payment.id),
            "invoice_id": str(invoice.id),
            "amount": str(amount),
        },
    )
    return alloc


@router.post(
    "/businesses/{business_id}/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_payment(
    payload: PaymentCreate,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> PaymentResponse:
    buyer = db.execute(
        select(Buyer).where(
            Buyer.id == payload.buyer_id,
            Buyer.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if buyer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Buyer not found in this business",
        )

    idem_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    if idem_key is not None:
        existing = db.execute(
            select(Payment).where(
                Payment.business_id == ctx.business.id,
                Payment.idempotency_key == idem_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            same_body = (
                existing.buyer_id == payload.buyer_id
                and existing.mode == payload.mode
                and existing.amount == payload.amount
                and existing.received_on == payload.received_on
                and existing.reference == payload.reference
                and existing.cheque_number == payload.cheque_number
            )
            if not same_body:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency-Key already used with a different payment payload",
                )
            response.status_code = status.HTTP_200_OK
            return _build_payment_response(db, existing)

    warnings: list[str] = []
    dup_query = select(Payment.id).where(
        Payment.business_id == ctx.business.id,
        Payment.buyer_id == payload.buyer_id,
        Payment.amount == payload.amount,
        Payment.mode == payload.mode,
        Payment.received_on == payload.received_on,
    )
    if payload.reference is None:
        dup_query = dup_query.where(Payment.reference.is_(None))
    else:
        dup_query = dup_query.where(Payment.reference == payload.reference)
    if db.execute(dup_query.limit(1)).scalar_one_or_none() is not None:
        warnings.append("possible_duplicate")

    settings = get_settings()
    if payload.mode == "cash" and payload.amount > Decimal(settings.CASH_WARN_LIMIT):
        warnings.append("cash_over_limit")

    payment = Payment(
        business_id=ctx.business.id,
        buyer_id=payload.buyer_id,
        mode=payload.mode,
        amount=payload.amount,
        received_on=payload.received_on,
        reference=payload.reference,
        cheque_number=payload.cheque_number.strip() if payload.cheque_number else None,
        cheque_date=payload.cheque_date,
        bank_name=payload.bank_name,
        note=payload.note,
        idempotency_key=idem_key,
        created_by=ctx.user.id,
    )
    db.add(payment)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="payment.recorded",
        entity_type="payment",
        entity_id=payment.id,
        payload={
            "buyer_id": str(payment.buyer_id),
            "mode": payment.mode,
            "amount": str(payment.amount),
            "received_on": str(payment.received_on),
            "note": _short_note(payment.note),
        },
    )

    if payload.allocations:
        info = derive_payment_status(payment, [])
        for alloc_in in payload.allocations:
            inv = _get_locked_confirmed_invoice(db, ctx.business.id, alloc_in.invoice_id)
            _apply_allocation_checked(db, ctx, payment, info, inv, alloc_in.amount)

    db.commit()
    db.refresh(payment)
    return _build_payment_response(db, payment, warnings=warnings)


@router.get("/businesses/{business_id}/payments", response_model=PaymentListResponse)
def list_payments(
    buyer_id: uuid.UUID | None = Query(default=None),
    mode: str | None = Query(default=None),
    state: str | None = Query(default=None),
    verified: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> PaymentListResponse:
    filters = [Payment.business_id == ctx.business.id]
    if buyer_id is not None:
        filters.append(Payment.buyer_id == buyer_id)
    if mode:
        filters.append(Payment.mode == mode.strip().lower())

    payments = (
        db.execute(
            select(Payment)
            .where(*filters)
            .order_by(Payment.received_on.desc(), Payment.created_at.desc())
        )
        .scalars()
        .all()
    )
    enriched: list[PaymentResponse] = []
    for p in payments:
        pr = _build_payment_response(db, p, include_details=False)
        if state and pr.state != state.strip().upper():
            continue
        if verified is not None and pr.verified != verified:
            continue
        enriched.append(pr)

    total = len(enriched)
    return PaymentListResponse(
        items=enriched[offset : offset + limit],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/businesses/{business_id}/payments/{payment_id}", response_model=PaymentResponse)
def get_payment(
    payment_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> PaymentResponse:
    pmt = _get_payment_or_404(db, ctx.business.id, payment_id)
    return _build_payment_response(db, pmt, include_details=True)


@router.post(
    "/businesses/{business_id}/payments/{payment_id}/events",
    response_model=PaymentEventResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_payment_event(
    payment_id: uuid.UUID,
    payload: PaymentEventCreate,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> PaymentEvent:
    if payload.kind in ("verified", "reversed") and ctx.role not in ("owner", "accountant"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only owner or accountant may record verified or reversed events",
        )

    pmt = _get_payment_or_404(db, ctx.business.id, payment_id)
    existing_events = list(
        db.execute(
            select(PaymentEvent).where(
                PaymentEvent.business_id == ctx.business.id,
                PaymentEvent.payment_id == pmt.id,
            )
        )
        .scalars()
        .all()
    )
    info = derive_payment_status(pmt, existing_events)

    if payload.kind == "deposited":
        if pmt.mode != "cheque":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only cheque payments can be marked deposited",
            )
        if info.has_reversed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot deposit a reversed payment",
            )
        if info.has_deposited:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cheque is already deposited",
            )
        if info.has_cleared or info.has_bounced:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cheque has already cleared or bounced",
            )
    elif payload.kind == "cleared":
        if pmt.mode != "cheque":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only cheque payments can be marked cleared",
            )
        if not info.has_deposited:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cheque must be deposited before it can clear",
            )
        if info.has_bounced:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot clear a bounced cheque",
            )
        if info.has_cleared:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cheque is already cleared",
            )
        if pmt.cheque_date is not None and payload.occurred_on < pmt.cheque_date:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Post-dated cheque cannot clear before cheque_date ({pmt.cheque_date})",
            )
    elif payload.kind == "bounced":
        if pmt.mode != "cheque":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only cheque payments can bounce",
            )
        if not info.has_deposited:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cheque must be deposited before it can bounce",
            )
        if info.has_cleared:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot bounce a cheque after it has cleared",
            )
        if info.has_bounced:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cheque is already bounced",
            )
    elif payload.kind == "verified":
        if info.verified:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Payment is already verified",
            )
        if info.state != DerivedPaymentState.EFFECTIVE:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only EFFECTIVE payments can be verified",
            )
    elif payload.kind == "reversed":
        if info.has_reversed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Payment is already reversed",
            )
        active_alloc = get_payment_allocated_total(db, ctx.business.id, pmt.id)
        if active_alloc > Decimal("0.00"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Release active allocations before reversing this payment",
            )

    ev = PaymentEvent(
        business_id=ctx.business.id,
        payment_id=pmt.id,
        kind=payload.kind,
        occurred_on=payload.occurred_on,
        method=payload.method,
        reference=payload.reference,
        note=payload.note,
        created_by=ctx.user.id,
    )
    db.add(ev)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action=f"payment.{payload.kind}",
        entity_type="payment_event",
        entity_id=ev.id,
        payload={
            "payment_id": str(pmt.id),
            "occurred_on": str(payload.occurred_on),
            "method": payload.method,
            "note": _short_note(payload.note),
        },
    )
    db.commit()
    db.refresh(ev)
    return ev


@router.post(
    "/businesses/{business_id}/payments/{payment_id}/allocations",
    response_model=PaymentAllocationResponse,
    status_code=status.HTTP_201_CREATED,
)
def allocate_payment(
    payment_id: uuid.UUID,
    payload: AllocationInput,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> PaymentAllocation:
    pmt = db.execute(
        select(Payment)
        .where(Payment.id == payment_id, Payment.business_id == ctx.business.id)
        .with_for_update()
    ).scalar_one_or_none()
    if pmt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )
    events = list(
        db.execute(
            select(PaymentEvent).where(
                PaymentEvent.business_id == ctx.business.id,
                PaymentEvent.payment_id == pmt.id,
            )
        )
        .scalars()
        .all()
    )
    info = derive_payment_status(pmt, events)
    inv = _get_locked_confirmed_invoice(db, ctx.business.id, payload.invoice_id)

    alloc = _apply_allocation_checked(db, ctx, pmt, info, inv, payload.amount)
    db.commit()
    db.refresh(alloc)
    return alloc


@router.post(
    "/businesses/{business_id}/payments/{payment_id}/allocations/release",
    response_model=PaymentAllocationResponse,
    status_code=status.HTTP_201_CREATED,
)
def release_allocation(
    payment_id: uuid.UUID,
    payload: AllocationInput,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> PaymentAllocation:
    pmt = _get_payment_or_404(db, ctx.business.id, payment_id)
    _get_locked_confirmed_invoice(db, ctx.business.id, payload.invoice_id)

    net_on_inv = get_payment_invoice_allocated_total(
        db, ctx.business.id, pmt.id, payload.invoice_id
    )
    if payload.amount > net_on_inv:
        raise ConflictDetailError(
            detail=f"Cannot release {format_inr(payload.amount)}; net allocated to this invoice is {format_inr(net_on_inv)}.",
            code="RELEASE_EXCEEDS_ALLOCATED",
            max_allowed=net_on_inv,
        )

    rel = PaymentAllocation(
        business_id=ctx.business.id,
        payment_id=pmt.id,
        invoice_id=payload.invoice_id,
        amount=-payload.amount,
        created_by=ctx.user.id,
    )
    db.add(rel)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="payment.allocation_released",
        entity_type="payment_allocation",
        entity_id=rel.id,
        payload={
            "payment_id": str(pmt.id),
            "invoice_id": str(payload.invoice_id),
            "amount": str(payload.amount),
        },
    )
    db.commit()
    db.refresh(rel)
    return rel


@router.post(
    "/businesses/{business_id}/payments/{payment_id}/auto-allocate",
    response_model=AutoAllocateResponse,
)
def auto_allocate_payment(
    payment_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> AutoAllocateResponse:
    pmt = db.execute(
        select(Payment)
        .where(Payment.id == payment_id, Payment.business_id == ctx.business.id)
        .with_for_update()
    ).scalar_one_or_none()
    if pmt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )
    events = list(
        db.execute(
            select(PaymentEvent).where(
                PaymentEvent.business_id == ctx.business.id,
                PaymentEvent.payment_id == pmt.id,
            )
        )
        .scalars()
        .all()
    )
    info = derive_payment_status(pmt, events)
    if info.state != DerivedPaymentState.EFFECTIVE or info.effective_on is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payment must be EFFECTIVE to auto-allocate",
        )

    allocated_now = get_payment_allocated_total(db, ctx.business.id, pmt.id)
    remaining = pmt.amount - allocated_now
    if remaining <= Decimal("0.00"):
        return AutoAllocateResponse(
            payment_id=pmt.id,
            allocated_now=Decimal("0.00"),
            unallocated_remaining=Decimal("0.00"),
            allocations=[],
        )

    invoices = (
        db.execute(
            select(Invoice)
            .where(
                Invoice.business_id == ctx.business.id,
                Invoice.buyer_id == pmt.buyer_id,
                Invoice.confirmed_at.is_not(None),
                Invoice.cancelled_at.is_(None),
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )

    candidates: list[tuple[date, date, Invoice, Decimal]] = []
    for inv in invoices:
        try:
            bundle = compute_invoice_ledger_bundle(db, inv, as_of=info.effective_on)
        except ValueError:
            continue
        if bundle.ledger is None or bundle.ledger.balance_due <= Decimal("0.00"):
            continue
        sort_app = bundle.appointed_day or inv.invoice_date
        candidates.append((sort_app, inv.invoice_date, inv, bundle.ledger.balance_due))

    candidates.sort(key=lambda t: (t[0], t[1]))

    applied_items: list[AutoAllocateItem] = []
    total_allocated_now = Decimal("0.00")
    for _, _, inv, bal_due in candidates:
        if remaining <= Decimal("0.00"):
            break
        take = min(remaining, bal_due)
        alloc = PaymentAllocation(
            business_id=ctx.business.id,
            payment_id=pmt.id,
            invoice_id=inv.id,
            amount=take,
            created_by=ctx.user.id,
        )
        db.add(alloc)
        remaining -= take
        total_allocated_now += take
        applied_items.append(
            AutoAllocateItem(
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                amount=take,
            )
        )

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="payment.auto_allocated",
        entity_type="payment",
        entity_id=pmt.id,
        payload={
            "allocated_now": str(total_allocated_now),
            "invoice_count": len(applied_items),
        },
    )
    db.commit()

    return AutoAllocateResponse(
        payment_id=pmt.id,
        allocated_now=total_allocated_now,
        unallocated_remaining=remaining,
        allocations=applied_items,
    )


@router.get(
    "/businesses/{business_id}/payments/{payment_id}/receipt",
    response_model=PaymentReceiptResponse,
)
def get_payment_receipt(
    payment_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> PaymentReceiptResponse:
    pmt = _get_payment_or_404(db, ctx.business.id, payment_id)
    buyer = db.execute(
        select(Buyer).where(
            Buyer.id == pmt.buyer_id,
            Buyer.business_id == ctx.business.id,
        )
    ).scalar_one()
    pr = _build_payment_response(db, pmt, include_details=True)

    # Aggregate net allocations per invoice
    by_inv: dict[uuid.UUID, Decimal] = {}
    for a in pr.allocations:
        by_inv[a.invoice_id] = by_inv.get(a.invoice_id, Decimal("0.00")) + a.amount

    inv_items: list[PaymentReceiptInvoice] = []
    if by_inv:
        inv_map = {
            inv.id: inv.invoice_number
            for inv in db.execute(
                select(Invoice).where(
                    Invoice.business_id == ctx.business.id,
                    Invoice.id.in_(list(by_inv.keys())),
                )
            )
            .scalars()
            .all()
        }
        for iid, amt in by_inv.items():
            if amt > Decimal("0.00"):
                inv_items.append(
                    PaymentReceiptInvoice(
                        invoice_id=iid,
                        invoice_number=inv_map.get(iid, ""),
                        amount=amt,
                    )
                )

    cash_note = (
        "Cash payment: please obtain the buyer's signature on a printed copy of this receipt."
        if pmt.mode == "cash"
        else None
    )
    return PaymentReceiptResponse(
        payment_id=pmt.id,
        business_name=ctx.business.name,
        buyer_name=buyer.name,
        amount=pmt.amount,
        mode=pmt.mode,
        received_on=pmt.received_on,
        effective_on=pr.effective_on,
        verified=pr.verified,
        reference=pmt.reference,
        invoices=inv_items,
        cash_signature_note=cash_note,
    )


@router.post(
    "/businesses/{business_id}/invoices/{invoice_id}/adjustments",
    response_model=AdjustmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_adjustment(
    invoice_id: uuid.UUID,
    payload: AdjustmentCreate,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> AdjustmentResponse:
    inv = _get_locked_confirmed_invoice(db, ctx.business.id, invoice_id)

    ledger_kind = (
        LedgerEventKind.INTEREST_WAIVER
        if payload.kind == "interest_waiver"
        else LedgerEventKind.PRINCIPAL_ADJUSTMENT
    )
    extra = [LedgerEvent(payload.effective_on, payload.amount, ledger_kind, seq=999999)]
    try:
        compute_invoice_ledger_bundle(
            db, inv, as_of=payload.effective_on, extra_events=extra
        )
    except OverpaymentError as exc:
        raise ConflictDetailError(
            detail=str(exc),
            code="OVERPAYMENT",
            max_allowed=exc.max_allowed,
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    adj = Adjustment(
        business_id=ctx.business.id,
        invoice_id=inv.id,
        kind=payload.kind,
        amount=payload.amount,
        effective_on=payload.effective_on,
        reason=payload.reason,
        reference=payload.reference,
        created_by=ctx.user.id,
    )
    db.add(adj)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="adjustment.created",
        entity_type="adjustment",
        entity_id=adj.id,
        payload={
            "invoice_id": str(inv.id),
            "kind": adj.kind,
            "amount": str(adj.amount),
            "effective_on": str(adj.effective_on),
            "reason": _short_note(adj.reason),
        },
    )
    db.commit()
    db.refresh(adj)

    return AdjustmentResponse(
        id=adj.id,
        business_id=adj.business_id,
        invoice_id=adj.invoice_id,
        kind=adj.kind,
        amount=adj.amount,
        effective_on=adj.effective_on,
        reason=adj.reason,
        reference=adj.reference,
        voided=False,
        void_reason=None,
        created_by=adj.created_by,
        created_at=adj.created_at,
    )


@router.get(
    "/businesses/{business_id}/invoices/{invoice_id}/adjustments",
    response_model=list[AdjustmentResponse],
)
def list_adjustments(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[AdjustmentResponse]:
    inv = db.execute(
        select(Invoice.id).where(
            Invoice.id == invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found",
        )

    adjs = (
        db.execute(
            select(Adjustment)
            .where(
                Adjustment.business_id == ctx.business.id,
                Adjustment.invoice_id == invoice_id,
            )
            .order_by(Adjustment.effective_on.asc(), Adjustment.created_at.asc())
        )
        .scalars()
        .all()
    )
    voids_map = {
        v.adjustment_id: v.reason
        for v in db.execute(
            select(AdjustmentVoid).where(
                AdjustmentVoid.business_id == ctx.business.id
            )
        )
        .scalars()
        .all()
    }
    return [
        AdjustmentResponse(
            id=a.id,
            business_id=a.business_id,
            invoice_id=a.invoice_id,
            kind=a.kind,
            amount=a.amount,
            effective_on=a.effective_on,
            reason=a.reason,
            reference=a.reference,
            voided=a.id in voids_map,
            void_reason=voids_map.get(a.id),
            created_by=a.created_by,
            created_at=a.created_at,
        )
        for a in adjs
    ]


@router.post(
    "/businesses/{business_id}/invoices/{invoice_id}/adjustments/{adj_id}/void",
    response_model=AdjustmentResponse,
)
def void_adjustment(
    invoice_id: uuid.UUID,
    adj_id: uuid.UUID,
    payload: AdjustmentVoidRequest,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> AdjustmentResponse:
    adj = db.execute(
        select(Adjustment).where(
            Adjustment.id == adj_id,
            Adjustment.invoice_id == invoice_id,
            Adjustment.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if adj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Adjustment not found",
        )
    existing_void = db.execute(
        select(AdjustmentVoid).where(AdjustmentVoid.adjustment_id == adj.id)
    ).scalar_one_or_none()
    if existing_void is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Adjustment is already voided",
        )

    void_row = AdjustmentVoid(
        business_id=ctx.business.id,
        adjustment_id=adj.id,
        reason=payload.reason,
        voided_by=ctx.user.id,
    )
    db.add(void_row)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="adjustment.voided",
        entity_type="adjustment_void",
        entity_id=void_row.id,
        payload={
            "adjustment_id": str(adj.id),
            "invoice_id": str(invoice_id),
            "reason": _short_note(payload.reason),
        },
    )
    db.commit()

    return AdjustmentResponse(
        id=adj.id,
        business_id=adj.business_id,
        invoice_id=adj.invoice_id,
        kind=adj.kind,
        amount=adj.amount,
        effective_on=adj.effective_on,
        reason=adj.reason,
        reference=adj.reference,
        voided=True,
        void_reason=payload.reason,
        created_by=adj.created_by,
        created_at=adj.created_at,
    )


@router.get(
    "/businesses/{business_id}/invoices/{invoice_id}/ledger",
    response_model=InvoiceLedgerResponse,
)
def get_invoice_ledger(
    invoice_id: uuid.UUID,
    as_of: date | None = Query(default=None),
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> InvoiceLedgerResponse:
    inv = db.execute(
        select(Invoice).where(
            Invoice.id == invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found",
        )
    effective_as_of = as_of or today_ist()
    try:
        bundle = compute_invoice_ledger_bundle(db, inv, as_of=effective_as_of)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    if bundle.ledger is None:
        return InvoiceLedgerResponse(
            invoice_id=inv.id,
            as_of=effective_as_of,
            interest_start=bundle.interest_start,
            payment_order=bundle.payment_order,
            partial_period_method=bundle.partial_period_method,
            interest_includes_gst=bundle.interest_includes_gst,
            principal_remaining=bundle.principal_base,
            non_interest_remaining=bundle.non_interest_base,
            interest_capitalized_unpaid=Decimal("0.00"),
            interest_accrued_unpaid=Decimal("0.00"),
            interest_unpaid_total=Decimal("0.00"),
            total_interest_charged=Decimal("0.00"),
            total_interest_paid=Decimal("0.00"),
            total_payments_applied=Decimal("0.00"),
            balance_due=inv.total_amount,
            lines=[],
        )

    led = bundle.ledger
    return InvoiceLedgerResponse(
        invoice_id=inv.id,
        as_of=effective_as_of,
        interest_start=bundle.interest_start,
        payment_order=bundle.payment_order,
        partial_period_method=bundle.partial_period_method,
        interest_includes_gst=bundle.interest_includes_gst,
        principal_remaining=led.principal_remaining,
        non_interest_remaining=led.non_interest_remaining,
        interest_capitalized_unpaid=led.interest_capitalized_unpaid,
        interest_accrued_unpaid=led.interest_accrued_unpaid,
        interest_unpaid_total=led.interest_unpaid_total,
        total_interest_charged=led.total_interest_charged,
        total_interest_paid=led.total_interest_paid,
        total_payments_applied=led.total_payments_applied,
        balance_due=led.balance_due,
        lines=[
            LedgerLineResponse(
                line_date=ln.line_date,
                kind=ln.kind,
                description=ln.description,
                amount=ln.amount,
                principal_after=ln.principal_after,
                interest_unpaid_after=ln.interest_unpaid_after,
                balance_after=ln.balance_after,
                period_start=ln.period_start,
                period_end=ln.period_end,
                applied_to_interest=ln.applied_to_interest,
                applied_to_principal=ln.applied_to_principal,
            )
            for ln in led.lines
        ],
    )
