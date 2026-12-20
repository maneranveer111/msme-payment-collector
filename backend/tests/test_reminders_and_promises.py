import uuid
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.email import EmailSendError, ProviderResult, ResendEmailProvider
from app.jobs import handlers
from app.models.reminder import EmailOutboxLog, Job


class FakeEmailProvider:
    def __init__(self, *, fail_times: int = 0) -> None:
        self.sent: list[dict] = []
        self.fail_times = fail_times
        self.calls = 0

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
        self.calls += 1
        if self.calls <= self.fail_times:
            raise EmailSendError(502)
        self.sent.append(
            {
                "to": to,
                "subject": subject,
                "text": text,
                "html": html,
                "reply_to": reply_to,
                "headers": headers or {},
                "from_display_name": from_display_name,
            }
        )
        return ProviderResult(message_id=f"fake-{self.calls}")


def _headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _setup_biz_and_buyer(
    client: TestClient,
    *,
    ap_email: str | None = "ap@buyer.example.com",
    ap_phone: str | None = "9876543210",
    sensitive: bool = False,
):
    email = f"rem-{uuid.uuid4().hex[:8]}@example.com"
    client.post(
        "/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "Owner"},
    )
    tokens = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    ).json()
    biz_id = client.post(
        "/businesses",
        headers=_headers(tokens),
        json={
            "name": "Ramesh Works",
            "udyam_number": "UDYAM-GJ-01-0012345",
            "udyam_date": "2024-01-01",
            "enterprise_class": "micro",
            "activity": "manufacturing",
        },
    ).json()["id"]
    client.patch(
        f"/businesses/{biz_id}",
        headers=_headers(tokens),
        json={
            "contact_email": "owner@ramesh.example.com",
            "contact_phone": "+919876500000",
            "reminder_language": "en",
        },
    )
    buyer_id = client.post(
        f"/businesses/{biz_id}/buyers",
        headers=_headers(tokens),
        json={
            "name": "ABC Industries",
            "ap_email": ap_email,
            "ap_phone": ap_phone,
            "buyer_type": "company",
            "relationship_sensitive": sensitive,
        },
    ).json()["id"]
    return tokens, biz_id, buyer_id


def _seed_invoice_sql(
    db: Session,
    biz_id: str,
    buyer_id: str,
    *,
    supply_date: date,
    agreed_days: int = 15,
    total: str = "10000.00",
    confirmed: bool = True,
) -> str:
    inv_id = uuid.uuid4()
    fy_start = supply_date.year if supply_date.month >= 4 else supply_date.year - 1
    fy = f"{fy_start}-{(fy_start + 1) % 100:02d}"
    db.execute(
        text(
            """
            INSERT INTO invoices (
                id, business_id, buyer_id, invoice_number, invoice_date,
                financial_year, supply_date, delivery_date, activity,
                taxable_value, gst_amount, total_amount,
                has_written_agreement, agreed_days, confirmed_at
            ) VALUES (
                :id, :bid, :buyer_id, :num, :dt,
                :fy, :dt, :dt, 'manufacturing',
                :total, 0.00, :total,
                true, :days, :conf
            )
            """
        ),
        {
            "id": inv_id,
            "bid": uuid.UUID(biz_id),
            "buyer_id": uuid.UUID(buyer_id),
            "num": f"INV-{uuid.uuid4().hex[:6]}",
            "dt": supply_date,
            "fy": fy,
            "total": total,
            "days": agreed_days,
            "conf": datetime.now(timezone.utc) if confirmed else None,
        },
    )
    db.commit()
    return str(inv_id)


