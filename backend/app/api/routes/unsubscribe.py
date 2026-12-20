from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.email import verify_unsubscribe_token
from app.core.security import public_rate_limiter
from app.db.session import get_db
from app.models.business import Business
from app.models.buyer import Buyer
from app.models.reminder import Reminder

router = APIRouter(tags=["unsubscribe"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_rate_limit(request: Request) -> None:
    if not public_rate_limiter.allow(_client_ip(request)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please try again later.",
        )


def _resolve_buyer_and_business(db: Session, token: str) -> tuple[Buyer, Business]:
    buyer_id = verify_unsubscribe_token(token)
    if buyer_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid unsubscribe link",
        )
    row = db.execute(
        select(Buyer, Business)
        .join(Business, Business.id == Buyer.business_id)
        .where(Buyer.id == buyer_id)
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid unsubscribe link",
        )
    return row[0], row[1]


@router.get("/public/unsubscribe/{token}")
def get_unsubscribe_info(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    _enforce_rate_limit(request)
    buyer, business = _resolve_buyer_and_business(db, token)
    return {
        "business_name": business.name,
        "buyer_name": buyer.name,
    }


@router.post("/public/unsubscribe/{token}")
def confirm_unsubscribe(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    _enforce_rate_limit(request)
    buyer, _ = _resolve_buyer_and_business(db, token)

    now = datetime.now(timezone.utc)
    if not buyer.reminders_opted_out:
        buyer.reminders_opted_out = True
        buyer.opted_out_at = now
        buyer.updated_at = now

    db.execute(
        update(Reminder)
        .where(
            Reminder.business_id == buyer.business_id,
            Reminder.buyer_id == buyer.id,
            Reminder.status.in_(("draft", "approved")),
        )
        .values(status="cancelled", updated_at=now)
    )
    write_audit(
        db,
        business_id=buyer.business_id,
        actor_user_id=None,
        action="buyer.reminders_opted_out",
        entity_type="buyer",
        entity_id=buyer.id,
        payload={"source": "unsubscribe_link"},
    )
    db.commit()
    return {"opted_out": True}
