import logging
import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.email import EmailProvider, ProviderResult
from app.jobs import handlers
from app.models.audit_log import AuditLog
from app.models.reminder import Notification, Reminder


class _FakeResendProvider(EmailProvider):
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(
        self,
        *,
        to: str,
        subject: str,
        text: str,
        html: str,
        reply_to: str | None = None,
        headers: dict[str, str] | None = None,
        from_display_name: str | None = None,
    ) -> ProviderResult:
        self.sent.append({"to": to, "subject": subject})
        return ProviderResult(message_id="resend-fake-1")


def _headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _setup_overdue_invoice(
    client: TestClient,
    *,
    ap_email: str | None = "ap@buyer.example.com",
    ap_phone: str | None = "9876543210",
    days_ago_supply: int = 40,
) -> tuple[dict, str, str, str]:
    email = f"peg-{uuid.uuid4().hex[:8]}@example.com"
    client.post(
        "/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "Owner"},
    )
    tokens = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    ).json()
    h = _headers(tokens)
    biz = client.post(
        "/businesses",
        headers=h,
        json={
            "name": "Guard Co",
            "udyam_number": "",
            "udyam_date": "2024-01-01",
            "enterprise_class": "small",
            "activity": "manufacturing",
        },
    ).json()
    bid = biz["id"]

    buyer = client.post(
        f"/businesses/{bid}/buyers",
        headers=h,
        json={
            "name": "Buyer Guard",
            "ap_email": ap_email,
            "ap_phone": ap_phone,
        },
    ).json()
    supply = date.today() - timedelta(days=days_ago_supply)
    inv = client.post(
        f"/businesses/{bid}/invoices",
        headers=h,
        json={
            "buyer_id": buyer["id"],
            "invoice_number": f"INV-{uuid.uuid4().hex[:6]}",
            "invoice_date": supply.isoformat(),
            "supply_date": supply.isoformat(),
            "activity": "manufacturing",
            "taxable_value": "10000.00",
            "gst_amount": "0.00",
            "has_written_agreement": False,
        },
    ).json()
    client.post(f"/businesses/{bid}/invoices/{inv['id']}/confirm", headers=h, json={})
    return h, bid, buyer["id"], inv["id"]


def _patch_settings(monkeypatch, *, app_env: str, email_provider: str, resend_key: str = "") -> None:
    base = get_settings()
    patched = Settings(
        **{
            **base.model_dump(),
            "APP_ENV": app_env,
            "EMAIL_PROVIDER": email_provider,
            "RESEND_API_KEY": resend_key,
        }
    )
    monkeypatch.setattr("app.core.config.get_settings", lambda: patched)
    monkeypatch.setattr("app.core.email.get_settings", lambda: patched)
    monkeypatch.setattr("app.jobs.handlers.get_settings", lambda: patched)


def test_approve_email_blocked_in_production_console(
    client: TestClient, monkeypatch
) -> None:
    h, bid, _, inv_id = _setup_overdue_invoice(client)
    rem = client.post(
        f"/businesses/{bid}/invoices/{inv_id}/reminders",
        headers=h,
        json={"channel": "email", "tone": "POLITE"},
    ).json()
    assert rem["status"] == "draft"

    _patch_settings(monkeypatch, app_env="production", email_provider="console")
    r = client.post(
        f"/businesses/{bid}/reminders/{rem['id']}/approve",
        headers=h,
    )
    assert r.status_code == 409
    assert (
        r.json()["detail"]
        == "Email sending is not set up on this server. Use WhatsApp for this reminder or ask the administrator to configure email."
    )
    fetched = client.get(f"/businesses/{bid}/reminders/{rem['id']}", headers=h).json()
    assert fetched["status"] == "draft"


