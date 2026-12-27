from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.jobs import handlers as job_handlers
from app.jobs.handlers import _RescheduleToNextDay, handle_send_daily_digest
from app.jobs.scheduler import schedule_due_work
from app.models.business import Business
from app.models.buyer import Buyer
from app.models.invoice import Invoice
from app.models.membership import Membership
from app.models.reminder import EmailOutboxLog, Job
from app.models.user import User


def _make_user(db, email: str, *, digest_enabled: bool = True) -> User:
    u = User(
        email=email,
        password_hash=hash_password("TestPassword123"),
        full_name="Test User",
        digest_enabled=digest_enabled,
    )
    db.add(u)
    db.flush()
    return u


def _make_business(db, owner: User, name: str, *, lang: str = "en") -> Business:
    b = Business(
        name=name,
        udyam_number="UDYAM-MH-01-0000123",
        udyam_date=date(2024, 1, 1),
        enterprise_class="micro",
        activity="manufacturing",
        reminder_language=lang,
        created_by=owner.id,
    )
    db.add(b)
    db.flush()
    db.add(Membership(business_id=b.id, user_id=owner.id, role="owner"))
    db.flush()
    return b


def _add_overdue_invoice(db, biz: Business, buyer: Buyer, inv_num: str, user: User) -> Invoice:
    inv = Invoice(
        business_id=biz.id,
        buyer_id=buyer.id,
        invoice_number=inv_num,
        invoice_date=date(2026, 10, 1),
        financial_year="2026-27",
        supply_date=date(2026, 10, 1),
        delivery_date=date(2026, 10, 1),
        activity="manufacturing",
        taxable_value=Decimal("100000.00"),
        gst_amount=Decimal("0.00"),
        total_amount=Decimal("100000.00"),
        has_written_agreement=False,
        confirmed_at=datetime(2026, 10, 2, tzinfo=timezone.utc),
        confirmed_by=user.id,
        created_by=user.id,
    )
    db.add(inv)
    db.flush()
    return inv


def test_digest_schedule_once_per_day_excludes_staff_and_opt_out(db_session):
    owner = _make_user(db_session, "d_owner@example.com", digest_enabled=True)
    acct = _make_user(db_session, "d_acct@example.com", digest_enabled=True)
    staff = _make_user(db_session, "d_staff@example.com", digest_enabled=True)
    opted_out = _make_user(db_session, "d_off@example.com", digest_enabled=False)

    biz = _make_business(db_session, owner, "Digest Co")
    db_session.add(Membership(business_id=biz.id, user_id=acct.id, role="accountant"))
    db_session.add(Membership(business_id=biz.id, user_id=staff.id, role="staff"))
    db_session.add(Membership(business_id=biz.id, user_id=opted_out.id, role="owner"))
    db_session.flush()

    now = datetime(2026, 12, 20, 4, 0, tzinfo=timezone.utc)
    schedule_due_work(db_session, now=now)
    schedule_due_work(db_session, now=now)

    jobs = db_session.scalars(
        select(Job).where(
            Job.kind == "send_daily_digest",
            Job.business_id == biz.id,
        )
    ).all()
    user_ids = {j.payload["user_id"] for j in jobs}
    assert user_ids == {str(owner.id), str(acct.id)}
    assert len(jobs) == 2


def test_digest_nothing_to_report_sends_no_email(db_session):
    owner = _make_user(db_session, "empty_owner@example.com")
    biz = _make_business(db_session, owner, "Clean Co")
    fake_provider = MagicMock()
    old = job_handlers.EMAIL_PROVIDER_OVERRIDE
    job_handlers.EMAIL_PROVIDER_OVERRIDE = fake_provider
    try:
        res = handle_send_daily_digest(
            db_session,
            {"business_id": str(biz.id), "user_id": str(owner.id), "day": "2026-12-20"},
        )
        assert res["skipped"] == "nothing_to_report"
        fake_provider.send.assert_not_called()
    finally:
        job_handlers.EMAIL_PROVIDER_OVERRIDE = old


def test_digest_content_no_pii_and_idempotent(db_session):
    owner = _make_user(db_session, "pii_owner@example.com")
    biz = _make_business(db_session, owner, "Alpha Works")
    buyer = Buyer(
        business_id=biz.id,
        name="Secret Buyer Pvt Ltd",
        ap_email="secret.ap@buyer.example",
        ap_phone="+919999988888",
    )
    db_session.add(buyer)
    db_session.flush()
    _add_overdue_invoice(db_session, biz, buyer, "INV-SECRET-999", owner)

    fake_provider = MagicMock()
    fake_provider.send.return_value = MagicMock(message_id="msg-1")
    old = job_handlers.EMAIL_PROVIDER_OVERRIDE
    job_handlers.EMAIL_PROVIDER_OVERRIDE = fake_provider
    try:
        payload = {"business_id": str(biz.id), "user_id": str(owner.id), "day": "2026-12-20"}
        res1 = handle_send_daily_digest(db_session, payload)
        assert res1["sent"] is True
        res2 = handle_send_daily_digest(db_session, payload)
        assert res2["skipped"] == "already_sent"

        assert fake_provider.send.call_count == 1
        kwargs = fake_provider.send.call_args.kwargs
        assert "Alpha Works" in kwargs["subject"]
        assert "Secret Buyer" not in kwargs["text"]
        assert "INV-SECRET-999" not in kwargs["text"]
        assert "secret.ap@buyer.example" not in kwargs["text"]
        assert "+919999988888" not in kwargs["text"]
        assert "Settings > Account" in kwargs["text"]
    finally:
        job_handlers.EMAIL_PROVIDER_OVERRIDE = old


