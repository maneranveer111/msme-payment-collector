import re
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, get_business_context, require_role
from app.core.audit import write_audit
from app.core.email import is_console_email_blocked_in_production
from app.core.invoice_helpers import IST, open_disputed_amount_for_invoice, today_ist
from app.core.payment_helpers import compute_invoice_ledger_bundle
from app.db.session import get_db
from app.domain.reminders import Tone
from app.domain.templates import (
    TEMPLATE_REVIEW,
    Channel,
    Language,
    ReminderParams,
    _wrap_html,
    render_reminder,
)
from app.jobs.handlers import _pending_realisation_for_invoice
from app.jobs.runner import enqueue
from app.jobs.scheduler import in_process_scheduler
from app.models.buyer import Buyer
from app.models.document import Document
from app.models.invoice import Invoice
from app.models.reminder import Reminder, ReminderEvent
from app.schemas.reminder import (
    ReminderCreateManualRequest,
    ReminderEditRequest,
    ReminderEventResponse,
    ReminderListResponse,
    ReminderMarkSentRequest,
    ReminderPreviewRequest,
    ReminderPreviewResponse,
    ReminderResponse,
)

router = APIRouter(tags=["reminders"])


def _build_wa_link(phone: str | None, body_text: str) -> str | None:
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if not digits:
        return None
    # VERIFY: if phone has 10 digits, assume Indian country code 91
    if len(digits) == 10:
        digits = "91" + digits
    encoded = urllib.parse.quote(body_text, safe="")
    return f"https://wa.me/{digits}?text={encoded}"


def _to_reminder_response(
    rem: Reminder,
    events: list[ReminderEvent] | None = None,
) -> ReminderResponse:
    wa_link = (
        _build_wa_link(rem.recipient, rem.body_text)
        if rem.channel == "whatsapp"
        else None
    )
    resp = ReminderResponse.model_validate(rem)
    resp.wa_link = wa_link
    if events is not None:
        resp.events = [ReminderEventResponse.model_validate(e) for e in events]
    return resp


def _get_reminder_or_404(
    db: Session, business_id: uuid.UUID, reminder_id: uuid.UUID
) -> Reminder:
    rem = db.execute(
        select(Reminder).where(
            Reminder.id == reminder_id,
            Reminder.business_id == business_id,
        )
    ).scalar_one_or_none()
    if rem is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reminder not found",
        )
    return rem


def _compute_amount_to_chase_for_invoice(
    db: Session, inv: Invoice, as_of
) -> tuple[Decimal, Decimal, Decimal, int, object]:
    bundle = compute_invoice_ledger_bundle(db, inv, as_of=as_of)
    open_disputed = open_disputed_amount_for_invoice(db, inv.business_id, inv.id)
    undisputed = max(Decimal("0.00"), inv.total_amount - open_disputed)
    pending = _pending_realisation_for_invoice(db, inv.business_id, inv.id)

    if bundle.ledger is not None:
        balance_due = bundle.ledger.balance_due
        interest_to_date = bundle.ledger.interest_unpaid_total
    else:
        balance_due = max(
            Decimal("0.00"),
            inv.total_amount - bundle.total_paid - bundle.total_adjustments,
        )
        interest_to_date = Decimal("0.00")

    base = min(balance_due, undisputed) if open_disputed > Decimal("0.00") else balance_due
    amount_to_chase = max(Decimal("0.00"), base - pending)
    days_overdue = (
        max(0, (as_of - bundle.appointed_day).days) if bundle.appointed_day else 0
    )
    return amount_to_chase, interest_to_date, open_disputed, days_overdue, bundle


@router.get("/reminders/template-review")
def get_template_review() -> dict[str, bool]:
    return TEMPLATE_REVIEW


