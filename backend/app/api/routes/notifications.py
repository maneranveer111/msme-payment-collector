import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.membership import Membership
from app.models.reminder import Notification, NotificationRead
from app.models.user import User
from app.schemas.reminder import NotificationListResponse, NotificationResponse

router = APIRouter(tags=["notifications"])


def _caller_business_ids(db: Session, user_id: uuid.UUID) -> list[uuid.UUID]:
    return [
        r[0]
        for r in db.execute(
            select(Membership.business_id).where(Membership.user_id == user_id)
        ).all()
    ]


@router.get("/notifications", response_model=NotificationListResponse)
def list_notifications(
    unread: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    biz_ids = _caller_business_ids(db, current_user.id)
    if not biz_ids:
        return NotificationListResponse(items=[], total=0, limit=limit, offset=offset)

    notifs = (
        db.execute(
            select(Notification)
            .where(
                Notification.business_id.in_(biz_ids),
                or_(
                    Notification.user_id.is_(None),
                    Notification.user_id == current_user.id,
                ),
            )
            .order_by(Notification.created_at.desc())
        )
        .scalars()
        .all()
    )

    read_ids = {
        r[0]
        for r in db.execute(
            select(NotificationRead.notification_id).where(
                NotificationRead.user_id == current_user.id
            )
        ).all()
    }

    items: list[NotificationResponse] = []
    for n in notifs:
        is_read = (n.read_at is not None) or (n.id in read_ids)
        if unread is True and is_read:
            continue
        if unread is False and not is_read:
            continue
        items.append(
            NotificationResponse(
                id=n.id,
                business_id=n.business_id,
                user_id=n.user_id,
                kind=n.kind,
                title=n.title,
                body=n.body,
                link=n.link,
                created_at=n.created_at,
                is_read=is_read,
            )
        )

    total = len(items)
    return NotificationListResponse(
        items=items[offset : offset + limit],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/notifications/{notification_id}/read",
    status_code=status.HTTP_204_NO_CONTENT,
)
def mark_notification_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    biz_ids = _caller_business_ids(db, current_user.id)
    notif = db.execute(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.business_id.in_(biz_ids),
            or_(
                Notification.user_id.is_(None),
                Notification.user_id == current_user.id,
            ),
        )
    ).scalar_one_or_none()
    if notif is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )

    if notif.user_id == current_user.id:
        if notif.read_at is None:
            notif.read_at = datetime.now(timezone.utc)
    else:
        existing = db.execute(
            select(NotificationRead.id).where(
                NotificationRead.notification_id == notif.id,
                NotificationRead.user_id == current_user.id,
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                NotificationRead(
                    notification_id=notif.id,
                    user_id=current_user.id,
                )
            )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/notifications/read-all", status_code=status.HTTP_204_NO_CONTENT)
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    biz_ids = _caller_business_ids(db, current_user.id)
    if not biz_ids:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    notifs = (
        db.execute(
            select(Notification).where(
                Notification.business_id.in_(biz_ids),
                or_(
                    Notification.user_id.is_(None),
                    Notification.user_id == current_user.id,
                ),
            )
        )
        .scalars()
        .all()
    )
    read_ids = {
        r[0]
        for r in db.execute(
            select(NotificationRead.notification_id).where(
                NotificationRead.user_id == current_user.id
            )
        ).all()
    }
    now = datetime.now(timezone.utc)
    for n in notifs:
        if n.user_id == current_user.id:
            if n.read_at is None:
                n.read_at = now
        elif n.id not in read_ids:
            db.add(NotificationRead(notification_id=n.id, user_id=current_user.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