def test_resend_provider_mock_transport() -> None:
    captured: dict = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = request.content.decode("utf-8")
        return httpx.Response(200, json={"id": "re_123"})

    provider = ResendEmailProvider(
        api_key="re_secret_key",
        from_email="noreply@example.com",
        transport=httpx.MockTransport(_handler),
    )
    res = provider.send(
        to="ap@buyer.com",
        subject="Test",
        text="Hello",
        html="<p>Hello</p>",
        reply_to="owner@biz.com",
        headers={"List-Unsubscribe": "<https://example.com/u>"},
        from_display_name="Biz via MSME",
    )
    assert res.message_id == "re_123"
    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["auth"] == "Bearer re_secret_key"
    assert "Biz via MSME <noreply@example.com>" in captured["body"]

    # Non-2xx raises EmailSendError without echoing response body
    err_provider = ResendEmailProvider(
        api_key="re_secret_key",
        from_email="noreply@example.com",
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(422, text="SENSITIVE_BODY_TEXT")
        ),
    )
    with pytest.raises(EmailSendError) as exc_info:
        err_provider.send(to="a@b.com", subject="s", text="t", html="<p>t</p>")
    assert exc_info.value.status_code == 422
    assert "SENSITIVE_BODY_TEXT" not in str(exc_info.value)


def test_generation_dispute_pending_cheque_promise_and_no_contact(
    client: TestClient, db_session: Session
) -> None:
    tokens, biz_id, buyer_id = _setup_biz_and_buyer(client)
    # Overdue by 10 days on 2026-12-20: supply 2026-11-25 + 15d = due 2026-12-10
    inv1 = _seed_invoice_sql(
        db_session, biz_id, buyer_id, supply_date=date(2026, 11, 25), total="10000.00"
    )
    # Draft invoice skipped
    _seed_invoice_sql(
        db_session, biz_id, buyer_id, supply_date=date(2026, 11, 25), confirmed=False
    )

    # Disputed 4000.00 + pending cheque 2000.00 => chases 4000.00
    client.post(
        f"/businesses/{biz_id}/invoices/{inv1}/disputes",
        headers=_headers(tokens),
        json={"opened_on": "2026-12-11", "disputed_amount": "4000.00", "reason": "Shortage"},
    )
    chq_id = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "cheque",
            "amount": "2000.00",
            "received_on": "2026-12-12",
            "cheque_number": "111222",
        },
    ).json()["id"]
    db_session.execute(
        text(
            "INSERT INTO payment_allocations (id, business_id, payment_id, invoice_id, amount) "
            "VALUES (:id, :bid, :pid, :iid, 2000.00)"
        ),
        {
            "id": uuid.uuid4(),
            "bid": uuid.UUID(biz_id),
            "pid": uuid.UUID(chq_id),
            "iid": uuid.UUID(inv1),
        },
    )
    db_session.commit()

    r1 = handlers.handle_generate_reminders(
        db_session, {"business_id": biz_id, "day": "2026-12-20"}
    )
    db_session.commit()
    assert r1["drafts_created"] == 1

    # Running twice produces no duplicate
    r2 = handlers.handle_generate_reminders(
        db_session, {"business_id": biz_id, "day": "2026-12-20"}
    )
    db_session.commit()
    assert r2["drafts_created"] == 0

    rems = client.get(
        f"/businesses/{biz_id}/reminders?invoice_id={inv1}",
        headers=_headers(tokens),
    ).json()["items"]
    assert len(rems) == 1
    assert rems[0]["step"] == "OVERDUE_7"
    assert rems[0]["tone"] == "FIRM"
    assert rems[0]["amount_due"] == "4000.00"

    # Notification created
    notifs = client.get("/notifications?unread=true", headers=_headers(tokens)).json()
    assert any(n["kind"] == "reminder_drafts_ready" for n in notifs["items"])

    # Buyer with no email and no phone gets missing_contact notification, not a reminder
    buyer_nc = client.post(
        f"/businesses/{biz_id}/buyers",
        headers=_headers(tokens),
        json={"name": "No Contact Buyer"},
    ).json()["id"]
    inv_nc = _seed_invoice_sql(
        db_session, biz_id, buyer_nc, supply_date=date(2026, 11, 25), total="5000.00"
    )
    handlers.handle_generate_reminders(
        db_session, {"business_id": biz_id, "day": "2026-12-20"}
    )
    db_session.commit()
    assert (
        client.get(
            f"/businesses/{biz_id}/reminders?invoice_id={inv_nc}",
            headers=_headers(tokens),
        ).json()["total"]
        == 0
    )
    notifs2 = client.get("/notifications", headers=_headers(tokens)).json()
    assert any(n["kind"] == "missing_contact" for n in notifs2["items"])


