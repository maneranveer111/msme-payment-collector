import secrets
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, get_business_context, require_role
from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.invoice_helpers import today_ist
from app.core.security import hash_refresh_token, public_rate_limiter
from app.db.session import get_db
from app.models.acceptance import AcceptanceEvent, AcceptanceToken
from app.models.business import Business
from app.models.buyer import Buyer
from app.models.dispute import Dispute
from app.models.invoice import Invoice
from app.models.reminder import Notification
from app.schemas.acceptance import (
    AcceptanceEventCreate,
    AcceptanceEventResponse,
    AcceptanceLinkResponse,
    PublicAcceptanceView,
    PublicConfirmRequest,
    PublicObjectRequest,
)

router = APIRouter(tags=["acceptance"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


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
            detail="Invoice must be confirmed and not cancelled for acceptance actions",
        )
    return inv


def _resolve_active_token(db: Session, raw_token: str) -> AcceptanceToken:
    token_hash = hash_refresh_token(raw_token)
    now = datetime.now(timezone.utc)
    tok = db.execute(
        select(AcceptanceToken).where(
            AcceptanceToken.token_hash == token_hash,
            AcceptanceToken.revoked_at.is_(None),
            AcceptanceToken.expires_at > now,
        )
    ).scalar_one_or_none()
    if tok is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Acceptance link not found",
        )
    return tok


def _enforce_public_rate_limit(request: Request) -> str:
    ip = _client_ip(request)
    if not public_rate_limiter.allow(ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please try again later.",
        )
    return ip


def _handle_objection_dispute_automation(
    db: Session,
    inv: Invoice,
    event: AcceptanceEvent,
    actor_user_id: uuid.UUID | None,
) -> None:
    """Auto-open a dispute on objection_raised and withdraw it on objection_removed.

    # VERIFY: On objection_raised, opens a buyer_objection dispute for the remaining
    undisputed invoice total_amount (up to total_amount). On objection_removed, resolves
    open buyer_objection disputes on the invoice as 'withdrawn'.
    """
    if event.kind == "objection_raised":
        open_sum = db.execute(
            select(func.coalesce(func.sum(Dispute.disputed_amount), 0)).where(
                Dispute.business_id == inv.business_id,
                Dispute.invoice_id == inv.id,
                Dispute.status == "open",
            )
        ).scalar_one()
        remaining = inv.total_amount - Decimal(str(open_sum)).quantize(Decimal("0.01"))
        if remaining > Decimal("0.00"):
            dispute = Dispute(
                business_id=inv.business_id,
                invoice_id=inv.id,
                opened_on=event.occurred_on,
                source="buyer_objection",
                disputed_amount=remaining,
                reason=event.note or "Buyer objection raised",
                status="open",
                acceptance_event_id=event.id,
                created_by=actor_user_id,
            )
            db.add(dispute)
            db.flush()
            write_audit(
                db,
                business_id=inv.business_id,
                actor_user_id=actor_user_id,
                action="dispute.created",
                entity_type="dispute",
                entity_id=dispute.id,
                payload={
                    "invoice_id": str(inv.id),
                    "source": "buyer_objection",
                    "disputed_amount": str(remaining),
                },
            )
    elif event.kind == "objection_removed":
        open_disputes = (
            db.execute(
                select(Dispute).where(
                    Dispute.business_id == inv.business_id,
                    Dispute.invoice_id == inv.id,
                    Dispute.status == "open",
                    Dispute.source == "buyer_objection",
                )
            )
            .scalars()
            .all()
        )
        now = datetime.now(timezone.utc)
        for dispute in open_disputes:
            dispute.status = "resolved"
            dispute.resolution = "withdrawn"
            dispute.resolved_on = event.occurred_on
            dispute.resolution_note = event.note
            dispute.updated_at = now
            write_audit(
                db,
                business_id=inv.business_id,
                actor_user_id=actor_user_id,
                action="dispute.resolved",
                entity_type="dispute",
                entity_id=dispute.id,
                payload={
                    "resolution": "withdrawn",
                    "resolved_on": str(event.occurred_on),
                },
            )