def test_approve_whatsapp_allowed_in_production_console(
    client: TestClient, monkeypatch
) -> None:
    h, bid, _, inv_id = _setup_overdue_invoice(client)
    rem = client.post(
        f"/businesses/{bid}/invoices/{inv_id}/reminders",
        headers=h,
        json={"channel": "whatsapp", "tone": "POLITE"},
    ).json()

    _patch_settings(monkeypatch, app_env="production", email_provider="console")
    r = client.post(
        f"/businesses/{bid}/reminders/{rem['id']}/approve",
        headers=h,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "approved"


def test_approve_email_allowed_in_development_console_and_production_resend(
    client: TestClient, monkeypatch
) -> None:
    h, bid, _, inv_id = _setup_overdue_invoice(client)
    rem1 = client.post(
        f"/businesses/{bid}/invoices/{inv_id}/reminders",
        headers=h,
        json={"channel": "email", "tone": "POLITE"},
    ).json()

    _patch_settings(monkeypatch, app_env="development", email_provider="console")
    r1 = client.post(
        f"/businesses/{bid}/reminders/{rem1['id']}/approve",
        headers=h,
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "approved"

    rem2 = client.post(
        f"/businesses/{bid}/invoices/{inv_id}/reminders",
        headers=h,
        json={"channel": "email", "tone": "FIRM"},
    ).json()
    _patch_settings(
        monkeypatch,
        app_env="production",
        email_provider="resend",
        resend_key="re_fake_key",
    )
    r2 = client.post(
        f"/businesses/{bid}/reminders/{rem2['id']}/approve",
        headers=h,
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "approved"


def test_daily_digest_skipped_in_production_console(
    client: TestClient, db_session: Session, monkeypatch, caplog
) -> None:
    h, bid, _, _ = _setup_overdue_invoice(client)
    me = client.get("/me", headers=h).json()
    user_id = me["id"]

    _patch_settings(monkeypatch, app_env="production", email_provider="console")
    fake = _FakeResendProvider()
    monkeypatch.setattr(handlers, "EMAIL_PROVIDER_OVERRIDE", fake)

    recorded_warnings: list[str] = []
    monkeypatch.setattr(handlers.logger, "warning", lambda msg, *a, **kw: recorded_warnings.append(str(msg)))

    res = handlers.handle_send_daily_digest(
        db_session,
        {
            "business_id": bid,
            "user_id": user_id,
            "day": date.today().isoformat(),
        },
    )
    assert res["skipped"] == "email_not_configured"
    assert len(fake.sent) == 0
    assert any("EMAIL_PROVIDER=console" in w for w in recorded_warnings)
    digest_audit = db_session.execute(
        select(AuditLog.id).where(
            AuditLog.business_id == uuid.UUID(bid),
            AuditLog.action == "digest.sent",
        )
    ).scalar_one_or_none()
    assert digest_audit is None


def test_generate_reminders_falls_back_to_whatsapp_then_notification_in_production_console(
    client: TestClient, db_session: Session, monkeypatch
) -> None:
    _patch_settings(monkeypatch, app_env="production", email_provider="console")

    # Case 1: buyer has email AND phone -> falls back to whatsapp draft
    _, bid1, _, inv1 = _setup_overdue_invoice(
        client, ap_email="ap1@buyer.example.com", ap_phone="9876500001"
    )
    res1 = handlers.handle_generate_reminders(
        db_session, {"business_id": bid1, "day": date.today().isoformat()}
    )
    db_session.commit()
    assert res1["drafts_created"] == 1
    rem1 = db_session.execute(
        select(Reminder).where(Reminder.invoice_id == uuid.UUID(inv1))
    ).scalar_one()
    assert rem1.channel == "whatsapp"

    # Case 2: buyer has email ONLY (no phone) -> creates notification, no reminder
    _, bid2, _, inv2 = _setup_overdue_invoice(
        client, ap_email="ap2@buyer.example.com", ap_phone=None
    )
    res2 = handlers.handle_generate_reminders(
        db_session, {"business_id": bid2, "day": date.today().isoformat()}
    )
    db_session.commit()
    assert res2["drafts_created"] == 0
    rem2 = db_session.execute(
        select(Reminder).where(Reminder.invoice_id == uuid.UUID(inv2))
    ).scalar_one_or_none()
    assert rem2 is None
    notif = db_session.execute(
        select(Notification).where(
            Notification.business_id == uuid.UUID(bid2),
            Notification.link == f"/invoices/{inv2}",
        )
    ).scalar_one()
    assert (
        "No way to send a reminder: email is not set up and the buyer has no phone"
        in notif.title
    )
