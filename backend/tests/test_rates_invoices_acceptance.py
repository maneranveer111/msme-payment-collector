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


@pytest.fixture(scope="module")
def module_owner(throwaway_db) -> tuple[str, dict, str, str]:
    """One registered owner + business + buyer shared across read/validation tests."""
    from sqlalchemy.orm import sessionmaker

    from app.db.session import get_db
    from app.main import app

    engine, _ = throwaway_db
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as c:
            email, tokens = _register_and_login(c, prefix_or_email := None)
            biz_id, buyer_id = _setup_biz_and_buyer(c, tokens, "Shared Module Works")
            return email, tokens, biz_id, buyer_id
    finally:
        app.dependency_overrides.clear()


def test_get_interest_rates_requires_auth_and_returns_seeded_rows(
    client: TestClient, module_owner
) -> None:
    assert client.get("/interest-rates").status_code == 401

    _, tokens, _, _ = module_owner
    res = client.get("/interest-rates", headers=_headers(tokens))
    assert res.status_code == 200
    rows = res.json()
    assert len(rows) >= 6
    dates = {r["effective_from"] for r in rows}
    assert {"2025-04-01", "2025-12-05", "2026-12-04"}.issubset(dates)


def test_invoice_validation_rejects_total_mismatch(
    client: TestClient, module_owner
) -> None:
    _, tokens, biz_id, buyer_id = module_owner
    res = client.post(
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
    assert res.status_code == 422


def test_invoice_validation_rejects_more_than_2_decimals_and_over_max(
    client: TestClient, module_owner
) -> None:
    _, tokens, biz_id, buyer_id = module_owner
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


def test_invoice_validation_rejects_written_agreement_without_agreed_days(
    client: TestClient, module_owner
) -> None:
    _, tokens, biz_id, buyer_id = module_owner
    res = client.post(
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
    assert res.status_code == 422


def test_long_agreed_days_recorded_and_capped_at_45_in_summary(
    client: TestClient, module_owner
) -> None:
    _, tokens, biz_id, buyer_id = module_owner

    # 366 days is rejected
    bad = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "invoice_number": "INV-366",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "1000.00",
            "has_written_agreement": True,
            "agreed_days": 366,
        },
    )
    assert bad.status_code == 422

    # 365 days is accepted
    ok_365 = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "invoice_number": "INV-365",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "1000.00",
            "has_written_agreement": True,
            "agreed_days": 365,
        },
    )
    assert ok_365.status_code == 201
    assert ok_365.json()["agreed_days"] == 365

    # 60 days -> appointed_day = acceptance + 45, agreed_days_capped = True
    inv60 = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "invoice_number": "INV-60",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "100000.00",
            "has_written_agreement": True,
            "agreed_days": 60,
        },
    )
    assert inv60.status_code == 201
    inv60_id = inv60.json()["id"]
    sum60 = client.get(
        f"/businesses/{biz_id}/invoices/{inv60_id}/summary?as_of=2026-12-10",
        headers=_headers(tokens),
    )
    assert sum60.status_code == 200
    s60 = sum60.json()
    assert s60["agreed_days"] == 60
    assert s60["agreed_days_capped"] is True
    assert s60["appointed_day"] == "2026-12-04"

    # 30 days -> agreed_days_capped = False
    inv30 = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "invoice_number": "INV-30",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "100000.00",
            "has_written_agreement": True,
            "agreed_days": 30,
        },
    )
    assert inv30.status_code == 201
    inv30_id = inv30.json()["id"]
    sum30 = client.get(
        f"/businesses/{biz_id}/invoices/{inv30_id}/summary?as_of=2026-12-10",
        headers=_headers(tokens),
    )
    assert sum30.status_code == 200
    s30 = sum30.json()
    assert s30["agreed_days"] == 30
    assert s30["agreed_days_capped"] is False
    assert s30["appointed_day"] == "2026-11-19"


