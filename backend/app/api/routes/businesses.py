import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import (
    BusinessContext,
    get_business_context,
    get_current_user,
    require_role,
)
from app.core.audit import write_audit
from app.db.session import get_db
from app.models.business import Business
from app.models.membership import Membership
from app.models.user import User
from app.schemas.business import (
    BusinessCreate,
    BusinessResponse,
    BusinessUpdate,
    MemberAddRequest,
    MemberResponse,
)

router = APIRouter(prefix="/businesses", tags=["businesses"])


def _to_business_response(business: Business, role: str) -> BusinessResponse:
    return BusinessResponse(
        id=business.id,
        name=business.name,
        udyam_number=business.udyam_number,
        udyam_date=business.udyam_date,
        enterprise_class=business.enterprise_class,
        activity=business.activity,
        contact_email=business.contact_email,
        contact_phone=business.contact_phone,
        reminder_language=business.reminder_language,
        created_at=business.created_at,
        role=role,
    )


@router.post(
    "",
    response_model=BusinessResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_business(
    payload: BusinessCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessResponse:
    business = Business(
        name=payload.name,
        udyam_number=payload.udyam_number,
        udyam_date=payload.udyam_date,
        enterprise_class=payload.enterprise_class,
        activity=payload.activity,
        created_by=current_user.id,
    )
    db.add(business)
    db.flush()

    membership = Membership(
        business_id=business.id,
        user_id=current_user.id,
        role="owner",
    )
    db.add(membership)
    write_audit(
        db,
        business_id=business.id,
        actor_user_id=current_user.id,
        action="business.created",
        entity_type="business",
        entity_id=business.id,
        payload={
            "name": business.name,
            "enterprise_class": business.enterprise_class,
            "activity": business.activity,
        },
    )
    db.commit()
    db.refresh(business)
    return _to_business_response(business, "owner")


@router.get("", response_model=list[BusinessResponse])
def list_businesses(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BusinessResponse]:
    rows = db.execute(
        select(Business, Membership.role)
        .join(Membership, Membership.business_id == Business.id)
        .where(Membership.user_id == current_user.id)
        .order_by(Business.created_at.asc())
    ).all()
    return [_to_business_response(b, role) for b, role in rows]


@router.get("/{business_id}", response_model=BusinessResponse)
def get_business(
    ctx: BusinessContext = Depends(get_business_context),
) -> BusinessResponse:
    return _to_business_response(ctx.business, ctx.role)


@router.patch("/{business_id}", response_model=BusinessResponse)
def update_business(
    payload: BusinessUpdate,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> BusinessResponse:
    updates = payload.model_dump(exclude_unset=True)
    if "contact_email" in updates and updates["contact_email"] is not None:
        updates["contact_email"] = str(updates["contact_email"]).strip().lower()
    business = db.execute(
        select(Business).where(Business.id == ctx.business.id)
    ).scalar_one()

    for field, value in updates.items():
        setattr(business, field, value)

    if updates:
        contact_fields = {"contact_email", "contact_phone", "reminder_language"}
        action = (
            "business.contact_updated"
            if any(k in contact_fields for k in updates)
            else "business.updated"
        )
        write_audit(
            db,
            business_id=business.id,
            actor_user_id=ctx.user.id,
            action=action,
            entity_type="business",
            entity_id=business.id,
            payload={"updated_fields": sorted(updates.keys())},
        )
    db.commit()
    db.refresh(business)
    return _to_business_response(business, ctx.role)


@router.get("/{business_id}/members", response_model=list[MemberResponse])
def list_members(
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[MemberResponse]:
    rows = db.execute(
        select(User.id, User.email, User.full_name, Membership.role, Membership.created_at)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.business_id == ctx.business.id)
        .order_by(Membership.created_at.asc())
    ).all()
    return [
        MemberResponse(
            user_id=r.id,
            email=r.email,
            full_name=r.full_name,
            role=r.role,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post(
    "/{business_id}/members",
    response_model=MemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    payload: MemberAddRequest,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> MemberResponse:
    target_user = db.execute(
        select(User).where(func.lower(User.email) == payload.email)
    ).scalar_one_or_none()
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User with this email is not registered yet",
        )

    existing = db.execute(
        select(Membership).where(
            Membership.business_id == ctx.business.id,
            Membership.user_id == target_user.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a member of this business",
        )

    membership = Membership(
        business_id=ctx.business.id,
        user_id=target_user.id,
        role=payload.role,
    )
    db.add(membership)
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="member.added",
        entity_type="membership",
        entity_id=target_user.id,
        payload={"user_id": str(target_user.id), "role": payload.role},
    )
    db.commit()
    db.refresh(membership)

    return MemberResponse(
        user_id=target_user.id,
        email=target_user.email,
        full_name=target_user.full_name,
        role=membership.role,
        created_at=membership.created_at,
    )


@router.delete(
    "/{business_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_member(
    user_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> Response:
    target_membership = db.execute(
        select(Membership).where(
            Membership.business_id == ctx.business.id,
            Membership.user_id == user_id,
        )
    ).scalar_one_or_none()
    if target_membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Member not found",
        )

    if target_membership.role == "owner":
        owner_count = db.execute(
            select(func.count(Membership.id)).where(
                Membership.business_id == ctx.business.id,
                Membership.role == "owner",
            )
        ).scalar_one()
        if owner_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove the last owner of a business",
            )

    removed_role = target_membership.role
    db.delete(target_membership)
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="member.removed",
        entity_type="membership",
        entity_id=user_id,
        payload={"user_id": str(user_id), "role": removed_role},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
