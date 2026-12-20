import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, get_business_context, require_role
from app.core.audit import write_audit
from app.core.invoice_helpers import today_ist
from app.core.payment_helpers import compute_invoice_ledger_bundle
from app.db.session import get_db
from app.domain.reminders import PromiseStatus, promise_status
from app.jobs.handlers import _paid_after_promise
from app.models.invoice import Invoice
from app.models.reminder import Promise
from app.schemas.reminder import (
    PromiseCancelRequest,
    PromiseCreateRequest,
    PromiseResponse,
)

router = APIRouter(tags=["promises"])


def _to_promise_response(db: Session, pr: Promise, as_of) -> PromiseResponse:
    if pr.cancelled_at is not None:
        stat = PromiseStatus.CANCELLED.value
    else:
        paid_after = _paid_after_promise(db, pr.business_id, pr.invoice_id, pr.created_at)
        stat = promise_status(
            promised_on=pr.promised_on,
            balance_at_promise=pr.balance_at_promise,
            promised_amount=pr.promised_amount,
            paid_after_promise=paid_after,
            as_of=as_of,
        ).value
    return PromiseResponse(
        id=pr.id,
        business_id=pr.business_id,
        invoice_id=pr.invoice_id,
        buyer_id=pr.buyer_id,
        promised_on=pr.promised_on,
        promised_amount=pr.promised_amount,
        balance_at_promise=pr.balance_at_promise,
        source=pr.source,
        note=pr.note,
        status=stat,
        recorded_by=pr.recorded_by,
        created_at=pr.created_at,
        cancelled_at=pr.cancelled_at,
        cancelled_reason=pr.cancelled_reason,
    )


@router.post(
    "/businesses/{business_id}/invoices/{invoice_id}/promises",
    response_model=PromiseResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_promise(
    invoice_id: uuid.UUID,
    payload: PromiseCreateRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant", "staff")),
    db: Session = Depends(get_db),
) -> PromiseResponse:
    inv = db.execute(
        select(Invoice).where(
            Invoice.id == invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if inv.confirmed_at is None or inv.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invoice must be confirmed and not cancelled",
        )

    today = today_ist()
    if payload.promised_on > today + timedelta(days=90):
        raise HTTPException(
            status_code=422,
            detail="promised_on cannot be more than 90 days ahead",
        )
    if payload.promised_on < today - timedelta(days=7):
        raise HTTPException(
            status_code=422,
            detail="promised_on cannot be earlier than 7 days ago",
        )

    try:
        bundle = compute_invoice_ledger_bundle(db, inv, as_of=today)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    balance_now = (
        bundle.ledger.balance_due
        if bundle.ledger is not None
        else max(Decimal("0.00"), inv.total_amount - bundle.total_paid - bundle.total_adjustments)
    )

    pr = Promise(
        business_id=ctx.business.id,
        invoice_id=inv.id,
        buyer_id=inv.buyer_id,
        promised_on=payload.promised_on,
        promised_amount=payload.promised_amount,
        balance_at_promise=balance_now,
        source=payload.source,
        note=payload.note,
        recorded_by=ctx.user.id,
    )
    db.add(pr)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="promise.created",
        entity_type="promise",
        entity_id=pr.id,
        payload={
            "invoice_id": str(inv.id),
            "promised_on": str(pr.promised_on),
            "source": pr.source,
        },
    )
    db.commit()
    db.refresh(pr)
    return _to_promise_response(db, pr, today)


@router.get(
    "/businesses/{business_id}/invoices/{invoice_id}/promises",
    response_model=list[PromiseResponse],
)
def list_promises(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[PromiseResponse]:
    inv = db.execute(
        select(Invoice.id).where(
            Invoice.id == invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    rows = (
        db.execute(
            select(Promise)
            .where(
                Promise.business_id == ctx.business.id,
                Promise.invoice_id == invoice_id,
            )
            .order_by(Promise.created_at.desc())
        )
        .scalars()
        .all()
    )
    today = today_ist()
    return [_to_promise_response(db, r, today) for r in rows]


@router.post(
    "/businesses/{business_id}/promises/{promise_id}/cancel",
    response_model=PromiseResponse,
)
def cancel_promise(
    promise_id: uuid.UUID,
    payload: PromiseCancelRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> PromiseResponse:
    pr = db.execute(
        select(Promise).where(
            Promise.id == promise_id,
            Promise.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if pr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Promise not found")
    if pr.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Promise is already cancelled",
        )

    pr.cancelled_at = datetime.now(timezone.utc)
    pr.cancelled_reason = payload.reason
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="promise.cancelled",
        entity_type="promise",
        entity_id=pr.id,
        payload={"reason": payload.reason[:200]},
    )
    db.commit()
    db.refresh(pr)
    return _to_promise_response(db, pr, today_ist())