def test_invoice_rejects_buyer_from_another_business(
    client: TestClient, module_owner
) -> None:
    _, owner_a, biz_a, _ = module_owner
    _, owner_b = _register_and_login(client)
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
    client: TestClient, module_owner
) -> None:
    _, owner_a, biz_a, buyer_a = module_owner
    _, owner_b = _register_and_login(client)
    biz_b, buyer_b = _setup_biz_and_buyer(client, owner_b, "Biz B")

    inv_num = f"INV-UNIQ-{uuid.uuid4().hex[:5]}"
    inv1 = _create_invoice(
        client,
        owner_a,
        biz_a,
        buyer_a,
        invoice_number=inv_num,
        invoice_date="2026-05-01",
        supply_date="2026-05-01",
    )
    assert inv1["financial_year"] == "2026-27"

    dup = client.post(
        f"/businesses/{biz_a}/invoices",
        headers=_headers(owner_a),
        json={
            "buyer_id": buyer_a,
            "invoice_number": inv_num,
            "invoice_date": "2026-06-01",
            "supply_date": "2026-06-01",
            "activity": "manufacturing",
            "taxable_value": "5000.00",
        },
    )
    assert dup.status_code == 409

    diff_fy = _create_invoice(
        client,
        owner_a,
        biz_a,
        buyer_a,
        invoice_number=inv_num,
        invoice_date="2027-04-01",
        supply_date="2027-04-01",
    )
    assert diff_fy["financial_year"] == "2027-28"

    diff_biz = _create_invoice(
        client,
        owner_b,
        biz_b,
        buyer_b,
        invoice_number=inv_num,
        invoice_date="2026-05-01",
        supply_date="2026-05-01",
    )
    assert diff_biz["invoice_number"] == inv_num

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
        invoice_number=inv_num,
        invoice_date="2026-06-01",
        supply_date="2026-06-01",
    )
    assert reused["invoice_number"] == inv_num


def test_invoice_list_status_filter_before_pagination(client: TestClient) -> None:
    _, owner = _register_and_login(client)
    biz_id, buyer_id = _setup_biz_and_buyer(client, owner, "Paging Works")

    for idx in range(3):
        _create_invoice(
            client, owner, biz_id, buyer_id, invoice_number=f"INV-PAGE-{idx}"
        )
    cancelled = _create_invoice(
        client, owner, biz_id, buyer_id, invoice_number="INV-PAGE-CANC"
    )
    client.post(
        f"/businesses/{biz_id}/invoices/{cancelled['id']}/cancel",
        headers=_headers(owner),
        json={"reason": "Void"},
    )

    page2 = client.get(
        f"/businesses/{biz_id}/invoices?status=DRAFT&limit=2&offset=2",
        headers=_headers(owner),
    )
    assert page2.status_code == 200
    data = page2.json()
    assert data["total"] == 3
    assert len(data["items"]) == 1
    assert data["items"][0]["status"] == "DRAFT"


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

    inv = _create_invoice(client, staff, biz_id, buyer_id)
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv['id']}/confirm",
            headers=_headers(staff),
        ).status_code
        == 403
    )

    conf = client.post(
        f"/businesses/{biz_id}/invoices/{inv['id']}/confirm",
        headers=_headers(acct),
    )
    assert conf.status_code == 200
    assert conf.json()["confirmed_at"] is not None
    assert conf.json()["eligibility_at_confirmation"]["eligibility"] == "ELIGIBLE"

    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv['id']}/confirm",
            headers=_headers(owner),
        ).status_code
        == 409
    )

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


