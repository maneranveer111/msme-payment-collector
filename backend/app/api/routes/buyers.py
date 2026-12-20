import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, get_business_context, require_role
from app.core.audit import write_audit
from app.db.session import get_db
from app.models.buyer import Buyer
from app.schemas.buyer import (
    BuyerCreate,
    BuyerListResponse,
    BuyerOptInRequest,
    BuyerResponse,
    BuyerUpdate,
)

router = APIRouter(prefix="/businesses/{business_id}/buyers", tags=["buyers"])


@router.post(
    "",
    response_model=BuyerResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_buyer(
    payload: BuyerCreate,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> Buyer:
    if payload.gstin is not None:
        dup = db.execute(
            select(Buyer.id).where(
                Buyer.business_id == ctx.business.id,
                Buyer.gstin == payload.gstin,
                Buyer.archived_at.is_(None),
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active buyer with this GSTIN already exists in this business",
            )

    buyer = Buyer(
        business_id=ctx.business.id,
        name=payload.name,
        gstin=payload.gstin,
        ap_email=str(payload.ap_email) if payload.ap_email else None,
        ap_phone=payload.ap_phone,
        purchasing_contact_name=payload.purchasing_contact_name,
        purchasing_email=str(payload.purchasing_email) if payload.purchasing_email else None,
        purchasing_phone=payload.purchasing_phone,
        relationship_sensitive=payload.relationship_sensitive,
        buyer_type=payload.buyer_type,
        notes=payload.notes,
    )
    db.add(buyer)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="buyer.created",
        entity_type="buyer",
        entity_id=buyer.id,
        payload={"name": buyer.name, "gstin": buyer.gstin},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active buyer with this GSTIN already exists in this business",
        ) from exc
    db.refresh(buyer)
    return buyer


@router.get("", response_model=BuyerListResponse)
def list_buyers(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, max_length=100),
    include_archived: bool = Query(default=False),
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> BuyerListResponse:
    filters = [Buyer.business_id == ctx.business.id]
    if not include_archived:
        filters.append(Buyer.archived_at.is_(None))
    if search and search.strip():
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                Buyer.name.ilike(term),
                Buyer.gstin.ilike(term),
            )
        )

    total = db.execute(select(func.count(Buyer.id)).where(*filters)).scalar_one()
    items = (
        db.execute(
            select(Buyer)
            .where(*filters)
            .order_by(func.lower(Buyer.name).asc(), Buyer.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return BuyerListResponse(
        items=[BuyerResponse.model_validate(b) for b in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{buyer_id}", response_model=BuyerResponse)
def get_buyer(
    buyer_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> Buyer:
    buyer = db.execute(
        select(Buyer).where(
            Buyer.id == buyer_id,
            Buyer.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if buyer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Buyer not found",
        )
    return buyer


@router.patch("/{buyer_id}", response_model=BuyerResponse)
def update_buyer(
    buyer_id: uuid.UUID,
    payload: BuyerUpdate,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> Buyer:
    buyer = db.execute(
        select(Buyer).where(
            Buyer.id == buyer_id,
            Buyer.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if buyer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Buyer not found",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "ap_email" in updates and updates["ap_email"] is not None:
        updates["ap_email"] = str(updates["ap_email"])
    if "purchasing_email" in updates and updates["purchasing_email"] is not None:
        updates["purchasing_email"] = str(updates["purchasing_email"])

    if "gstin" in updates and updates["gstin"] is not None and buyer.archived_at is None:
        dup = db.execute(
            select(Buyer.id).where(
                Buyer.business_id == ctx.business.id,
                Buyer.gstin == updates["gstin"],
                Buyer.archived_at.is_(None),
                Buyer.id != buyer.id,
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active buyer with this GSTIN already exists in this business",
            )

    for field, value in updates.items():
        setattr(buyer, field, value)
    buyer.updated_at = datetime.now(timezone.utc)

    if updates:
        write_audit(
            db,
            business_id=ctx.business.id,
            actor_user_id=ctx.user.id,
            action="buyer.updated",
            entity_type="buyer",
            entity_id=buyer.id,
            payload={"updated_fields": sorted(updates.keys())},
        )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active buyer with this GSTIN already exists in this business",
        ) from exc
    db.refresh(buyer)
    return buyer


@router.delete("/{buyer_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_buyer(
    buyer_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> Response:
    buyer = db.execute(
        select(Buyer).where(
            Buyer.id == buyer_id,
            Buyer.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if buyer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Buyer not found",
        )

    if buyer.archived_at is None:
        now = datetime.now(timezone.utc)
        buyer.archived_at = now
        buyer.updated_at = now
        write_audit(
            db,
            business_id=ctx.business.id,
            actor_user_id=ctx.user.id,
            action="buyer.archived",
            entity_type="buyer",
            entity_id=buyer.id,
            payload={"name": buyer.name},
        )
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{buyer_id}/reminders-opt-in", response_model=BuyerResponse)
def opt_in_buyer_reminders(
    buyer_id: uuid.UUID,
    payload: BuyerOptInRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> Buyer:
    """Re-enable reminders for an opted-out buyer with an explicit note (# VERIFY)."""
    buyer = db.execute(
        select(Buyer).where(
            Buyer.id == buyer_id,
            Buyer.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if buyer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Buyer not found",
        )

    buyer.reminders_opted_out = False
    buyer.opted_out_at = None
    buyer.updated_at = datetime.now(timezone.utc)
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="buyer.reminders_opted_in",
        entity_type="buyer",
        entity_id=buyer.id,
        payload={"note": payload.note[:200]},
    )
    db.commit()
    db.refresh(buyer)
    return buyer
