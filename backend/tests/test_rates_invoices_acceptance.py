import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.security import public_rate_limiter
from app.domain.interest import compute_interest_schedule
from app.domain.rates import RateEntry, RateTable


def _unique_email(prefix: str = "inv") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"


def _register_and_login(
    client: TestClient,
    email: str | None = None,
    password: str = "StrongPass123!",
    full_name: str = "Test User",
) -> tuple[str, dict]:
    email = email or _unique_email()
    reg = client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert reg.status_code == 201, reg.text
    login = client.post("/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    return email, login.json()


def _headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _setup_biz_and_buyer(
    client: TestClient, tokens: dict, biz_name: str = "Ramesh Works"
) -> tuple[str, str]:
    biz = client.post(
        "/businesses",
        headers=_headers(tokens),
        json={
            "name": biz_name,
            "udyam_number": "UDYAM-GJ-01-0012345",
            "udyam_date": "2024-01-01",
            "enterprise_class": "micro",
            "activity": "manufacturing",
        },
    )
    assert biz.status_code == 201, biz.text
    biz_id = biz.json()["id"]

    buyer = client.post(
        f"/businesses/{biz_id}/buyers",
        headers=_headers(tokens),
        json={"name": "ABC Industries"},
    )
    assert buyer.status_code == 201, buyer.text
    return biz_id, buyer.json()["id"]


def _create_invoice(
    client: TestClient,
    tokens: dict,
    biz_id: str,
    buyer_id: str,
    **overrides,
) -> dict:
    payload = {
        "buyer_id": buyer_id,
        "invoice_number": f"INV-{uuid.uuid4().hex[:6]}",
        "invoice_date": "2026-10-20",
        "po_number": "PO-100",
        "po_date": "2026-10-15",
        "supply_date": "2026-10-20",
        "activity": "manufacturing",
        "taxable_value": "84745.76",
        "gst_amount": "15254.24",
        "total_amount": "100000.00",
        "has_written_agreement": True,
        "agreed_days": 45,
    }
    payload.update(overrides)
    res = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json=payload,
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_get_interest_rates_requires_auth_and_returns_seeded_rows(
    client: TestClient,
) -> None:
    assert client.get("/interest-rates").status_code == 401

    _, tokens = _register_and_login(client)
    res = client.get("/interest-rates", headers=_headers(tokens))
    assert res.status_code == 200
    rows = res.json()
    assert len(rows) >= 6
    dates = {r["effective_from"] for r in rows}
    assert {"2025-04-01", "2025-12-05", "2026-12-04"}.issubset(dates)


def test_invoice_validation_rejects_bad_amounts_and_agreement(
    client: TestClient,
) -> None:
    _, tokens = _register_and_login(client)
    biz_id, buyer_id = _setup_biz_and_buyer(client, tokens)

    # Total mismatch
    mismatch = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "invoice_number": "INV-MISMATCH",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "1000.00",
            "gst_amount": "180.00",
            "total_amount": "1200.00",
        },
    )
    assert mismatch.status_code == 422

    # More than 2 decimal places
    too_many_decimals = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "invoice_number": "INV-DEC",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "1000.123",
            "gst_amount": "0.00",
        },
    )
    assert too_many_decimals.status_code == 422

    # Above 9,999,999,999.99
    too_large = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "invoice_number": "INV-BIG",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "10000000000.00",
            "gst_amount": "0.00",
        },
    )
    assert too_large.status_code == 422

    # Written agreement without agreed_days
    no_days = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "invoice_number": "INV-NODAYS",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "1000.00",
            "has_written_agreement": True,
        },
    )
    assert no_days.status_code == 422


def test_invoice_rejects_buyer_from_another_business(client: TestClient) -> None:
    _, owner_a = _register_and_login(client)
    _, owner_b = _register_and_login(client)
    biz_a, _ = _setup_biz_and_buyer(client, owner_a, "Biz A")
    _, buyer_b = _setup_biz_and_buyer(client, owner_b, "Biz B")

    res = client.post(
        f"/businesses/{biz_a}/invoices",
        headers=_headers(owner_a),
        json={
            "buyer_id": buyer_b,
            "invoice_number": "INV-CROSS",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "1000.00",
        },
    )
    assert res.status_code in (404, 422)