def test_invoice_amend_reuses_original_number_and_cancels_old(
    client: TestClient, module_owner
) -> None:
    _, owner, biz_id, buyer_id = module_owner
    orig_num = f"INV-AMEND-{uuid.uuid4().hex[:5]}"
    old_inv = _create_invoice(
        client, owner, biz_id, buyer_id, invoice_number=orig_num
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
    assert new_inv["invoice_number"].startswith(f"{orig_num}-AMEND-")

    conf_new = client.post(
        f"/businesses/{biz_id}/invoices/{new_inv['id']}/confirm",
        headers=_headers(owner),
    )
    assert conf_new.status_code == 200
    assert conf_new.json()["invoice_number"] == orig_num

    old_after = client.get(
        f"/businesses/{biz_id}/invoices/{old_inv['id']}",
        headers=_headers(owner),
    ).json()
    assert old_after["cancelled_at"] is not None
    assert f"superseded by {orig_num}" in old_after["cancelled_reason"]


def test_invoice_amend_confirm_collision_returns_409(
    client: TestClient, module_owner
) -> None:
    _, owner, biz_id, buyer_id = module_owner
    orig_num = f"INV-COL-{uuid.uuid4().hex[:5]}"
    old_inv = _create_invoice(
        client, owner, biz_id, buyer_id, invoice_number=orig_num
    )
    client.post(
        f"/businesses/{biz_id}/invoices/{old_inv['id']}/confirm",
        headers=_headers(owner),
    )
    new_inv = client.post(
        f"/businesses/{biz_id}/invoices/{old_inv['id']}/amend",
        headers=_headers(owner),
    ).json()

    # Cancel old_inv manually, then create another active invoice with orig_num
    client.post(
        f"/businesses/{biz_id}/invoices/{old_inv['id']}/cancel",
        headers=_headers(owner),
        json={"reason": "Manual cancel"},
    )
    _create_invoice(client, owner, biz_id, buyer_id, invoice_number=orig_num)

    # Now confirming the amended draft would collide on stripped orig_num -> 409
    res = client.post(
        f"/businesses/{biz_id}/invoices/{new_inv['id']}/confirm",
        headers=_headers(owner),
    )
    assert res.status_code == 409


def test_invoice_and_acceptance_tenant_isolation(
    client: TestClient, module_owner
) -> None:
    _, owner_a, biz_a, buyer_a = module_owner
    _, owner_b = _register_and_login(client)
    biz_b, _ = _setup_biz_and_buyer(client, owner_b, "Biz B")

    inv_a = _create_invoice(client, owner_a, biz_a, buyer_a)
    inv_a_id = inv_a["id"]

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
        client.get(
            f"/businesses/{biz_a}/invoices/{inv_a_id}/acceptance-events",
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
    assert (
        client.get(
            f"/businesses/{biz_b}/invoices/{inv_a_id}", headers=_headers(owner_b)
        ).status_code
        == 404
    )


def test_summary_golden_vector_and_gst_toggle(
    client: TestClient, module_owner, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, owner, biz_id, buyer_id = module_owner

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


def test_summary_returns_422_when_no_rate_exists(
    client: TestClient, module_owner
) -> None:
    _, owner, biz_id, buyer_id = module_owner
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


def test_acceptance_late_objection_ignored(
    client: TestClient, module_owner
) -> None:
    _, owner, biz_id, buyer_id = module_owner
    inv = _create_invoice(
        client,
        owner,
        biz_id,
        buyer_id,
        invoice_date="2026-08-01",
        supply_date="2026-08-01",
        delivery_date="2026-08-01",
    )
    client.post(
        f"/businesses/{biz_id}/invoices/{inv['id']}/confirm",
        headers=_headers(owner),
    )
    late = client.post(
        f"/businesses/{biz_id}/invoices/{inv['id']}/acceptance-events",
        headers=_headers(owner),
        json={
            "kind": "objection_raised",
            "occurred_on": "2026-08-21",
            "note": "Late complaint",
        },
    )
    assert late.status_code == 201
    s = client.get(
        f"/businesses/{biz_id}/invoices/{inv['id']}/summary?as_of=2026-09-01",
        headers=_headers(owner),
    ).json()
    assert s["acceptance_date"] == "2026-08-01"


def test_acceptance_objection_and_removal_updates_date(
    client: TestClient, module_owner
) -> None:
    _, owner, biz_id, buyer_id = module_owner
    inv = _create_invoice(
        client,
        owner,
        biz_id,
        buyer_id,
        invoice_date="2026-08-01",
        supply_date="2026-08-01",
        delivery_date="2026-08-01",
    )
    client.post(
        f"/businesses/{biz_id}/invoices/{inv['id']}/confirm",
        headers=_headers(owner),
    )
    client.post(
        f"/businesses/{biz_id}/invoices/{inv['id']}/acceptance-events",
        headers=_headers(owner),
        json={
            "kind": "objection_raised",
            "occurred_on": "2026-08-11",
            "note": "Damaged box",
        },
    )
    s2 = client.get(
        f"/businesses/{biz_id}/invoices/{inv['id']}/summary?as_of=2026-09-01",
        headers=_headers(owner),
    ).json()
    assert s2["acceptance_date"] is None
    assert s2["status"] == "DISPUTED"

    client.post(
        f"/businesses/{biz_id}/invoices/{inv['id']}/acceptance-events",
        headers=_headers(owner),
        json={
            "kind": "objection_removed",
            "occurred_on": "2026-08-25",
            "note": "Replaced",
        },
    )
    s3 = client.get(
        f"/businesses/{biz_id}/invoices/{inv['id']}/summary?as_of=2026-09-01",
        headers=_headers(owner),
    ).json()
    assert s3["acceptance_date"] == "2026-08-25"


def test_public_acceptance_token_states_and_allowed_fields(
    client: TestClient, module_owner, db_session: Session
) -> None:
    public_rate_limiter.clear()
    _, owner, biz_id, buyer_id = module_owner
    inv = _create_invoice(client, owner, biz_id, buyer_id)
    inv_id = inv["id"]
    client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/confirm",
        headers=_headers(owner),
    )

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

    unknown = client.get("/public/acceptance/nonexistent-token")
    assert unknown.status_code == 404

    client.delete(
        f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-link",
        headers=_headers(owner),
    )
    revoked = client.get(f"/public/acceptance/{token}")
    assert revoked.status_code == 404
    assert revoked.json()["detail"] == unknown.json()["detail"]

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
    expired = client.get(f"/public/acceptance/{token2}")
    assert expired.status_code == 404
    assert expired.json()["detail"] == unknown.json()["detail"]
    public_rate_limiter.clear()


def test_public_acceptance_confirm_idempotent_and_rate_limit(
    client: TestClient, module_owner
) -> None:
    public_rate_limiter.clear()
    _, owner, biz_id, buyer_id = module_owner
    inv = _create_invoice(client, owner, biz_id, buyer_id)
    inv_id = inv["id"]
    client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/confirm",
        headers=_headers(owner),
    )
    token = (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-link",
            headers=_headers(owner),
        )
        .json()["path"]
        .split("/accept/")[-1]
    )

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
    assert len([e for e in events if e["kind"] == "buyer_confirmed"]) == 1

    public_rate_limiter.clear()
    for _ in range(20):
        client.get("/public/acceptance/unknown-rate-limit-test")
    assert client.get("/public/acceptance/unknown-rate-limit-test").status_code == 429
    public_rate_limiter.clear()


