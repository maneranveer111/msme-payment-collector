import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models.business import Business
from app.models.membership import Membership
from app.models.buyer import Buyer
from app.models.invoice import Invoice
from app.models.payment import Payment, PaymentAllocation, PaymentEvent
from app.models.user import User


def _register_and_login(client: TestClient, full_name: str = "User") -> tuple[str, str]:
    email = f"dash-{uuid.uuid4().hex[:8]}@example.com"
    pw = "StrongPass123!"
    assert (
        client.post(
            "/auth/register",
            json={"email": email, "password": pw, "full_name": full_name},
        ).status_code
        == 201
    )
    tok = client.post("/auth/login", json={"email": email, "password": pw}).json()[
        "access_token"
    ]
    return email, tok


def _headers(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def test_dashboard_empty_business_and_tenant_isolation(
    client: TestClient, db_session: Session
) -> None:
    _, tok1 = _register_and_login(client, "Dash1")
    _, tok2 = _register_and_login(client, "Dash2")

    biz = client.post(
        "/businesses",
        headers=_headers(tok1),
        json={
            "name": "Empty Biz",
            "udyam_number": "UDYAM-MH-01-0000111",
            "udyam_date": "2024-01-01",
            "enterprise_class": "micro",
            "activity": "manufacturing",
        },
    ).json()
    biz_id = biz["id"]

    res = client.get(f"/businesses/{biz_id}/dashboard", headers=_headers(tok1))
    assert res.status_code == 200
    body = res.json()
    assert Decimal(body["totals"]["balance_due"]) == Decimal("0.00")
    assert body["buyers"] == []
    assert body["truncated"] is False

    # Outsider gets 404
    assert (
        client.get(f"/businesses/{biz_id}/dashboard", headers=_headers(tok2)).status_code
        == 404
    )


def test_dashboard_matches_summaries_and_query_count_under_25_for_50_invoices(
    client: TestClient, db_session: Session
) -> None:
    email, tok = _register_and_login(client, "BulkOwner")
    user = db_session.execute(
        __import__("sqlalchemy").select(User).where(User.email == email)
    ).scalar_one()
    biz = Business(
        name="Bulk Engineering",
        udyam_number="UDYAM-MH-01-0000222",
        udyam_date=date(2024, 1, 1),
        enterprise_class="micro",
        activity="manufacturing",
        created_by=user.id,
    )
    db_session.add(biz)
    db_session.flush()
    db_session.add(Membership(business_id=biz.id, user_id=user.id, role="owner"))

    buyer = Buyer(
        business_id=biz.id,
        name="Bulk Buyer Ltd",
        gstin="27AABCU9603R1ZM",
        buyer_type="company",
    )
    db_session.add(buyer)
    db_session.flush()

    inv_ids: list[uuid.UUID] = []
    for idx in range(50):
        inv = Invoice(
            business_id=biz.id,
            buyer_id=buyer.id,
            invoice_number=f"BULK-{idx:03d}",
            invoice_date=date(2026, 10, 20),
            financial_year="2026-27",
            supply_date=date(2026, 10, 20),
            delivery_date=date(2026, 10, 20),
            activity="manufacturing",
            taxable_value=Decimal("10000.00"),
            gst_amount=Decimal("0.00"),
            total_amount=Decimal("10000.00"),
            has_written_agreement=True,
            agreed_days=45,
            confirmed_at=datetime.now(timezone.utc),
            confirmed_by=user.id,
            created_by=user.id,
        )
        db_session.add(inv)
        db_session.flush()
        inv_ids.append(inv.id)

    # Add one pending cheque (not cleared) -> counted in pending_realisation, does not reduce balance_due
    chq = Payment(
        business_id=biz.id,
        buyer_id=buyer.id,
        mode="cheque",
        amount=Decimal("5000.00"),
        received_on=date(2026, 12, 10),
        cheque_number="123456",
        created_by=user.id,
    )
    db_session.add(chq)
    db_session.commit()

    sql_count = 0
    engine = db_session.get_bind()

    def _count_sql(*_args, **_kwargs) -> None:
        nonlocal sql_count
        sql_count += 1

    event.listen(engine, "before_cursor_execute", _count_sql)
    try:
        dash = client.get(
            f"/businesses/{biz.id}/dashboard?as_of=2027-02-04",
            headers=_headers(tok),
        )
    finally:
        event.remove(engine, "before_cursor_execute", _count_sql)

    assert dash.status_code == 200, dash.text
    djson = dash.json()
    assert sql_count <= 25, f"Dashboard executed {sql_count} SQL statements (limit 25)"
    assert djson["pending_realisation"]["count"] == 1
    assert Decimal(djson["pending_realisation"]["amount"]) == Decimal("5000.00")

    # Compare against summary of first invoice * 50 (all 50 are identical)
    s0 = client.get(
        f"/businesses/{biz.id}/invoices/{inv_ids[0]}/summary?as_of=2027-02-04",
        headers=_headers(tok),
    ).json()
    expected_total_bal = Decimal(s0["balance_due"]) * 50
    assert Decimal(djson["totals"]["balance_due"]) == expected_total_bal


def test_bug4_dashboard_resilient_to_impossible_invoice_ledger(
    client: TestClient, db_session: Session
) -> None:
    _, tok = _register_and_login(client, "ResilientDash")
    h = _headers(tok)
    biz_id = client.post(
        "/businesses",
        headers=h,
        json={
            "name": "Resilient Biz",
            "udyam_number": "UDYAM-MH-01-0000222",
            "udyam_date": "2024-01-01",
            "enterprise_class": "micro",
            "activity": "manufacturing",
        },
    ).json()["id"]
    buyer_id = client.post(
        f"/businesses/{biz_id}/buyers",
        headers=h,
        json={"name": "Dash Buyer"},
    ).json()["id"]

    good_inv = Invoice(
        business_id=uuid.UUID(biz_id),
        buyer_id=uuid.UUID(buyer_id),
        invoice_number="INV-GOOD",
        invoice_date=date(2026, 10, 20),
        financial_year="2026-27",
        supply_date=date(2026, 10, 20),
        delivery_date=date(2026, 10, 20),
        activity="manufacturing",
        taxable_value=Decimal("10000.00"),
        gst_amount=Decimal("0.00"),
        total_amount=Decimal("10000.00"),
        has_written_agreement=True,
        agreed_days=45,
        confirmed_at=datetime.now(timezone.utc),
    )
    bad_inv = Invoice(
        business_id=uuid.UUID(biz_id),
        buyer_id=uuid.UUID(buyer_id),
        invoice_number="INV-BAD",
        invoice_date=date(2026, 10, 20),
        financial_year="2026-27",
        supply_date=date(2026, 10, 20),
        delivery_date=date(2026, 10, 20),
        activity="manufacturing",
        taxable_value=Decimal("10000.00"),
        gst_amount=Decimal("0.00"),
        total_amount=Decimal("10000.00"),
        has_written_agreement=True,
        agreed_days=45,
        confirmed_at=datetime.now(timezone.utc),
    )
    db_session.add_all([good_inv, bad_inv])
    db_session.flush()

    pmt = Payment(
        business_id=uuid.UUID(biz_id),
        buyer_id=uuid.UUID(buyer_id),
        mode="cash",
        amount=Decimal("50000.00"),
        received_on=date(2026, 12, 10),
    )
    db_session.add(pmt)
    db_session.flush()
    db_session.add(
        PaymentAllocation(
            business_id=uuid.UUID(biz_id),
            payment_id=pmt.id,
            invoice_id=bad_inv.id,
            amount=Decimal("50000.00"),
        )
    )
    db_session.commit()

    res = client.get(f"/businesses/{biz_id}/dashboard?as_of=2026-12-26", headers=h)
    assert res.status_code == 200
    body = res.json()
    assert body["needs_review_count"] == 1
    assert len(body["needs_review"]) == 1
    assert body["needs_review"][0]["invoice_id"] == str(bad_inv.id)
    assert body["needs_review"][0]["invoice_number"] == "INV-BAD"