def test_invoice_number_uniqueness_by_business_fy_and_cancellation(
    client: TestClient,
) -> None:
    _, owner_a = _register_and_login(client)
    _, owner_b = _register_and_login(client)
    biz_a, buyer_a = _setup_biz_and_buyer(client, owner_a, "Biz A")
    biz_b, buyer_b = _setup_biz_and_buyer(client, owner_b, "Biz B")

    inv1 = _create_invoice(
        client,
        owner_a,
        biz_a,
        buyer_a,
        invoice_number="INV-001",
        invoice_date="2026-05-01",
        supply_date="2026-05-01",
    )
    assert inv1["financial_year"] == "2026-27"

    # Duplicate in same business & FY -> 409
    dup = client.post(
        f"/businesses/{biz_a}/invoices",
        headers=_headers(owner_a),
        json={
            "buyer_id": buyer_a,
            "invoice_number": "INV-001",
            "invoice_date": "2026-06-01",
            "supply_date": "2026-06-01",
            "activity": "manufacturing",
            "taxable_value": "5000.00",
        },
    )
    assert dup.status_code == 409

    # Same number in different FY -> allowed
    diff_fy = _create_invoice(
        client,
        owner_a,
        biz_a,
        buyer_a,
        invoice_number="INV-001",
        invoice_date="2027-04-01",
        supply_date="2027-04-01",
    )
    assert diff_fy["financial_year"] == "2027-28"

    # Same number in different business -> allowed
    diff_biz = _create_invoice(
        client,
        owner_b,
        biz_b,
        buyer_b,
        invoice_number="INV-001",
        invoice_date="2026-05-01",
        supply_date="2026-05-01",
    )
    assert diff_biz["invoice_number"] == "INV-001"

    # Cancel inv1 -> same number in same FY now allowed
    cancel = client.post(
        f"/businesses/{biz_a}/invoices/{inv1['id']}/cancel",
        headers=_headers(owner_a),
        json={"reason": "Entered by mistake"},
    )
    assert cancel.status_code == 200
    reused = _create_invoice(
        client,
        owner_a,
        biz_a,
        buyer_a,
        invoice_number="INV-001",
        invoice_date="2026-06-01",
        supply_date="2026-06-01",
    )
    assert reused["invoice_number"] == "INV-001"


def test_invoice_roles_confirm_cancel_and_confirmed_patch_restrictions(
    client: TestClient,
) -> None:
    _, owner = _register_and_login(client)
    staff_email, staff = _register_and_login(client)
    acct_email, acct = _register_and_login(client)
    biz_id, buyer_id = _setup_biz_and_buyer(client, owner)

    client.post(
        f"/businesses/{biz_id}/members",
        headers=_headers(owner),
        json={"email": staff_email, "role": "staff"},
    )
    client.post(
        f"/businesses/{biz_id}/members",
        headers=_headers(owner),
        json={"email": acct_email, "role": "accountant"},
    )

    # Staff can create draft, cannot confirm
    inv = _create_invoice(client, staff, biz_id, buyer_id)
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv['id']}/confirm",
            headers=_headers(staff),
        ).status_code
        == 403
    )

    # Accountant can confirm
    conf = client.post(
        f"/businesses/{biz_id}/invoices/{inv['id']}/confirm",
        headers=_headers(acct),
    )
    assert conf.status_code == 200
    assert conf.json()["confirmed_at"] is not None
    assert conf.json()["eligibility_at_confirmation"]["eligibility"] == "ELIGIBLE"

    # Confirming twice -> 409
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv['id']}/confirm",
            headers=_headers(owner),
        ).status_code
        == 409
    )

    # Confirmed invoice rejects amount edits (409), allows notes & po_number
    assert (
        client.patch(
            f"/businesses/{biz_id}/invoices/{inv['id']}",
            headers=_headers(owner),
            json={"taxable_value": "999.00"},
        ).status_code
        == 409
    )
    patched = client.patch(
        f"/businesses/{biz_id}/invoices/{inv['id']}",
        headers=_headers(staff),
        json={"notes": "Updated note", "po_number": "PO-999"},
    )
    assert patched.status_code == 200
    assert patched.json()["notes"] == "Updated note"
    assert patched.json()["po_number"] == "PO-999"

    # Only owner can cancel
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv['id']}/cancel",
            headers=_headers(staff),
            json={"reason": "No"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv['id']}/cancel",
            headers=_headers(acct),
            json={"reason": "No"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv['id']}/cancel",
            headers=_headers(owner),
            json={"reason": "Duplicate"},
        ).status_code
        == 200
    )


