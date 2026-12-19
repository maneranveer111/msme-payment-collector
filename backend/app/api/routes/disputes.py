import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, get_business_context, require_role
from app.core.audit import write_audit
from app.db.session import get_db
from app.models.dispute import Dispute
from app.models.invoice import Invoice
from app.schemas.dispute import (
    DisputeCreate,
    DisputeResolveRequest,
    DisputeResponse,
    DisputeUpdate,
)

router = APIRouter(
    prefix="/businesses/{business_id}/invoices/{invoice_id}/disputes",
    tags=["disputes"],
)


def _get_confirmed_invoice_or_error(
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
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found",
        )
    if inv.confirmed_at is None or inv.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Disputes require a confirmed, non-cancelled invoice",
        )
    return inv


def _sum_open_disputes(
    db: Session,
    business_id: uuid.UUID,
    invoice_id: uuid.UUID,
    exclude_dispute_id: uuid.UUID | None = None,
) -> Decimal:
    filters = [
        Dispute.business_id == business_id,
        Dispute.invoice_id == invoice_id,
        Dispute.status == "open",
    ]
    if exclude_dispute_id is not None:
        filters.append(Dispute.id != exclude_dispute_id)
    total = db.execute(
        select(func.coalesce(func.sum(Dispute.disputed_amount), 0)).where(*filters)
    ).scalar_one()
    return Decimal(str(total)).quantize(Decimal("0.01"))


@router.post(
    "",
    response_model=DisputeResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_dispute(
    invoice_id: uuid.UUID,
    payload: DisputeCreate,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> Dispute:
    inv = _get_confirmed_invoice_or_error(db, ctx.business.id, invoice_id)
    current_open = _sum_open_disputes(db, ctx.business.id, inv.id)
    if current_open + payload.disputed_amount > inv.total_amount:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Sum of open disputed amounts cannot exceed invoice total_amount",
        )

    dispute = Dispute(
        business_id=ctx.business.id,
        invoice_id=inv.id,
        opened_on=payload.opened_on,
        source="owner_entered",
        disputed_amount=payload.disputed_amount,
        reason=payload.reason,
        status="open",
        created_by=ctx.user.id,
    )
    db.add(dispute)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="dispute.created",
        entity_type="dispute",
        entity_id=dispute.id,
        payload={
            "invoice_id": str(inv.id),
            "disputed_amount": str(dispute.disputed_amount),
            "source": dispute.source,
        },
    )
    db.commit()
    db.refresh(dispute)
    return dispute


@router.get("", response_model=list[DisputeResponse])
def list_disputes(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[Dispute]:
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
    return list(
        db.execute(
            select(Dispute)
            .where(
                Dispute.business_id == ctx.business.id,
                Dispute.invoice_id == invoice_id,
            )
            .order_by(Dispute.opened_on.asc(), Dispute.created_at.asc())
        )
        .scalars()
        .all()
    )


@router.get("/{dispute_id}", response_model=DisputeResponse)
def get_dispute(
    invoice_id: uuid.UUID,
    dispute_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> Dispute:
    dispute = db.execute(
        select(Dispute).where(
            Dispute.id == dispute_id,
            Dispute.invoice_id == invoice_id,
            Dispute.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if dispute is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dispute not found",
        )
    return dispute


@router.patch("/{dispute_id}", response_model=DisputeResponse)
def update_dispute(
    invoice_id: uuid.UUID,
    dispute_id: uuid.UUID,
    payload: DisputeUpdate,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> Dispute:
    inv = _get_confirmed_invoice_or_error(db, ctx.business.id, invoice_id)
    dispute = db.execute(
        select(Dispute).where(
            Dispute.id == dispute_id,
            Dispute.invoice_id == invoice_id,
            Dispute.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if dispute is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dispute not found",
        )
    if dispute.status != "open":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only open disputes can be updated",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "disputed_amount" in updates and updates["disputed_amount"] is not None:
        other_open = _sum_open_disputes(
            db, ctx.business.id, inv.id, exclude_dispute_id=dispute.id
        )
        if other_open + updates["disputed_amount"] > inv.total_amount:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Sum of open disputed amounts cannot exceed invoice total_amount",
            )

    for field, value in updates.items():
        setattr(dispute, field, value)
    dispute.updated_at = datetime.now(timezone.utc)

    if updates:
        write_audit(
            db,
            business_id=ctx.business.id,
            actor_user_id=ctx.user.id,
            action="dispute.updated",
            entity_type="dispute",
            entity_id=dispute.id,
            payload={"updated_fields": sorted(updates.keys())},
        )
    db.commit()
    db.refresh(dispute)
    return dispute


@router.post("/{dispute_id}/resolve", response_model=DisputeResponse)
def resolve_dispute(
    invoice_id: uuid.UUID,
    dispute_id: uuid.UUID,
    payload: DisputeResolveRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> Dispute:
    _get_confirmed_invoice_or_error(db, ctx.business.id, invoice_id)
    dispute = db.execute(
        select(Dispute).where(
            Dispute.id == dispute_id,
            Dispute.invoice_id == invoice_id,
            Dispute.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if dispute is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dispute not found",
        )
    if dispute.status != "open":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dispute is already resolved",
        )

    dispute.status = "resolved"
    dispute.resolution = payload.resolution
    dispute.resolved_on = payload.resolved_on
    dispute.resolution_note = payload.note
    dispute.updated_at = datetime.now(timezone.utc)

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="dispute.resolved",
        entity_type="dispute",
        entity_id=dispute.id,
        payload={
            "resolution": dispute.resolution,
            "resolved_on": str(dispute.resolved_on),
        },
    )
    db.commit()
    db.refresh(dispute)
    return dispute
