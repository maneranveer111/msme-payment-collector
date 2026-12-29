import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.claim_pack import ClaimPackError, build_claim_pack_zip
from app.core.config import get_settings
from app.core.email import (
    EmailProvider,
    EmailSendError,
    get_email_provider,
    is_console_email_blocked_in_production,
    make_unsubscribe_token,
)
from app.core.invoice_helpers import open_disputed_amount_for_invoice, today_ist
from app.core.payment_helpers import (
    DerivedPaymentState,
    compute_invoice_ledger_bundle,
    derive_payment_status,
    invoice_write_off_and_claim_flags,
)
from app.domain.digest import render_digest_email
from app.domain.lifecycle import derive_status
from app.domain.limitation import LimitationStatus, compute_limitation
from app.domain.reminders import (
    PlanDecision,
    PlannerInputs,
    PromiseStatus,
    Step,
    plan_next_reminder,
    promise_status,
)
from app.domain.templates import Channel, Language, ReminderParams, render_reminder
from app.jobs.runner import register_handler
from app.models.acceptance import AcceptanceToken
from app.models.audit_log import AuditLog
from app.models.business import Business
from app.models.buyer import Buyer
from app.models.claim import Claim, ClaimEvent, DebtAcknowledgement
from app.models.invoice import Invoice
from app.models.membership import Membership
from app.models.payment import Payment, PaymentAllocation, PaymentEvent
from app.models.refresh_token import RefreshToken
from app.models.reminder import (
    EmailOutboxLog,
    Job,
    Notification,
    Promise,
    Reminder,
    ReminderEvent,
)
from app.models.user import User
from app.core.invoice_helpers import IST

# Optional override for tests (FastAPI dependency override style)
logger = logging.getLogger(__name__)
EMAIL_PROVIDER_OVERRIDE: EmailProvider | None = None


def _get_provider() -> EmailProvider:
    if EMAIL_PROVIDER_OVERRIDE is not None:
        return EMAIL_PROVIDER_OVERRIDE
    return get_email_provider()


def _pending_realisation_for_invoice(
    db: Session, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> Decimal:
    """Sum of allocated payments on invoice whose cheque is RECEIVED or DEPOSITED."""
    alloc_rows = db.execute(
        select(
            PaymentAllocation.payment_id,
            func.sum(PaymentAllocation.amount).label("net_amt"),
        )
        .where(
            PaymentAllocation.business_id == business_id,
            PaymentAllocation.invoice_id == invoice_id,
        )
        .group_by(PaymentAllocation.payment_id)
    ).all()
    pids = [r.payment_id for r in alloc_rows if Decimal(str(r.net_amt)) > 0]
    if not pids:
        return Decimal("0.00")

    payments = {
        p.id: p
        for p in db.execute(
            select(Payment).where(Payment.business_id == business_id, Payment.id.in_(pids))
        )
        .scalars()
        .all()
    }
    pevents_by_pid: dict[uuid.UUID, list[PaymentEvent]] = {}
    for ev in (
        db.execute(
            select(PaymentEvent).where(
                PaymentEvent.business_id == business_id,
                PaymentEvent.payment_id.in_(pids),
            )
        )
        .scalars()
        .all()
    ):
        pevents_by_pid.setdefault(ev.payment_id, []).append(ev)

    pending = Decimal("0.00")
    for r in alloc_rows:
        amt = Decimal(str(r.net_amt)).quantize(Decimal("0.01"))
        if amt <= 0:
            continue
        pmt = payments.get(r.payment_id)
        if pmt is None:
            continue
        info = derive_payment_status(pmt, pevents_by_pid.get(pmt.id, []))
        if info.state in (DerivedPaymentState.RECEIVED, DerivedPaymentState.DEPOSITED):
            pending += amt
    return pending


def _paid_after_promise(
    db: Session, business_id: uuid.UUID, invoice_id: uuid.UUID, promise_created_at: datetime
) -> Decimal:
    total = db.execute(
        select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
            PaymentAllocation.business_id == business_id,
            PaymentAllocation.invoice_id == invoice_id,
            PaymentAllocation.created_at >= promise_created_at,
        )
    ).scalar_one()
    return Decimal(str(total)).quantize(Decimal("0.01"))