def test_invoice_amend_and_confirm_cancels_old_invoice(client: TestClient) -> None:
    _, owner = _register_and_login(client)
    biz_id, buyer_id = _setup_biz_and_buyer(client, owner)
    old_inv = _create_invoice(
        client, owner, biz_id, buyer_id, invoice_number="INV-AMEND-1"
    )
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{old_inv['id']}/confirm",
            headers=_headers(owner),
        ).status_code
        == 200
    )

    amend = client.post(
        f"/businesses/{biz_id}/invoices/{old_inv['id']}/amend",
        headers=_headers(owner),
    )
    assert amend.status_code == 201
    new_inv = amend.json()
    assert new_inv["supersedes_invoice_id"] == old_inv["id"]
    assert new_inv["confirmed_at"] is None

    # Update draft number so it doesn't collide, then confirm
    upd = client.patch(
        f"/businesses/{biz_id}/invoices/{new_inv['id']}",
        headers=_headers(owner),
        json={"invoice_number": "INV-AMEND-1-REV"},
    )
    assert upd.status_code == 200

    conf_new = client.post(
        f"/businesses/{biz_id}/invoices/{new_inv['id']}/confirm",
        headers=_headers(owner),
    )
    assert conf_new.status_code == 200

    old_after = client.get(
        f"/businesses/{biz_id}/invoices/{old_inv['id']}",
        headers=_headers(owner),
    ).json()
    assert old_after["cancelled_at"] is not None
    assert "superseded by INV-AMEND-1-REV" in old_after["cancelled_reason"]


def test_invoice_and_acceptance_tenant_isolation(client: TestClient) -> None:
    _, owner_a = _register_and_login(client)
    _, owner_b = _register_and_login(client)
    biz_a, buyer_a = _setup_biz_and_buyer(client, owner_a, "Biz A")
    biz_b, _ = _setup_biz_and_buyer(client, owner_b, "Biz B")

    inv_a = _create_invoice(client, owner_a, biz_a, buyer_a)
    inv_a_id = inv_a["id"]

    # Another business's user gets 404 on every endpoint for biz_a
    assert (
        client.get(f"/businesses/{biz_a}/invoices", headers=_headers(owner_b)).status_code
        == 404
    )
    assert (
        client.get(
            f"/businesses/{biz_a}/invoices/{inv_a_id}", headers=_headers(owner_b)
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/businesses/{biz_a}/invoices/{inv_a_id}/summary",
            headers=_headers(owner_b),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/businesses/{biz_a}/invoices/{inv_a_id}/acceptance-link",
            headers=_headers(owner_b),
        ).status_code
        == 404
    )
    # Invoice A requested via business B's URL -> 404
    assert (
        client.get(
            f"/businesses/{biz_b}/invoices/{inv_a_id}", headers=_headers(owner_b)
        ).status_code
        == 404
    )