def test_digest_hi_gu_subjects_and_tenant_isolation(db_session):
    owner_a = _make_user(db_session, "ta@example.com")
    owner_b = _make_user(db_session, "tb@example.com")
    biz_a = _make_business(db_session, owner_a, "Hindi Biz", lang="hi")
    biz_b = _make_business(db_session, owner_b, "Gujarati Biz", lang="gu")

    buyer_a = Buyer(business_id=biz_a.id, name="Buyer A")
    buyer_b = Buyer(business_id=biz_b.id, name="Buyer B")
    db_session.add_all([buyer_a, buyer_b])
    db_session.flush()
    _add_overdue_invoice(db_session, biz_a, buyer_a, "INV-A-1", owner_a)
    _add_overdue_invoice(db_session, biz_b, buyer_b, "INV-B-1", owner_b)

    fake_provider = MagicMock()
    fake_provider.send.return_value = MagicMock(message_id="msg-lang")
    old = job_handlers.EMAIL_PROVIDER_OVERRIDE
    job_handlers.EMAIL_PROVIDER_OVERRIDE = fake_provider
    try:
        handle_send_daily_digest(
            db_session,
            {"business_id": str(biz_a.id), "user_id": str(owner_a.id), "day": "2026-12-20"},
        )
        subj_hi = fake_provider.send.call_args.kwargs["subject"]
        body_hi = fake_provider.send.call_args.kwargs["text"]
        assert "Hindi Biz:" in subj_hi and "ध्यान" in subj_hi
        assert "Settings > Account" not in body_hi
        assert "सेटिंग्स > खाता" in body_hi

        handle_send_daily_digest(
            db_session,
            {"business_id": str(biz_b.id), "user_id": str(owner_b.id), "day": "2026-12-20"},
        )
        subj_gu = fake_provider.send.call_args.kwargs["subject"]
        body_gu = fake_provider.send.call_args.kwargs["text"]
        assert "Gujarati Biz:" in subj_gu and "ધ્યાન" in subj_gu
        assert "Settings > Account" not in body_gu
        assert "સેટિંગ્સ > ખાતું" in body_gu

        # Cross-tenant user_id cannot receive biz_a digest
        res_cross = handle_send_daily_digest(
            db_session,
            {"business_id": str(biz_a.id), "user_id": str(owner_b.id), "day": "2026-12-20"},
        )
        assert res_cross["skipped"] == "not_owner_or_accountant"
    finally:
        job_handlers.EMAIL_PROVIDER_OVERRIDE = old


def test_digest_respects_daily_cap(db_session, monkeypatch):
    owner = _make_user(db_session, "cap_owner@example.com")
    biz = _make_business(db_session, owner, "Cap Biz")
    buyer = Buyer(business_id=biz.id, name="Cap Buyer")
    db_session.add(buyer)
    db_session.flush()
    _add_overdue_invoice(db_session, biz, buyer, "INV-CAP-1", owner)

    settings = get_settings()
    monkeypatch.setattr(settings, "EMAIL_DAILY_CAP", 1)
    db_session.add(
        EmailOutboxLog(
            business_id=biz.id,
            reminder_id=None,
            to_domain="example.com",
            status="sent",
            provider_message_id="existing",
        )
    )
    db_session.flush()

    with pytest.raises(_RescheduleToNextDay):
        handle_send_daily_digest(
            db_session,
            {"business_id": str(biz.id), "user_id": str(owner.id), "day": "2026-12-20"},
        )


def test_me_preferences_endpoint_and_opt_out(client, db_session):
    reg = client.post(
        "/auth/register",
        json={
            "email": "pref_user@example.com",
            "password": "StrongPassword123",
            "full_name": "Pref User",
        },
    )
    assert reg.status_code == 201
    tok = client.post(
        "/auth/login",
        json={"email": "pref_user@example.com", "password": "StrongPassword123"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    me_res = client.get("/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["digest_enabled"] is True

    patch_res = client.patch(
        "/me/preferences",
        headers=headers,
        json={"digest_enabled": False},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["digest_enabled"] is False


def test_digest_marathi_localized_footer_and_business_setting(client) -> None:
    from app.domain.digest import render_digest_email

    subj, body = render_digest_email(
        business_name="Marathi Works",
        language="mr",
        attention_count=2,
        reminder_drafts=1,
        overdue_count=1,
        overdue_amount=Decimal("10000.00"),
        missed_promises=0,
        promises_due_7=0,
        limitation_warn_count=0,
        pending_cheques_gt_7d=0,
        dashboard_url="https://app.example.com/dashboard",
    )
    assert "Marathi Works" in subj
    assert "Settings > Account" not in body
    assert "सेटिंग्ज > खाते" in body

    reg = client.post(
        "/auth/register",
        json={
            "email": "mr_biz@example.com",
            "password": "StrongPassword123",
            "full_name": "MR Owner",
        },
    )
    assert reg.status_code == 201
    tok = client.post(
        "/auth/login",
        json={"email": "mr_biz@example.com", "password": "StrongPassword123"},
    ).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    biz = client.post(
        "/businesses",
        headers=h,
        json={
            "name": "MR Co",
            "udyam_number": "",
            "udyam_date": "2024-01-01",
            "enterprise_class": "small",
            "activity": "manufacturing",
        },
    ).json()
    up = client.patch(
        f"/businesses/{biz['id']}",
        headers=h,
        json={"reminder_language": "mr"},
    )
    assert up.status_code == 200
    assert up.json()["reminder_language"] == "mr"