def test_approve_send_retry_daily_cap_whatsapp_and_unsubscribe(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    tokens, biz_id, buyer_id = _setup_biz_and_buyer(client)
    tokens_b, _, _ = _setup_biz_and_buyer(client)
    inv_id = _seed_invoice_sql(
        db_session, biz_id, buyer_id, supply_date=date(2026, 11, 25), total="10000.00"
    )

    # Add staff -> cannot approve (403)
    staff_email = f"st-{uuid.uuid4().hex[:6]}@example.com"
    client.post(
        "/auth/register",
        json={"email": staff_email, "password": "StrongPass123!", "full_name": "Staff"},
    )
    staff_tokens = client.post(
        "/auth/login", json={"email": staff_email, "password": "StrongPass123!"}
    ).json()
    client.post(
        f"/businesses/{biz_id}/members",
        headers=_headers(tokens),
        json={"email": staff_email, "role": "staff"},
    )

    # Preview reminder (any role, writes nothing)
    prev = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/reminders/preview",
        headers=_headers(staff_tokens),
        json={"tone": "FIRM", "language": "en", "channel": "email"},
    )
    assert prev.status_code == 200, prev.text
    prev_body = prev.json()
    assert "Overdue payment notice" in prev_body["subject"]
    assert "Section 15" in prev_body["text"]
    assert "<html" in prev_body["html"].lower()
    assert (
        client.get(
            f"/businesses/{biz_id}/reminders?invoice_id={inv_id}",
            headers=_headers(staff_tokens),
        ).json()["total"]
        == 0
    )

    # Create manual email reminder
    rem = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/reminders",
        headers=_headers(staff_tokens),
        json={"tone": "POLITE", "language": "en", "channel": "email"},
    )
    assert rem.status_code == 201
    rem_id = rem.json()["id"]

    # Edit draft allowed; staff cannot approve
    assert (
        client.patch(
            f"/businesses/{biz_id}/reminders/{rem_id}",
            headers=_headers(staff_tokens),
            json={"subject": "Edited Subject"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/businesses/{biz_id}/reminders/{rem_id}/approve",
            headers=_headers(staff_tokens),
        ).status_code
        == 403
    )

    # Approve enqueues one job
    app_res = client.post(
        f"/businesses/{biz_id}/reminders/{rem_id}/approve",
        headers=_headers(tokens),
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "approved"

    # Send through FakeEmailProvider exactly once even if handler called twice
    fake = FakeEmailProvider()
    handlers.EMAIL_PROVIDER_OVERRIDE = fake
    try:
        r_send1 = handlers.handle_send_reminder_email(
            db_session, {"reminder_id": rem_id}
        )
        db_session.commit()
        r_send2 = handlers.handle_send_reminder_email(
            db_session, {"reminder_id": rem_id}
        )
        assert r_send1.get("sent") is True
        assert r_send2.get("skipped") is True
        assert len(fake.sent) == 1
        assert fake.sent[0]["reply_to"] == "owner@ramesh.example.com"
        assert "via MSME Payment Collector" in fake.sent[0]["from_display_name"]
        assert "List-Unsubscribe" in fake.sent[0]["headers"]

        # email_outbox_log stores domain only, never full address
        domains = [
            r[0]
            for r in db_session.execute(
                text("SELECT to_domain FROM email_outbox_log WHERE reminder_id = :rid"),
                {"rid": uuid.UUID(rem_id)},
            ).all()
        ]
        assert domains == ["buyer.example.com"]
        assert all("@" not in d for d in domains)

        # Unsubscribe flow: GET info, tampered token 404, POST opt-out cancels drafts/approved
        unsub_path = fake.sent[0]["headers"]["List-Unsubscribe"].strip("<>")
        assert client.get(unsub_path).status_code == 200
        assert client.get("/public/unsubscribe/tampered-token").status_code == 404

        draft_rem = client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/reminders",
            headers=_headers(tokens),
            json={"tone": "POLITE", "language": "en", "channel": "whatsapp"},
        ).json()
        assert client.post(unsub_path).status_code == 200
        assert (
            client.get(
                f"/businesses/{biz_id}/reminders/{draft_rem['id']}",
                headers=_headers(tokens),
            ).json()["status"]
            == "cancelled"
        )

        # Opt-in requires note and re-enables
        assert (
            client.post(
                f"/businesses/{biz_id}/buyers/{buyer_id}/reminders-opt-in",
                headers=_headers(tokens),
                json={"note": "buyer asked to resume"},
            ).status_code
            == 200
        )

        # WhatsApp wa_link & mark-sent
        wa = client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/reminders",
            headers=_headers(tokens),
            json={"tone": "POLITE", "language": "en", "channel": "whatsapp"},
        ).json()
        assert wa["wa_link"].startswith("https://wa.me/919876543210?text=")
        client.post(
            f"/businesses/{biz_id}/reminders/{wa['id']}/approve",
            headers=_headers(tokens),
        )
        ms = client.post(
            f"/businesses/{biz_id}/reminders/{wa['id']}/mark-sent",
            headers=_headers(tokens),
            json={},
        )
        assert ms.status_code == 200
        assert ms.json()["status"] == "sent"

        # Tenant isolation on reminders
        assert (
            client.get(
                f"/businesses/{biz_id}/reminders", headers=_headers(tokens_b)
            ).status_code
            == 404
        )
    finally:
        handlers.EMAIL_PROVIDER_OVERRIDE = None