def test_acceptance_events_immutable_in_sql(
    client: TestClient, module_owner, db_session: Session
) -> None:
    _, owner, biz_id, buyer_id = module_owner
    inv = _create_invoice(client, owner, biz_id, buyer_id)
    inv_id = inv["id"]
    client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/confirm",
        headers=_headers(owner),
    )
    client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-events",
        headers=_headers(owner),
        json={"kind": "delivery_recorded", "occurred_on": "2026-08-01"},
    )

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


def test_public_buyer_confirm_does_not_move_acceptance_or_due_date(
    client: TestClient, module_owner
) -> None:
    public_rate_limiter.clear()
    _, owner, biz_id, buyer_id = module_owner
    inv = _create_invoice(
        client,
        owner,
        biz_id,
        buyer_id,
        invoice_date="2026-10-20",
        supply_date="2026-10-20",
        delivery_date="2026-10-20",
        taxable_value="100000.00",
        gst_amount="0.00",
        has_written_agreement=True,
        agreed_days=45,
    )
    inv_id = inv["id"]
    client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/confirm",
        headers=_headers(owner),
    )
    token = (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-link",
            headers=_headers(owner),
        )
        .json()["path"]
        .split("/accept/")[-1]
    )
    conf = client.post(
        f"/public/acceptance/{token}/confirm",
        json={"buyer_name": "Late Buyer", "note": "Received"},
    )
    assert conf.status_code == 200

    summary = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2027-02-04",
        headers=_headers(owner),
    )
    assert summary.status_code == 200
    data = summary.json()
    assert data["acceptance_date"] == "2026-10-20"
    assert data["appointed_day"] == "2026-12-04"
    assert data["interest_start"] == "2026-12-05"
    assert data["interest_schedule"]["total_interest"] == "3149.41"
    assert data["interest_schedule"]["closing_balance"] == "103149.41"
    assert data["status"] == "OVERDUE"
    public_rate_limiter.clear()