def handle_generate_reminders(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    business_id = uuid.UUID(payload["business_id"])
    day = date.fromisoformat(payload["day"])

    business = db.execute(
        select(Business).where(Business.id == business_id)
    ).scalar_one_or_none()
    if business is None:
        return {"drafts_created": 0}

    invoices = (
        db.execute(
            select(Invoice).where(
                Invoice.business_id == business_id,
                Invoice.confirmed_at.is_not(None),
                Invoice.cancelled_at.is_(None),
            )
        )
        .scalars()
        .all()
    )

    drafts_created = 0
    for inv in invoices:
        buyer = db.execute(
            select(Buyer).where(
                Buyer.id == inv.buyer_id,
                Buyer.business_id == business_id,
            )
        ).scalar_one()

        try:
            bundle = compute_invoice_ledger_bundle(db, inv, as_of=day)
        except ValueError as exc:
            existing_nr = db.execute(
                select(Notification.id).where(
                    Notification.business_id == business_id,
                    Notification.kind == "ledger_needs_review",
                    Notification.created_at >= datetime.combine(day, datetime.min.time(), tzinfo=IST),
                )
            ).scalar_one_or_none()
            if existing_nr is None:
                db.add(
                    Notification(
                        business_id=business_id,
                        user_id=None,
                        kind="ledger_needs_review",
                        title="Some invoices need ledger review",
                        body=f"Invoice {inv.invoice_number} could not be computed ({exc}). Review invoices marked NEEDS_REVIEW.",
                        link="/invoices?status=NEEDS_REVIEW",
                    )
                )
            continue

        open_disputed = open_disputed_amount_for_invoice(db, business_id, inv.id)
        undisputed = max(Decimal("0.00"), inv.total_amount - open_disputed)
        pending_realisation = _pending_realisation_for_invoice(db, business_id, inv.id)

        if bundle.ledger is not None:
            balance_due = bundle.ledger.balance_due
            interest_to_date = bundle.ledger.interest_unpaid_total
        else:
            balance_due = max(
                Decimal("0.00"), inv.total_amount - bundle.total_paid - bundle.total_adjustments
            )
            interest_to_date = Decimal("0.00")

        written_off, claim_filed = invoice_write_off_and_claim_flags(
            db, business_id, inv.id
        )
        status_val = derive_status(
            confirmed=True,
            cancelled=False,
            acceptance_date=bundle.acceptance_date,
            appointed_day=bundle.appointed_day,
            as_of=day,
            balance_due=balance_due,
            paid_total=bundle.total_paid,
            has_open_dispute=open_disputed > Decimal("0.00"),
            written_off=written_off,
            claim_filed=claim_filed,
        )

        # Existing non-cancelled scheduled reminders for this invoice
        existing_rems = (
            db.execute(
                select(Reminder).where(
                    Reminder.business_id == business_id,
                    Reminder.invoice_id == inv.id,
                    Reminder.status != "cancelled",
                )
            )
            .scalars()
            .all()
        )
        existing_steps: set[Step] = set()
        existing_promise_rem_ids: set[uuid.UUID] = set()
        last_gen: date | None = None
        for r in existing_rems:
            if r.step in Step.__members__:
                existing_steps.add(Step(r.step))
            if r.step == Step.PROMISE_MISSED.value and r.promise_id is not None:
                existing_promise_rem_ids.add(r.promise_id)
            if last_gen is None or r.as_of > last_gen:
                last_gen = r.as_of

        # Promises for this invoice
        open_promises = (
            db.execute(
                select(Promise).where(
                    Promise.business_id == business_id,
                    Promise.invoice_id == inv.id,
                    Promise.cancelled_at.is_(None),
                )
            )
            .scalars()
            .all()
        )
        open_promise_until: date | None = None
        missed_promise_ids: list[str] = []
        for pr in open_promises:
            paid_after = _paid_after_promise(db, business_id, inv.id, pr.created_at)
            p_stat = promise_status(
                promised_on=pr.promised_on,
                balance_at_promise=pr.balance_at_promise,
                promised_amount=pr.promised_amount,
                paid_after_promise=paid_after,
                as_of=day,
            )
            if p_stat == PromiseStatus.OPEN:
                if open_promise_until is None or pr.promised_on > open_promise_until:
                    open_promise_until = pr.promised_on
            elif p_stat == PromiseStatus.MISSED and pr.id not in existing_promise_rem_ids:
                missed_promise_ids.append(str(pr.id))

        decision = plan_next_reminder(
            PlannerInputs(
                as_of=day,
                appointed_day=bundle.appointed_day,
                status=status_val,
                balance_due=balance_due,
                undisputed_amount=undisputed,
                pending_realisation_amount=pending_realisation,
                has_open_dispute=open_disputed > Decimal("0.00"),
                buyer_opted_out=buyer.reminders_opted_out,
                relationship_sensitive=buyer.relationship_sensitive,
                existing_steps=existing_steps,
                last_generated_on=last_gen,
                open_promise_until=open_promise_until,
                missed_promise_ids_without_reminder=missed_promise_ids,
            )
        )
        if not isinstance(decision, PlanDecision):
            continue

        # Determine channel & recipient
        email_allowed = not is_console_email_blocked_in_production()
        if buyer.ap_email and email_allowed:
            channel = Channel.EMAIL
            recipient = buyer.ap_email
        elif buyer.ap_phone:
            channel = Channel.WHATSAPP
            recipient = buyer.ap_phone
        else:
            # Notify missing contact details
            existing_notif = db.execute(
                select(Notification.id).where(
                    Notification.business_id == business_id,
                    Notification.kind == "missing_contact",
                    Notification.link == f"/invoices/{inv.id}",
                )
            ).scalar_one_or_none()
            if existing_notif is None:
                if buyer.ap_email and not email_allowed:
                    msg = "No way to send a reminder: email is not set up and the buyer has no phone"
                    db.add(
                        Notification(
                            business_id=business_id,
                            user_id=None,
                            kind="missing_contact",
                            title=msg,
                            body=f"{msg} (invoice {inv.invoice_number}, buyer {buyer.name}).",
                            link=f"/invoices/{inv.id}",
                        )
                    )
                else:
                    db.add(
                        Notification(
                            business_id=business_id,
                            user_id=None,
                            kind="missing_contact",
                            title="No contact details for reminder",
                            body=f"Invoice {inv.invoice_number} is due for a reminder, but buyer {buyer.name} has no email or phone.",
                            link=f"/invoices/{inv.id}",
                        )
                    )
            continue

        lang = Language(business.reminder_language or "en")
        days_overdue = (
            max(0, (day - bundle.appointed_day).days) if bundle.appointed_day else 0
        )
        rendered = render_reminder(
            tone=decision.tone,
            language=lang,
            channel=channel,
            params=ReminderParams(
                business_name=business.name,
                buyer_name=buyer.name,
                invoice_number=inv.invoice_number,
                invoice_date=inv.invoice_date,
                appointed_day=bundle.appointed_day,
                amount_due=decision.amount_to_chase,
                interest_to_date=interest_to_date,
                days_overdue=days_overdue,
                disputed_amount=open_disputed if open_disputed > 0 else None,
                deadline_date=day + timedelta(days=7),
                buyer_type=buyer.buyer_type,
                contact_name=business.name,
                contact_phone=business.contact_phone or "",
            ),
        )

        rem = Reminder(
            business_id=business_id,
            invoice_id=inv.id,
            buyer_id=buyer.id,
            step=decision.step.value,
            tone=decision.tone.value,
            language=lang.value,
            channel=channel.value,
            status="draft",
            subject=rendered.subject,
            body_text=rendered.text,
            body_html=rendered.html if channel == Channel.EMAIL else None,
            amount_due=decision.amount_to_chase,
            as_of=day,
            promise_id=uuid.UUID(decision.promise_id) if decision.promise_id else None,
            recipient=recipient,
            created_by=None,
        )
        db.add(rem)
        db.flush()

        db.add(
            ReminderEvent(
                business_id=business_id,
                reminder_id=rem.id,
                kind="generated",
                actor_user_id=None,
                detail={"step": rem.step, "tone": rem.tone, "as_of": str(day)},
            )
        )
        drafts_created += 1

    if drafts_created > 0:
        db.add(
            Notification(
                business_id=business_id,
                user_id=None,
                kind="reminder_drafts_ready",
                title=f"{drafts_created} reminder draft(s) ready",
                body=f"{drafts_created} payment reminder draft(s) were generated for review.",
                link="/reminders",
            )
        )

    return {"drafts_created": drafts_created}


def handle_send_reminder_email(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    reminder_id = uuid.UUID(payload["reminder_id"])
    rem = db.execute(
        select(Reminder).where(Reminder.id == reminder_id).with_for_update()
    ).scalar_one_or_none()
    if rem is None or rem.status != "approved" or rem.channel != "email":
        return {"skipped": True}
    if not rem.recipient or "@" not in rem.recipient:
        rem.status = "failed"
        rem.last_error = "Missing valid recipient email"
        return {"failed": True}

    settings = get_settings()
    today_date = today_ist()
    ist_start = datetime(
        today_date.year, today_date.month, today_date.day, tzinfo=IST
    )
    ist_end = ist_start + timedelta(days=1)
    sent_today = db.execute(
        select(func.count(EmailOutboxLog.id)).where(
            EmailOutboxLog.status == "sent",
            EmailOutboxLog.created_at >= ist_start,
            EmailOutboxLog.created_at < ist_end,
        )
    ).scalar_one()

    if int(sent_today) >= settings.EMAIL_DAILY_CAP:
        next_9am = ist_end + timedelta(hours=9)
        raise _RescheduleToNextDay(next_9am)

    business = db.execute(
        select(Business).where(Business.id == rem.business_id)
    ).scalar_one()
    unsub_token = make_unsubscribe_token(rem.buyer_id)
    unsub_path = f"/public/unsubscribe/{unsub_token}"

    rem.status = "sending"
    rem.send_attempts += 1
    db.add(
        ReminderEvent(
            business_id=rem.business_id,
            reminder_id=rem.id,
            kind="send_attempt",
            actor_user_id=None,
            detail={"attempt": rem.send_attempts},
        )
    )
    db.flush()

    text_with_footer = (
        f"{rem.body_text}\n\n---\nTo opt out of automated payment reminders: {unsub_path}"
    )
    html_with_footer = (rem.body_html or "").replace(
        "</body>",
        f"<hr/><p style='font-size:12px;color:#6b7280;'>To opt out of automated payment reminders: {unsub_path}</p></body>",
    )
    domain_only = rem.recipient.split("@", 1)[1].lower()

    provider = _get_provider()
    try:
        res = provider.send(
            to=rem.recipient,
            subject=rem.subject,
            text=text_with_footer,
            html=html_with_footer,
            reply_to=business.contact_email,
            headers={"List-Unsubscribe": f"<{unsub_path}>"},
            from_display_name=f"{business.name} via MSME Payment Collector",
        )
    except (EmailSendError, Exception) as exc:
        rem.status = "approved"
        rem.last_error = str(exc)[:300]
        db.add(
            ReminderEvent(
                business_id=rem.business_id,
                reminder_id=rem.id,
                kind="failed",
                actor_user_id=None,
                detail={"error": rem.last_error},
            )
        )
        db.add(
            EmailOutboxLog(
                business_id=rem.business_id,
                reminder_id=rem.id,
                to_domain=domain_only,
                status="failed",
                error=rem.last_error,
            )
        )
        # If this was the last attempt, mark reminder failed
        job_row = db.execute(
            select(Job).where(Job.dedupe_key == f"reminder:{rem.id}")
        ).scalar_one_or_none()
        if job_row is not None and job_row.attempts >= job_row.max_attempts:
            rem.status = "failed"
        db.commit()
        raise

    now = datetime.now(timezone.utc)
    rem.status = "sent"
    rem.sent_at = now
    rem.provider_message_id = res.message_id
    rem.last_error = None
    db.add(
        ReminderEvent(
            business_id=rem.business_id,
            reminder_id=rem.id,
            kind="sent",
            actor_user_id=None,
            detail={"provider_message_id": res.message_id},
        )
    )
    db.add(
        EmailOutboxLog(
            business_id=rem.business_id,
            reminder_id=rem.id,
            to_domain=domain_only,
            status="sent",
            provider_message_id=res.message_id,
        )
    )
    return {"sent": True, "message_id": res.message_id}


class _RescheduleToNextDay(Exception):
    def __init__(self, run_after: datetime) -> None:
        self.run_after = run_after
        super().__init__("Daily email cap reached")


def handle_promise_watch(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    business_id = uuid.UUID(payload["business_id"])
    day = date.fromisoformat(payload["day"])

    open_promises = (
        db.execute(
            select(Promise).where(
                Promise.business_id == business_id,
                Promise.cancelled_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    notified = 0
    for pr in open_promises:
        paid_after = _paid_after_promise(db, business_id, pr.invoice_id, pr.created_at)
        stat = promise_status(
            promised_on=pr.promised_on,
            balance_at_promise=pr.balance_at_promise,
            promised_amount=pr.promised_amount,
            paid_after_promise=paid_after,
            as_of=day,
        )
        if stat == PromiseStatus.MISSED:
            link = f"/invoices/{pr.invoice_id}#promise-{pr.id}"
            exists = db.execute(
                select(Notification.id).where(
                    Notification.business_id == business_id,
                    Notification.kind == "promise_missed",
                    Notification.link == link,
                )
            ).scalar_one_or_none()
            if exists is None:
                db.add(
                    Notification(
                        business_id=business_id,
                        user_id=None,
                        kind="promise_missed",
                        title="Promise missed",
                        body=f"Payment promise for {pr.promised_on.isoformat()} was missed.",
                        link=link,
                    )
                )
                notified += 1
    return {"notified": notified}


def handle_limitation_watch(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    business_id = uuid.UUID(payload["business_id"])
    day = date.fromisoformat(payload["day"])
    years = get_settings().LIMITATION_YEARS

    invoices = (
        db.execute(
            select(Invoice).where(
                Invoice.business_id == business_id,
                Invoice.confirmed_at.is_not(None),
                Invoice.cancelled_at.is_(None),
            )
        )
        .scalars()
        .all()
    )

    notified = 0
    for inv in invoices:
        try:
            bundle = compute_invoice_ledger_bundle(db, inv, as_of=day)
        except ValueError as exc:
            existing_nr = db.execute(
                select(Notification.id).where(
                    Notification.business_id == business_id,
                    Notification.kind == "ledger_needs_review",
                    Notification.created_at >= datetime.combine(day, datetime.min.time(), tzinfo=IST),
                )
            ).scalar_one_or_none()
            if existing_nr is None:
                db.add(
                    Notification(
                        business_id=business_id,
                        user_id=None,
                        kind="ledger_needs_review",
                        title="Some invoices need ledger review",
                        body=f"Invoice {inv.invoice_number} could not be computed ({exc}). Review invoices marked NEEDS_REVIEW.",
                        link="/invoices?status=NEEDS_REVIEW",
                    )
                )
            continue
        if bundle.appointed_day is None:
            continue

        balance_due = (
            bundle.ledger.balance_due
            if bundle.ledger is not None
            else max(
                Decimal("0.00"),
                inv.total_amount - bundle.total_paid - bundle.total_adjustments,
            )
        )
        if balance_due <= Decimal("0.00"):
            continue

        last_ack = db.execute(
            select(func.max(DebtAcknowledgement.acknowledged_on)).where(
                DebtAcknowledgement.business_id == business_id,
                DebtAcknowledgement.invoice_id == inv.id,
            )
        ).scalar_one_or_none()

        lim = compute_limitation(
            appointed_day=bundle.appointed_day,
            last_payment_date=bundle.last_payment_date,
            last_acknowledgement_date=last_ack,
            as_of=day,
            years=years,
        )
        if lim.status not in (
            LimitationStatus.WARN_180,
            LimitationStatus.WARN_90,
            LimitationStatus.WARN_30,
            LimitationStatus.EXPIRED,
        ):
            continue

        kind = f"limitation:{inv.id}:{lim.status.value}"
        exists = db.execute(
            select(Notification.id).where(
                Notification.business_id == business_id,
                Notification.kind == kind,
            )
        ).scalar_one_or_none()
        if exists is None:
            db.add(
                Notification(
                    business_id=business_id,
                    user_id=None,
                    kind=kind,
                    title=f"Limitation {lim.status.value}: {inv.invoice_number}",
                    body=(
                        f"Invoice {inv.invoice_number} limitation expires on "
                        f"{lim.expiry_date.isoformat()} ({lim.days_left} days left)."
                    ),
                    link=f"/businesses/{business_id}/invoices/{inv.id}",
                )
            )
            notified += 1

    return {"notified": notified}


def handle_housekeeping(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    r1 = db.execute(
        delete(RefreshToken).where(RefreshToken.expires_at < now - timedelta(days=30))
    ).rowcount
    r2 = db.execute(
        delete(AcceptanceToken).where(AcceptanceToken.expires_at < now - timedelta(days=90))
    ).rowcount
    r3 = db.execute(
        delete(Job).where(
            Job.status.in_(("succeeded", "dead")),
            Job.updated_at < now - timedelta(days=30),
        )
    ).rowcount
    return {
        "refresh_tokens_deleted": r1 or 0,
        "acceptance_tokens_deleted": r2 or 0,
        "jobs_deleted": r3 or 0,
    }


def handle_build_claim_pack(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    claim_id = uuid.UUID(payload["claim_id"])
    claim = db.execute(select(Claim).where(Claim.id == claim_id)).scalar_one_or_none()
    if claim is None:
        return {"skipped": "not_found"}

    now = datetime.now(timezone.utc)
    today = today_ist()
    try:
        pack_key, pack_sha256, size_bytes, manifest_sha256 = build_claim_pack_zip(db, claim)
    except ClaimPackError as exc:
        err_msg = str(exc)[:300]
        claim.status = "failed"
        claim.generation_error = err_msg
        claim.updated_at = now
        db.add(
            ClaimEvent(
                business_id=claim.business_id,
                claim_id=claim.id,
                kind="pack_failed",
                occurred_on=today,
                detail={"error": err_msg},
                actor_user_id=None,
            )
        )
        write_audit(
            db,
            business_id=claim.business_id,
            actor_user_id=None,
            action="claim.pack_failed",
            entity_type="claim",
            entity_id=claim.id,
            payload={"error": err_msg},
        )
        return {"status": "failed", "error": err_msg}

    claim.pack_storage_key = pack_key
    claim.pack_sha256 = pack_sha256
    claim.pack_size_bytes = size_bytes
    claim.pack_generated_at = now
    claim.manifest_sha256 = manifest_sha256
    claim.generation_error = None
    claim.status = "ready"
    claim.updated_at = now
    db.add(
        ClaimEvent(
            business_id=claim.business_id,
            claim_id=claim.id,
            kind="pack_generated",
            occurred_on=today,
            detail={"pack_sha256": pack_sha256, "size_bytes": size_bytes},
            actor_user_id=None,
        )
    )
    write_audit(
        db,
        business_id=claim.business_id,
        actor_user_id=None,
        action="claim.pack_generated",
        entity_type="claim",
        entity_id=claim.id,
        payload={"pack_sha256": pack_sha256, "size_bytes": size_bytes},
    )
    return {"status": "ready", "size_bytes": size_bytes}


def handle_send_daily_digest(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    from app.api.routes.dashboard import compute_business_dashboard

    if is_console_email_blocked_in_production():
        logger.warning(
            "Skipping daily digest in production because EMAIL_PROVIDER=console"
        )
        return {"skipped": "email_not_configured"}

    business_id = uuid.UUID(payload["business_id"])
    user_id = uuid.UUID(payload["user_id"])
    day_str = payload["day"]
    day = date.fromisoformat(day_str)

    user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None or not user.digest_enabled or "@" not in user.email:
        return {"skipped": "user_disabled"}

    membership = db.execute(
        select(Membership).where(
            Membership.business_id == business_id,
            Membership.user_id == user_id,
            Membership.role.in_(("owner", "accountant")),
        )
    ).scalar_one_or_none()
    if membership is None:
        return {"skipped": "not_owner_or_accountant"}

    business = db.execute(
        select(Business).where(Business.id == business_id)
    ).scalar_one_or_none()
    if business is None:
        return {"skipped": "business_not_found"}

    already = db.execute(
        select(AuditLog.id).where(
            AuditLog.business_id == business_id,
            AuditLog.action == "digest.sent",
            AuditLog.entity_type == "user",
            AuditLog.entity_id == str(user_id),
            AuditLog.payload["day"].astext == day_str,
        )
    ).scalar_one_or_none()
    if already is not None:
        return {"skipped": "already_sent"}

    dash = compute_business_dashboard(db, business_id, as_of=day)

    reminder_drafts = int(
        db.execute(
            select(func.count(Reminder.id)).where(
                Reminder.business_id == business_id,
                Reminder.status == "draft",
            )
        ).scalar_one()
    )
    overdue_count = sum(
        b.count for b in dash.ageing_buckets if b.bucket != "NOT_DUE"
    )
    overdue_amount = dash.totals.overdue_amount
    missed_promises = dash.missed_promises
    promises_due_7 = dash.promises_due_next_7_days
    limitation_warn_count = sum(
        1
        for w in dash.limitation_warnings
        if w.status in ("WARN_90", "WARN_30", "EXPIRED")
    )

    cheque_pmts = (
        db.execute(
            select(Payment).where(
                Payment.business_id == business_id,
                Payment.mode == "cheque",
            )
        )
        .scalars()
        .all()
    )
    pending_cheques_gt_7d = 0
    if cheque_pmts:
        c_pids = [p.id for p in cheque_pmts]
        cevs: dict[uuid.UUID, list[PaymentEvent]] = {}
        for ev in (
            db.execute(
                select(PaymentEvent).where(
                    PaymentEvent.business_id == business_id,
                    PaymentEvent.payment_id.in_(c_pids),
                )
            )
            .scalars()
            .all()
        ):
            cevs.setdefault(ev.payment_id, []).append(ev)
        for pmt in cheque_pmts:
            info = derive_payment_status(pmt, cevs.get(pmt.id, []))
            if info.state in (
                DerivedPaymentState.RECEIVED,
                DerivedPaymentState.DEPOSITED,
            ):
                ref_date = (
                    pmt.deposited_on or pmt.received_on or pmt.cheque_date or day
                )
                if (day - ref_date).days > 7:
                    pending_cheques_gt_7d += 1

    attention_count = (
        reminder_drafts
        + overdue_count
        + missed_promises
        + promises_due_7
        + limitation_warn_count
        + pending_cheques_gt_7d
    )
    if attention_count == 0:
        return {"skipped": "nothing_to_report"}

    settings = get_settings()
    today_date = today_ist()
    ist_start = datetime(
        today_date.year, today_date.month, today_date.day, tzinfo=IST
    )
    ist_end = ist_start + timedelta(days=1)
    sent_today = db.execute(
        select(func.count(EmailOutboxLog.id)).where(
            EmailOutboxLog.status == "sent",
            EmailOutboxLog.created_at >= ist_start,
            EmailOutboxLog.created_at < ist_end,
        )
    ).scalar_one()
    if int(sent_today) >= settings.EMAIL_DAILY_CAP:
        next_9am = ist_end + timedelta(hours=9)
        raise _RescheduleToNextDay(next_9am)

    dashboard_url = f"{settings.APP_BASE_URL.rstrip('/')}/dashboard"
    subject, body = render_digest_email(
        business_name=business.name,
        language=business.reminder_language,
        attention_count=attention_count,
        reminder_drafts=reminder_drafts,
        overdue_count=overdue_count,
        overdue_amount=overdue_amount,
        missed_promises=missed_promises,
        promises_due_7=promises_due_7,
        limitation_warn_count=limitation_warn_count,
        pending_cheques_gt_7d=pending_cheques_gt_7d,
        dashboard_url=dashboard_url,
    )

    domain_only = user.email.split("@", 1)[1].lower()
    provider = _get_provider()
    try:
        res = provider.send(
            to=user.email,
            subject=subject,
            text=body,
            html=None,
            from_display_name=f"{business.name} via MSME Payment Collector",
        )
    except (EmailSendError, Exception) as exc:
        db.add(
            EmailOutboxLog(
                business_id=business_id,
                reminder_id=None,
                to_domain=domain_only,
                status="failed",
                error=str(exc)[:300],
            )
        )
        db.commit()
        raise

    db.add(
        EmailOutboxLog(
            business_id=business_id,
            reminder_id=None,
            to_domain=domain_only,
            status="sent",
            provider_message_id=res.message_id,
        )
    )
    write_audit(
        db,
        business_id=business_id,
        actor_user_id=None,
        action="digest.sent",
        entity_type="user",
        entity_id=user_id,
        payload={"day": day_str},
    )
    db.flush()
    return {"sent": True, "message_id": res.message_id}


def register_all_handlers() -> None:
    register_handler("generate_reminders", handle_generate_reminders)
    register_handler("send_reminder_email", handle_send_reminder_email)
    register_handler("promise_watch", handle_promise_watch)
    register_handler("limitation_watch", handle_limitation_watch)
    register_handler("housekeeping", handle_housekeeping)
    register_handler("build_claim_pack", handle_build_claim_pack)
    register_handler("send_daily_digest", handle_send_daily_digest)