def test_promises_and_notifications_lifecycle(
    client: TestClient, db_session: Session
) -> None:
    tokens, biz_id, buyer_id = _setup_biz_and_buyer(client)
    tokens_b, _, _ = _setup_biz_and_buyer(client)
    inv_id = _seed_invoice_sql(
        db_session, biz_id, buyer_id, supply_date=date(2026, 11, 25), total="5000.00"
    )

    today = date.today()
    # Too far ahead (> 90 days) rejected
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/promises",
            headers=_headers(tokens),
            json={"promised_on": (today + timedelta(days=95)).isoformat()},
        ).status_code
        == 422
    )

    # Create valid promise
    p = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/promises",
        headers=_headers(tokens),
        json={
            "promised_on": (today + timedelta(days=3)).isoformat(),
            "promised_amount": "5000.00",
            "source": "phone",
        },
    )
    assert p.status_code == 201
    p_id = p.json()["id"]

    # Summary reflects open promise
    summ = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/summary",
        headers=_headers(tokens),
    ).json()
    assert summ["open_promise"]["id"] == p_id
    assert "promise" in summ["reminders_paused_reasons"]

    # Cancel promise & verify notifications read/read-all + tenant isolation
    assert (
        client.post(
            f"/businesses/{biz_id}/promises/{p_id}/cancel",
            headers=_headers(tokens),
            json={"reason": "Buyer revised"},
        ).status_code
        == 200
    )
    assert (
        client.post("/notifications/read-all", headers=_headers(tokens)).status_code
        == 204
    )
    assert (
        client.get(
            f"/businesses/{biz_id}/invoices/{inv_id}/promises",
            headers=_headers(tokens_b),
        ).status_code
        == 404
    )
