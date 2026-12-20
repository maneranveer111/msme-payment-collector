import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, require_role
from app.core.audit import write_audit
from app.core.invoice_helpers import today_ist
from app.core.payment_helpers import compute_invoice_ledger_bundle
from app.db.session import get_db
from app.models.claim import DebtAcknowledgement, InvoiceWriteOff
from app.models.document import Document
from app.models.invoice import Invoice
from app.schemas.claim import (
    AcknowledgementCreate,
    AcknowledgementResponse,
    WriteOffCreate,
    WriteOffResponse,
)

router = APIRouter(
    prefix="/businesses/{business_id}/invoices/{invoice_id}",
    tags=["acknowledgements-writeoffs"],
)


def _get_confirmed_invoice(
    db: Session, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> Invoice:
    inv = db.execute(
        select(Invoice).where(
            Invoice.id == invoice_id,
            Invoice.business_id == business_id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found"
        )
    if inv.confirmed_at is None or inv.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invoice must be confirmed and not cancelled",
        )
    return inv


@router.post(
    "/acknowledgements",
    response_model=AcknowledgementResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_acknowledgement(
    invoice_id: uuid.UUID,
    payload: AcknowledgementCreate,
    ctx: BusinessContext = Depends(require_role("owner", "accountant", "staff")),
    db: Session = Depends(get_db),
) -> AcknowledgementResponse:
    inv = _get_confirmed_invoice(db, ctx.business.id, invoice_id)
    today = today_ist()
    if payload.acknowledged_on > today:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="acknowledged_on cannot be in the future",
        )
    if payload.acknowledged_on < inv.invoice_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="acknowledged_on cannot be before the invoice date",
        )
    if payload.document_id is not None:
        doc = db.execute(
            select(Document.id).where(
                Document.id == payload.document_id,
                Document.business_id == ctx.business.id,
                Document.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found in this business",
            )

    ack = DebtAcknowledgement(
        business_id=ctx.business.id,
        invoice_id=inv.id,
        acknowledged_on=payload.acknowledged_on,
        kind=payload.kind,
        document_id=payload.document_id,
        note=payload.note,
        recorded_by=ctx.user.id,
    )
    db.add(ack)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="acknowledgement.created",
        entity_type="debt_acknowledgement",
        entity_id=ack.id,
        payload={
            "invoice_id": str(inv.id),
            "kind": ack.kind,
            "acknowledged_on": ack.acknowledged_on.isoformat(),
        },
    )
    db.commit()
    db.refresh(ack)
    return AcknowledgementResponse.model_validate(ack)


@router.get(
    "/acknowledgements",
    response_model=list[AcknowledgementResponse],
)
def list_acknowledgements(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant", "staff")),
    db: Session = Depends(get_db),
) -> list[AcknowledgementResponse]:
    inv = db.execute(
        select(Invoice.id).where(
            Invoice.id == invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found"
        )
    rows = (
        db.execute(
            select(DebtAcknowledgement)
            .where(
                DebtAcknowledgement.business_id == ctx.business.id,
                DebtAcknowledgement.invoice_id == invoice_id,
            )
            .order_by(
                DebtAcknowledgement.acknowledged_on.desc(),
                DebtAcknowledgement.created_at.desc(),
            )
        )
        .scalars()
        .all()
    )
    return [AcknowledgementResponse.model_validate(r) for r in rows]


@router.post(
    "/write-off",
    response_model=WriteOffResponse,
    status_code=status.HTTP_201_CREATED,
)
def write_off_invoice(
    invoice_id: uuid.UUID,
    payload: WriteOffCreate,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> WriteOffResponse:
    inv = _get_confirmed_invoice(db, ctx.business.id, invoice_id)
    existing = db.execute(
        select(InvoiceWriteOff.id).where(
            InvoiceWriteOff.business_id == ctx.business.id,
            InvoiceWriteOff.invoice_id == inv.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invoice is already written off",
        )

    written_off_on = payload.written_off_on or today_ist()
    try:
        bundle = compute_invoice_ledger_bundle(db, inv, as_of=written_off_on)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    balance_due = (
        bundle.ledger.balance_due
        if bundle.ledger is not None
        else max(
            Decimal("0.00"),
            inv.total_amount - bundle.total_paid - bundle.total_adjustments,
        )
    )
    if balance_due <= Decimal("0.00"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot write off an invoice with zero balance due",
        )

    wo = InvoiceWriteOff(
        business_id=ctx.business.id,
        invoice_id=inv.id,
        written_off_on=written_off_on,
        amount=balance_due,
        reason=payload.reason.strip(),
        recorded_by=ctx.user.id,
    )
    db.add(wo)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="invoice.written_off",
        entity_type="invoice_write_off",
        entity_id=wo.id,
        payload={
            "invoice_id": str(inv.id),
            "amount": str(wo.amount),
            "written_off_on": wo.written_off_on.isoformat(),
        },
    )
    db.commit()
    db.refresh(wo)
    return WriteOffResponse.model_validate(wo)