@router.get(
    "/businesses/{business_id}/reminders",
    response_model=ReminderListResponse,
)
def list_reminders(
    status_filter: str | None = Query(default=None, alias="status"),
    invoice_id: uuid.UUID | None = Query(default=None),
    buyer_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> ReminderListResponse:
    filters = [Reminder.business_id == ctx.business.id]
    if status_filter:
        filters.append(Reminder.status == status_filter.strip().lower())
    if invoice_id is not None:
        filters.append(Reminder.invoice_id == invoice_id)
    if buyer_id is not None:
        filters.append(Reminder.buyer_id == buyer_id)

    total = db.execute(select(func.count(Reminder.id)).where(*filters)).scalar_one()
    rows = (
        db.execute(
            select(Reminder)
            .where(*filters)
            .order_by(Reminder.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return ReminderListResponse(
        items=[_to_reminder_response(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/businesses/{business_id}/reminders/generate")
def generate_todays_reminders(
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    from app.jobs.handlers import handle_generate_reminders

    res = handle_generate_reminders(
        db, {"business_id": str(ctx.business.id), "day": today_ist().isoformat()}
    )
    db.commit()
    return {"drafts_created": int(res.get("drafts_created", 0))}


@router.get(
    "/businesses/{business_id}/reminders/{reminder_id}",
    response_model=ReminderResponse,
)
def get_reminder(
    reminder_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> ReminderResponse:
    rem = _get_reminder_or_404(db, ctx.business.id, reminder_id)
    events = list(
        db.execute(
            select(ReminderEvent)
            .where(
                ReminderEvent.business_id == ctx.business.id,
                ReminderEvent.reminder_id == rem.id,
            )
            .order_by(ReminderEvent.created_at.asc())
        )
        .scalars()
        .all()
    )
    return _to_reminder_response(rem, events=events)


@router.post(
    "/businesses/{business_id}/invoices/{invoice_id}/reminders/preview",
    response_model=ReminderPreviewResponse,
)
def preview_invoice_reminder(
    invoice_id: uuid.UUID,
    payload: ReminderPreviewRequest,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> ReminderPreviewResponse:
    inv = db.execute(
        select(Invoice).where(
            Invoice.id == invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    buyer = db.execute(
        select(Buyer).where(Buyer.id == inv.buyer_id, Buyer.business_id == ctx.business.id)
    ).scalar_one()
    as_of = today_ist()
    try:
        amount_to_chase, interest_to_date, open_disputed, days_overdue, bundle = (
            _compute_amount_to_chase_for_invoice(db, inv, as_of)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    rendered = render_reminder(
        tone=Tone(payload.tone),
        language=Language(payload.language),
        channel=Channel(payload.channel),
        params=ReminderParams(
            business_name=ctx.business.name,
            buyer_name=buyer.name,
            invoice_number=inv.invoice_number,
            invoice_date=inv.invoice_date,
            appointed_day=bundle.appointed_day,
            amount_due=amount_to_chase,
            interest_to_date=interest_to_date,
            days_overdue=days_overdue,
            disputed_amount=open_disputed if open_disputed > 0 else None,
            deadline_date=as_of + timedelta(days=7),
            buyer_type=buyer.buyer_type,
            contact_name=ctx.business.name,
            contact_phone=ctx.business.contact_phone or "",
        ),
    )
    return ReminderPreviewResponse(
        subject=rendered.subject,
        text=rendered.text,
        html=rendered.html,
    )


@router.post(
    "/businesses/{business_id}/invoices/{invoice_id}/reminders",
    response_model=ReminderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_manual_reminder(
    invoice_id: uuid.UUID,
    payload: ReminderCreateManualRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant", "staff")),
    db: Session = Depends(get_db),
) -> ReminderResponse:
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

    buyer = db.execute(
        select(Buyer).where(Buyer.id == inv.buyer_id, Buyer.business_id == ctx.business.id)
    ).scalar_one()

    as_of = today_ist()
    ist_start = datetime(as_of.year, as_of.month, as_of.day, tzinfo=IST)
    ist_end = ist_start + timedelta(days=1)
    manual_today = db.execute(
        select(func.count(Reminder.id)).where(
            Reminder.business_id == ctx.business.id,
            Reminder.invoice_id == inv.id,
            Reminder.step == "MANUAL",
            Reminder.created_at >= ist_start,
            Reminder.created_at < ist_end,
        )
    ).scalar_one()
    if int(manual_today) >= 3:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum of 3 manual reminders per invoice per day reached",
        )

    recipient = buyer.ap_email if payload.channel == "email" else buyer.ap_phone
    if not recipient:
        raise HTTPException(
            status_code=422,
            detail=f"Buyer has no contact for channel '{payload.channel}'",
        )

    try:
        amount_to_chase, interest_to_date, open_disputed, days_overdue, bundle = (
            _compute_amount_to_chase_for_invoice(db, inv, as_of)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    rendered = render_reminder(
        tone=Tone(payload.tone),
        language=Language(payload.language),
        channel=Channel(payload.channel),
        params=ReminderParams(
            business_name=ctx.business.name,
            buyer_name=buyer.name,
            invoice_number=inv.invoice_number,
            invoice_date=inv.invoice_date,
            appointed_day=bundle.appointed_day,
            amount_due=amount_to_chase,
            interest_to_date=interest_to_date,
            days_overdue=days_overdue,
            disputed_amount=open_disputed if open_disputed > 0 else None,
            deadline_date=as_of + timedelta(days=7),
            buyer_type=buyer.buyer_type,
            contact_name=ctx.business.name,
            contact_phone=ctx.business.contact_phone or "",
        ),
    )

    rem = Reminder(
        business_id=ctx.business.id,
        invoice_id=inv.id,
        buyer_id=buyer.id,
        step="MANUAL",
        tone=payload.tone,
        language=payload.language,
        channel=payload.channel,
        status="draft",
        subject=rendered.subject,
        body_text=rendered.text,
        body_html=rendered.html if payload.channel == "email" else None,
        amount_due=amount_to_chase,
        as_of=as_of,
        recipient=recipient,
        created_by=ctx.user.id,
    )
    db.add(rem)
    db.flush()
    db.add(
        ReminderEvent(
            business_id=ctx.business.id,
            reminder_id=rem.id,
            kind="generated",
            actor_user_id=ctx.user.id,
            detail={"step": "MANUAL", "tone": rem.tone},
        )
    )
    db.commit()
    db.refresh(rem)
    return _to_reminder_response(rem)


@router.patch(
    "/businesses/{business_id}/reminders/{reminder_id}",
    response_model=ReminderResponse,
)
def edit_reminder(
    reminder_id: uuid.UUID,
    payload: ReminderEditRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant", "staff")),
    db: Session = Depends(get_db),
) -> ReminderResponse:
    rem = _get_reminder_or_404(db, ctx.business.id, reminder_id)
    if rem.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only draft reminders can be edited",
        )
    if payload.subject is not None:
        rem.subject = payload.subject
    if payload.body_text is not None:
        rem.body_text = payload.body_text
    if rem.channel == "email":
        rem.body_html = _wrap_html(rem.subject, rem.body_text)
    rem.updated_at = datetime.now(timezone.utc)

    db.add(
        ReminderEvent(
            business_id=ctx.business.id,
            reminder_id=rem.id,
            kind="edited",
            actor_user_id=ctx.user.id,
            detail={"edited_fields": sorted(payload.model_dump(exclude_unset=True).keys())},
        )
    )
    db.commit()
    db.refresh(rem)
    return _to_reminder_response(rem)


@router.post(
    "/businesses/{business_id}/reminders/{reminder_id}/approve",
    response_model=ReminderResponse,
)
def approve_reminder(
    reminder_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> ReminderResponse:
    rem = _get_reminder_or_404(db, ctx.business.id, reminder_id)
    if rem.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only draft reminders can be approved",
        )
    if rem.channel == "email" and is_console_email_blocked_in_production():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email sending is not set up on this server. Use WhatsApp for this reminder or ask the administrator to configure email.",
        )

    inv = db.execute(
        select(Invoice).where(
            Invoice.id == rem.invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one()

    current_amount, _, _, _, _ = _compute_amount_to_chase_for_invoice(
        db, inv, today_ist()
    )
    if current_amount != rem.amount_due:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="balance changed since the draft, regenerate",
        )

    now = datetime.now(timezone.utc)
    rem.status = "approved"
    rem.approved_by = ctx.user.id
    rem.approved_at = now
    rem.updated_at = now

    db.add(
        ReminderEvent(
            business_id=ctx.business.id,
            reminder_id=rem.id,
            kind="approved",
            actor_user_id=ctx.user.id,
            detail={"channel": rem.channel},
        )
    )
    if rem.channel == "email":
        enqueue(
            db,
            "send_reminder_email",
            {"reminder_id": str(rem.id)},
            business_id=ctx.business.id,
            dedupe_key=f"reminder:{rem.id}",
        )

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="reminder.approved",
        entity_type="reminder",
        entity_id=rem.id,
        payload={"channel": rem.channel, "step": rem.step},
    )
    db.commit()
    db.refresh(rem)
    if rem.channel == "email":
        in_process_scheduler.notify_job_enqueued(delay_seconds=2.0)
    return _to_reminder_response(rem)


@router.post(
    "/businesses/{business_id}/reminders/{reminder_id}/regenerate",
    response_model=ReminderResponse,
)
def regenerate_reminder(
    reminder_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant", "staff")),
    db: Session = Depends(get_db),
) -> ReminderResponse:
    rem = _get_reminder_or_404(db, ctx.business.id, reminder_id)
    if rem.status not in ("draft", "approved"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only draft or approved reminders can be regenerated",
        )

    inv = db.execute(
        select(Invoice).where(
            Invoice.id == rem.invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one()
    buyer = db.execute(
        select(Buyer).where(Buyer.id == rem.buyer_id, Buyer.business_id == ctx.business.id)
    ).scalar_one()

    as_of = today_ist()
    amount_to_chase, interest_to_date, open_disputed, days_overdue, bundle = (
        _compute_amount_to_chase_for_invoice(db, inv, as_of)
    )
    rendered = render_reminder(
        tone=Tone(rem.tone),
        language=Language(rem.language),
        channel=Channel(rem.channel),
        params=ReminderParams(
            business_name=ctx.business.name,
            buyer_name=buyer.name,
            invoice_number=inv.invoice_number,
            invoice_date=inv.invoice_date,
            appointed_day=bundle.appointed_day,
            amount_due=amount_to_chase,
            interest_to_date=interest_to_date,
            days_overdue=days_overdue,
            disputed_amount=open_disputed if open_disputed > 0 else None,
            deadline_date=as_of + timedelta(days=7),
            buyer_type=buyer.buyer_type,
            contact_name=ctx.business.name,
            contact_phone=ctx.business.contact_phone or "",
        ),
    )

    rem.amount_due = amount_to_chase
    rem.as_of = as_of
    rem.subject = rendered.subject
    rem.body_text = rendered.text
    rem.body_html = rendered.html if rem.channel == "email" else None
    rem.updated_at = datetime.now(timezone.utc)

    db.add(
        ReminderEvent(
            business_id=ctx.business.id,
            reminder_id=rem.id,
            kind="regenerated",
            actor_user_id=ctx.user.id,
            detail={"amount_due": str(amount_to_chase), "as_of": str(as_of)},
        )
    )
    db.commit()
    db.refresh(rem)
    return _to_reminder_response(rem)

    
@router.post(
    "/businesses/{business_id}/reminders/{reminder_id}/cancel",
    response_model=ReminderResponse,
)
def cancel_reminder(
    reminder_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant", "staff")),
    db: Session = Depends(get_db),
) -> ReminderResponse:
    rem = _get_reminder_or_404(db, ctx.business.id, reminder_id)
    if rem.status in ("sent", "cancelled"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel reminder in status '{rem.status}'",
        )
    rem.status = "cancelled"
    rem.updated_at = datetime.now(timezone.utc)
    db.add(
        ReminderEvent(
            business_id=ctx.business.id,
            reminder_id=rem.id,
            kind="cancelled",
            actor_user_id=ctx.user.id,
            detail={},
        )
    )
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="reminder.cancelled",
        entity_type="reminder",
        entity_id=rem.id,
        payload={"step": rem.step},
    )
    db.commit()
    db.refresh(rem)
    return _to_reminder_response(rem)


@router.post(
    "/businesses/{business_id}/reminders/{reminder_id}/mark-sent",
    response_model=ReminderResponse,
)
def mark_whatsapp_reminder_sent(
    reminder_id: uuid.UUID,
    payload: ReminderMarkSentRequest | None = None,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> ReminderResponse:
    rem = _get_reminder_or_404(db, ctx.business.id, reminder_id)
    if rem.channel != "whatsapp":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="mark-sent is only supported for whatsapp reminders",
        )
    if rem.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only approved whatsapp reminders can be marked sent",
        )

    proof_id = payload.proof_document_id if payload else None
    if proof_id is not None:
        doc = db.execute(
            select(Document.id).where(
                Document.id == proof_id,
                Document.business_id == ctx.business.id,
                Document.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Proof document not found in this business",
            )

    now = datetime.now(timezone.utc)
    rem.status = "sent"
    rem.sent_at = now
    rem.owner_confirmed_sent_at = now
    rem.proof_document_id = proof_id
    rem.updated_at = now

    db.add(
        ReminderEvent(
            business_id=ctx.business.id,
            reminder_id=rem.id,
            kind="owner_confirmed_sent",
            actor_user_id=ctx.user.id,
            detail={"proof_document_id": str(proof_id) if proof_id else None},
        )
    )
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="reminder.mark_sent",
        entity_type="reminder",
        entity_id=rem.id,
        payload={"channel": "whatsapp"},
    )
    db.commit()
    db.refresh(rem)
    return _to_reminder_response(rem)