def test_summary_golden_vector_gst_toggle_and_missing_rate_422(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, owner = _register_and_login(client)
    biz_id, buyer_id = _setup_biz_and_buyer(client, owner)

    # Accepted 2026-10-20 + 45 days -> appointed_day 2026-12-04, interest_start 2026-12-05
    inv = _create_invoice(
        client,
        owner,
        biz_id,
        buyer_id,
        invoice_date="2026-10-20",
        supply_date="2026-10-20",
        taxable_value="84745.76",
        gst_amount="15254.24",
        total_amount="100000.00",
        has_written_agreement=True,
        agreed_days=45,
    )
    client.post(
        f"/businesses/{biz_id}/invoices/{inv['id']}/confirm",
        headers=_headers(owner),
    )

    # Accept via buyer link? Use owner-recorded or buyer link; here we test buyer link on today's date,
    # or for exact 2026-10-20 acceptance we record delivery_date = 2026-10-20 (deemed accepted 2026-10-20).
    summary = client.get(
        f"/businesses/{biz_id}/invoices/{inv['id']}/summary?as_of=2027-02-04",
        headers=_headers(owner),
    )
    assert summary.status_code == 200, summary.text
    data = summary.json()
    assert data["acceptance_date"] == "2026-10-20"
    assert data["appointed_day"] == "2026-12-04"
    assert data["interest_start"] == "2026-12-05"
    assert data["status"] == "OVERDUE"

    expected = compute_interest_schedule(
        principal=Decimal("100000.00"),
        interest_start_date=date(2026, 12, 5),
        as_of_date=date(2027, 2, 4),
        rate_table=RateTable([RateEntry(date(2026, 12, 4), Decimal("6.25"))]),
    )
    assert Decimal(data["interest_schedule"]["total_interest"]) == expected.total_interest
    assert Decimal(data["interest_schedule"]["closing_balance"]) == expected.closing_balance
    assert len(data["interest_schedule"]["rows"]) == len(expected.rows)
    assert data["interest_schedule"]["total_interest"] == "3149.41"

    # Toggle INTEREST_INCLUDES_GST=False -> principal becomes taxable_value (84745.76)
    from app.core.config import get_settings

    monkeypatch.setenv("INTEREST_INCLUDES_GST", "false")
    get_settings.cache_clear()
    try:
        summary_no_gst = client.get(
            f"/businesses/{biz_id}/invoices/{inv['id']}/summary?as_of=2027-02-04",
            headers=_headers(owner),
        )
        assert summary_no_gst.status_code == 200
        assert summary_no_gst.json()["interest_principal"] == "84745.76"
        assert summary_no_gst.json()["interest_schedule"]["total_interest"] != "3149.41"
    finally:
        monkeypatch.delenv("INTEREST_INCLUDES_GST", raising=False)
        get_settings.cache_clear()

    # Missing rate before 2025-04-01 -> 422
    old_inv = _create_invoice(
        client,
        owner,
        biz_id,
        buyer_id,
        invoice_date="2024-01-01",
        supply_date="2024-01-01",
        has_written_agreement=False,
    )
    client.post(
        f"/businesses/{biz_id}/invoices/{old_inv['id']}/confirm",
        headers=_headers(owner),
    )
    no_rate = client.get(
        f"/businesses/{biz_id}/invoices/{old_inv['id']}/summary?as_of=2024-06-01",
        headers=_headers(owner),
    )
    assert no_rate.status_code == 422


def test_acceptance_objections_and_public_links(
    client: TestClient, db_session: Session
) -> None:
    public_rate_limiter.clear()
    _, owner = _register_and_login(client)
    biz_id, buyer_id = _setup_biz_and_buyer(client, owner)
    inv = _create_invoice(
        client,
        owner,
        biz_id,
        buyer_id,
        invoice_date="2026-08-01",
        supply_date="2026-08-01",
        delivery_date="2026-08-01",
    )
    inv_id = inv["id"]
    client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/confirm",
        headers=_headers(owner),
    )

    # Objection after 15 days (day 20) is ignored -> acceptance remains 2026-08-01
    late_obj = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-events",
        headers=_headers(owner),
        json={
            "kind": "objection_raised",
            "occurred_on": "2026-08-21",
            "note": "Late complaint",
        },
    )
    assert late_obj.status_code == 201
    s1 = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2026-09-01",
        headers=_headers(owner),
    ).json()
    assert s1["acceptance_date"] == "2026-08-01"

    # Objection within 15 days (day 10) -> acceptance becomes None until removed
    early_obj = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-events",
        headers=_headers(owner),
        json={
            "kind": "objection_raised",
            "occurred_on": "2026-08-11",
            "note": "Damaged box",
        },
    )
    assert early_obj.status_code == 201
    s2 = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2026-09-01",
        headers=_headers(owner),
    ).json()
    assert s2["acceptance_date"] is None
    assert s2["status"] == "AWAITING_ACCEPTANCE"

    # Removal on 2026-08-25 -> acceptance becomes 2026-08-25
    rem = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-events",
        headers=_headers(owner),
        json={
            "kind": "objection_removed",
            "occurred_on": "2026-08-25",
            "note": "Replaced",
        },
    )
    assert rem.status_code == 201
    s3 = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2026-09-01",
        headers=_headers(owner),
    ).json()
    assert s3["acceptance_date"] == "2026-08-25"

    # Public acceptance link: create, GET (only allowed fields), confirm (idempotent), revoke -> 404
    link_res = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-link",
        headers=_headers(owner),
    )
    assert link_res.status_code == 201
    token = link_res.json()["path"].split("/accept/")[-1]

    pub_get = client.get(f"/public/acceptance/{token}")
    assert pub_get.status_code == 200
    assert set(pub_get.json().keys()) == {
        "business_name",
        "invoice_number",
        "invoice_date",
        "total_amount",
        "buyer_name",
    }

    assert client.get("/public/acceptance/nonexistent-token").status_code == 404

    conf1 = client.post(
        f"/public/acceptance/{token}/confirm",
        json={"buyer_name": "ABC Buyer", "note": "Received OK"},
    )
    assert conf1.status_code == 200
    conf2 = client.post(
        f"/public/acceptance/{token}/confirm",
        json={"buyer_name": "ABC Buyer", "note": "Duplicate click"},
    )
    assert conf2.status_code == 200
    assert conf2.json()["occurred_on"] == conf1.json()["occurred_on"]

    events = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-events",
        headers=_headers(owner),
    ).json()
    buyer_confirmed_events = [e for e in events if e["kind"] == "buyer_confirmed"]
    assert len(buyer_confirmed_events) == 1

    # Revoke link -> 404
    assert (
        client.delete(
            f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-link",
            headers=_headers(owner),
        ).status_code
        == 204
    )
    assert client.get(f"/public/acceptance/{token}").status_code == 404

    # Expired token -> 404
    link2 = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-link",
        headers=_headers(owner),
    )
    token2 = link2.json()["path"].split("/accept/")[-1]
    db_session.execute(
        text(
            "UPDATE acceptance_tokens SET expires_at = :past WHERE invoice_id = :iid AND revoked_at IS NULL"
        ),
        {
            "past": datetime.now(timezone.utc) - timedelta(days=1),
            "iid": uuid.UUID(inv_id),
        },
    )
    db_session.commit()
    assert client.get(f"/public/acceptance/{token2}").status_code == 404

    # acceptance_events cannot be updated or deleted in SQL
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(
            text("UPDATE acceptance_events SET note = 'tamper' WHERE invoice_id = :iid"),
            {"iid": uuid.UUID(inv_id)},
        )
    db_session.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(
            text("DELETE FROM acceptance_events WHERE invoice_id = :iid"),
            {"iid": uuid.UUID(inv_id)},
        )
    db_session.rollback()

    # Public rate limit returns 429 after 20 requests per IP
    public_rate_limiter.clear()
    for _ in range(20):
        client.get("/public/acceptance/unknown-rate-limit-test")
    limited = client.get("/public/acceptance/unknown-rate-limit-test")
    assert limited.status_code == 429
    public_rate_limiter.clear()