@router.post(
    "/businesses/{business_id}/invoices/{invoice_id}/acceptance-events",
    response_model=AcceptanceEventResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_acceptance_event(
    invoice_id: uuid.UUID,
    payload: AcceptanceEventCreate,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> AcceptanceEvent:
    inv = _get_confirmed_invoice_or_error(db, ctx.business.id, invoice_id)

    event = AcceptanceEvent(
        business_id=ctx.business.id,
        invoice_id=inv.id,
        kind=payload.kind,
        occurred_on=payload.occurred_on,
        source="owner",
        actor_user_id=ctx.user.id,
        buyer_name=payload.buyer_name,
        note=payload.note,
    )
    db.add(event)
    db.flush()

    _handle_objection_dispute_automation(db, inv, event, ctx.user.id)

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="acceptance_event.created",
        entity_type="acceptance_event",
        entity_id=event.id,
        payload={
            "invoice_id": str(inv.id),
            "kind": event.kind,
            "occurred_on": str(event.occurred_on),
        },
    )
    db.commit()
    db.refresh(event)
    return event


@router.get(
    "/businesses/{business_id}/invoices/{invoice_id}/acceptance-events",
    response_model=list[AcceptanceEventResponse],
)
def list_acceptance_events(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[AcceptanceEvent]:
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
    return list(
        db.execute(
            select(AcceptanceEvent)
            .where(
                AcceptanceEvent.business_id == ctx.business.id,
                AcceptanceEvent.invoice_id == inv.id,
            )
            .order_by(AcceptanceEvent.occurred_on.asc(), AcceptanceEvent.created_at.asc())
        )
        .scalars()
        .all()
    )


@router.post(
    "/businesses/{business_id}/invoices/{invoice_id}/acceptance-link",
    response_model=AcceptanceLinkResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_acceptance_link(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> AcceptanceLinkResponse:
    inv = _get_confirmed_invoice_or_error(db, ctx.business.id, invoice_id)
    settings = get_settings()

    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(
        days=settings.ACCEPTANCE_LINK_DAYS
    )
    tok = AcceptanceToken(
        business_id=ctx.business.id,
        invoice_id=inv.id,
        token_hash=hash_refresh_token(raw_token),
        expires_at=expires_at,
        created_by=ctx.user.id,
    )
    db.add(tok)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="acceptance_link.created",
        entity_type="acceptance_token",
        entity_id=tok.id,
        payload={"invoice_id": str(inv.id), "expires_at": expires_at.isoformat()},
    )
    db.commit()
    return AcceptanceLinkResponse(path=f"/accept/{raw_token}", expires_at=expires_at)


@router.delete(
    "/businesses/{business_id}/invoices/{invoice_id}/acceptance-link",
    status_code=status.HTTP_204_NO_CONTENT,
)
def revoke_acceptance_links(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> Response:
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

    now = datetime.now(timezone.utc)
    db.execute(
        update(AcceptanceToken)
        .where(
            AcceptanceToken.business_id == ctx.business.id,
            AcceptanceToken.invoice_id == inv.id,
            AcceptanceToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="acceptance_link.revoked",
        entity_type="invoice",
        entity_id=inv.id,
        payload={"invoice_id": str(inv.id)},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/public/acceptance/{token}", response_model=PublicAcceptanceView)
def get_public_acceptance(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
) -> PublicAcceptanceView:
    _enforce_public_rate_limit(request)
    tok = _resolve_active_token(db, token)
    row = db.execute(
        select(Business.name, Invoice.invoice_number, Invoice.invoice_date, Invoice.total_amount, Buyer.name)
        .join(Invoice, Invoice.business_id == Business.id)
        .join(Buyer, Buyer.id == Invoice.buyer_id)
        .where(
            Invoice.id == tok.invoice_id,
            Invoice.business_id == tok.business_id,
            Invoice.cancelled_at.is_(None),
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Acceptance link not found",
        )
    business_name, inv_number, inv_date, total_amount, buyer_name = row
    return PublicAcceptanceView(
        business_name=business_name,
        invoice_number=inv_number,
        invoice_date=inv_date,
        total_amount=total_amount,
        buyer_name=buyer_name,
    )


@router.post(
    "/public/acceptance/{token}/confirm",
    response_model=AcceptanceEventResponse,
)
def public_confirm_acceptance(
    token: str,
    payload: PublicConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AcceptanceEvent:
    ip = _enforce_public_rate_limit(request)
    tok = _resolve_active_token(db, token)

    existing_confirm = db.execute(
        select(AcceptanceEvent)
        .where(
            AcceptanceEvent.business_id == tok.business_id,
            AcceptanceEvent.invoice_id == tok.invoice_id,
            AcceptanceEvent.kind == "buyer_confirmed",
        )
        .order_by(AcceptanceEvent.created_at.desc())
    ).scalar_one_or_none()
    if existing_confirm is not None:
        return existing_confirm

    ua = (request.headers.get("user-agent") or "")[:300] or None
    event = AcceptanceEvent(
        business_id=tok.business_id,
        invoice_id=tok.invoice_id,
        kind="buyer_confirmed",
        occurred_on=today_ist(),
        source="buyer_link",
        actor_user_id=None,
        buyer_name=payload.buyer_name,
        note=payload.note,
        client_ip=ip,
        user_agent=ua,
    )
    db.add(event)
    db.flush()

    db.add(
        Notification(
            business_id=tok.business_id,
            user_id=None,
            kind="acceptance_confirmed",
            title="Buyer confirmed acceptance",
            body=f"{payload.buyer_name} confirmed invoice acceptance via link.",
            link=f"/invoices/{tok.invoice_id}",
        )
    )

    write_audit(
        db,
        business_id=tok.business_id,
        actor_user_id=None,
        action="acceptance_event.buyer_confirmed",
        entity_type="acceptance_event",
        entity_id=event.id,
        payload={
            "invoice_id": str(tok.invoice_id),
            "occurred_on": str(event.occurred_on),
        },
    )
    db.commit()
    db.refresh(event)
    return event


@router.post(
    "/public/acceptance/{token}/object",
    response_model=AcceptanceEventResponse,
)
def public_object_acceptance(
    token: str,
    payload: PublicObjectRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AcceptanceEvent:
    ip = _enforce_public_rate_limit(request)
    tok = _resolve_active_token(db, token)
    ua = (request.headers.get("user-agent") or "")[:300] or None

    event = AcceptanceEvent(
        business_id=tok.business_id,
        invoice_id=tok.invoice_id,
        kind="objection_raised",
        occurred_on=today_ist(),
        source="buyer_link",
        actor_user_id=None,
        buyer_name=payload.buyer_name,
        note=payload.reason,
        client_ip=ip,
        user_agent=ua,
    )
    db.add(event)
    db.flush()

    inv = db.execute(
        select(Invoice).where(
            Invoice.id == tok.invoice_id,
            Invoice.business_id == tok.business_id,
        )
    ).scalar_one()
    _handle_objection_dispute_automation(db, inv, event, None)

    db.add(
        Notification(
            business_id=tok.business_id,
            user_id=None,
            kind="objection_raised",
            title="Buyer raised an objection",
            body=f"{payload.buyer_name} raised an objection via acceptance link.",
            link=f"/invoices/{tok.invoice_id}",
        )
    )

    write_audit(
        db,
        business_id=tok.business_id,
        actor_user_id=None,
        action="acceptance_event.objection_raised",
        entity_type="acceptance_event",
        entity_id=event.id,
        payload={
            "invoice_id": str(tok.invoice_id),
            "occurred_on": str(event.occurred_on),
        },
    )
    db.commit()
    db.refresh(event)
    return event
