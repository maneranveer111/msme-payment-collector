import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session


def _headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _setup_biz_buyer(client: TestClient, name: str = "Pay Works"):
    email = f"pay-{uuid.uuid4().hex[:8]}@example.com"
    client.post(
        "/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": name},
    )
    tokens = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    ).json()
    biz_id = client.post(
        "/businesses",
        headers=_headers(tokens),
        json={
            "name": name,
            "udyam_number": "UDYAM-GJ-01-0012345",
            "udyam_date": "2024-01-01",
            "enterprise_class": "micro",
            "activity": "manufacturing",
        },
    ).json()["id"]
    buyer_id = client.post(
        f"/businesses/{biz_id}/buyers",
        headers=_headers(tokens),
        json={"name": "ABC Industries"},
    ).json()["id"]
    return tokens, biz_id, buyer_id


def _seed_confirmed_invoice_sql(
    db: Session,
    biz_id: str,
    buyer_id: str,
    *,
    invoice_number: str | None = None,
    invoice_date: date = date(2026, 10, 20),
    supply_date: date = date(2026, 10, 20),
    taxable: str = "100000.00",
    gst: str = "0.00",
    total: str = "100000.00",
    has_written_agreement: bool = True,
    agreed_days: int = 45,
) -> str:
    inv_id = uuid.uuid4()
    num = invoice_number or f"INV-{uuid.uuid4().hex[:6]}"
    fy_start = invoice_date.year if invoice_date.month >= 4 else invoice_date.year - 1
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
                :id, :bid, :buyer_id, :num, :inv_dt,
                :fy, :sup_dt, :sup_dt, 'manufacturing',
                :taxable, :gst, :total,
                :written, :days, :now
            )
            """
        ),
        {
            "id": inv_id,
            "bid": uuid.UUID(biz_id),
            "buyer_id": uuid.UUID(buyer_id),
            "num": num,
            "inv_dt": invoice_date,
            "fy": fy,
            "sup_dt": supply_date,
            "taxable": taxable,
            "gst": gst,
            "total": total,
            "written": has_written_agreement,
            "days": agreed_days,
            "now": datetime.now(timezone.utc),
        },
    )
    db.commit()
    return str(inv_id)


def test_payment_states_cash_and_cheque_lifecycle(client: TestClient) -> None:
    tokens, biz_id, buyer_id = _setup_biz_buyer(client)

    # Cash is effective immediately + cash_over_limit warning (not blocked)
    cash = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "cash",
            "amount": "250000.00",
            "received_on": "2026-12-20",
        },
    )
    assert cash.status_code == 201
    assert cash.json()["state"] == "EFFECTIVE"
    assert cash.json()["effective_on"] == "2026-12-20"
    assert "cash_over_limit" in cash.json()["warnings"]

    # Receipt endpoint for cash includes signature note
    rcpt = client.get(
        f"/businesses/{biz_id}/payments/{cash.json()['id']}/receipt",
        headers=_headers(tokens),
    )
    assert rcpt.status_code == 200
    assert rcpt.json()["cash_signature_note"] is not None

    # Verify once
    v1 = client.post(
        f"/businesses/{biz_id}/payments/{cash.json()['id']}/events",
        headers=_headers(tokens),
        json={"kind": "verified", "occurred_on": "2026-12-20", "method": "owner_confirmed"},
    )
    assert v1.status_code == 201
    v2 = client.post(
        f"/businesses/{biz_id}/payments/{cash.json()['id']}/events",
        headers=_headers(tokens),
        json={"kind": "verified", "occurred_on": "2026-12-21", "method": "owner_confirmed"},
    )
    assert v2.status_code == 409

    # Post-dated cheque lifecycle and invalid transitions
    chq = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "cheque",
            "amount": "20000.00",
            "received_on": "2026-12-10",
            "cheque_number": "CHQ-001",
            "cheque_date": "2026-12-18",
        },
    )
    assert chq.status_code == 201
    chq_id = chq.json()["id"]
    assert chq.json()["state"] == "RECEIVED"

    # Cannot clear before deposit
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{chq_id}/events",
            headers=_headers(tokens),
            json={"kind": "cleared", "occurred_on": "2026-12-20"},
        ).status_code
        == 409
    )

    # Deposit
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{chq_id}/events",
            headers=_headers(tokens),
            json={"kind": "deposited", "occurred_on": "2026-12-17"},
        ).status_code
        == 201
    )
    # Cannot clear before cheque_date
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{chq_id}/events",
            headers=_headers(tokens),
            json={"kind": "cleared", "occurred_on": "2026-12-17"},
        ).status_code
        == 409
    )
    # Clear on 2026-12-20
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{chq_id}/events",
            headers=_headers(tokens),
            json={"kind": "cleared", "occurred_on": "2026-12-20"},
        ).status_code
        == 201
    )
    # Cannot bounce after clear
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{chq_id}/events",
            headers=_headers(tokens),
            json={"kind": "bounced", "occurred_on": "2026-12-21"},
        ).status_code
        == 409
    )
    # Reversed allowed once
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{chq_id}/events",
            headers=_headers(tokens),
            json={"kind": "reversed", "occurred_on": "2026-12-22"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{chq_id}/events",
            headers=_headers(tokens),
            json={"kind": "reversed", "occurred_on": "2026-12-23"},
        ).status_code
        == 409
    )

    # Bounced cheque cannot clear after bounce
    chq2 = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "cheque",
            "amount": "5000.00",
            "received_on": "2026-12-10",
            "cheque_number": "CHQ-002",
        },
    ).json()["id"]
    client.post(
        f"/businesses/{biz_id}/payments/{chq2}/events",
        headers=_headers(tokens),
        json={"kind": "deposited", "occurred_on": "2026-12-11"},
    )
    client.post(
        f"/businesses/{biz_id}/payments/{chq2}/events",
        headers=_headers(tokens),
        json={"kind": "bounced", "occurred_on": "2026-12-12"},
    )
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{chq2}/events",
            headers=_headers(tokens),
            json={"kind": "cleared", "occurred_on": "2026-12-13"},
        ).status_code
        == 409
    )


def test_payment_idempotency_and_duplicate_warning(client: TestClient) -> None:
    tokens, biz_id, buyer_id = _setup_biz_buyer(client, "Idem Biz")
    body = {
        "buyer_id": buyer_id,
        "mode": "upi",
        "amount": "1500.00",
        "received_on": "2026-12-20",
        "reference": "UTR-123",
    }

    r1 = client.post(
        f"/businesses/{biz_id}/payments",
        headers={**_headers(tokens), "Idempotency-Key": "key-1"},
        json=body,
    )
    assert r1.status_code == 201
    r2 = client.post(
        f"/businesses/{biz_id}/payments",
        headers={**_headers(tokens), "Idempotency-Key": "key-1"},
        json=body,
    )
    assert r2.status_code == 200
    assert r2.json()["id"] == r1.json()["id"]

    # Same key, different body -> 409
    diff_body = {**body, "amount": "1600.00"}
    assert (
        client.post(
            f"/businesses/{biz_id}/payments",
            headers={**_headers(tokens), "Idempotency-Key": "key-1"},
            json=diff_body,
        ).status_code
        == 409
    )

    # Different key, identical payment -> possible_duplicate warning, still stored
    r3 = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json=body,
    )
    assert r3.status_code == 201
    assert "possible_duplicate" in r3.json()["warnings"]
    assert r3.json()["id"] != r1.json()["id"]


def test_allocation_rules_overpayment_release_and_fifo_auto_allocate(
    client: TestClient, db_session: Session
) -> None:
    tokens, biz_id, buyer_id = _setup_biz_buyer(client, "Alloc Biz")
    other_buyer_id = client.post(
        f"/businesses/{biz_id}/buyers",
        headers=_headers(tokens),
        json={"name": "Other Buyer"},
    ).json()["id"]

    inv1 = _seed_confirmed_invoice_sql(
        db_session, biz_id, buyer_id, invoice_date=date(2026, 10, 1), supply_date=date(2026, 10, 1), total="1000.00", taxable="1000.00"
    )
    inv2 = _seed_confirmed_invoice_sql(
        db_session, biz_id, buyer_id, invoice_date=date(2026, 10, 5), supply_date=date(2026, 10, 5), total="1000.00", taxable="1000.00"
    )
    inv3 = _seed_confirmed_invoice_sql(
        db_session, biz_id, buyer_id, invoice_date=date(2026, 10, 10), supply_date=date(2026, 10, 10), total="1000.00", taxable="1000.00"
    )
    inv_other = _seed_confirmed_invoice_sql(
        db_session, biz_id, other_buyer_id, invoice_date=date(2026, 10, 1), supply_date=date(2026, 10, 1), total="500.00", taxable="500.00"
    )

    # Uncleared cheque cannot be allocated
    chq_id = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "cheque",
            "amount": "500.00",
            "received_on": "2026-12-05",
            "cheque_number": "CHQ-ALLOC",
        },
    ).json()["id"]
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{chq_id}/allocations",
            headers=_headers(tokens),
            json={"invoice_id": inv1, "amount": "100.00"},
        ).status_code
        == 409
    )

    pmt_id = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "neft_rtgs",
            "amount": "1500.00",
            "received_on": "2026-12-05",
        },
    ).json()["id"]

    # Cross-buyer allocation rejected
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{pmt_id}/allocations",
            headers=_headers(tokens),
            json={"invoice_id": inv_other, "amount": "100.00"},
        ).status_code
        == 409
    )
    # Overpaying an invoice rejected with readable message + code + max_allowed
    over_inv = client.post(
        f"/businesses/{biz_id}/payments/{pmt_id}/allocations",
        headers=_headers(tokens),
        json={"invoice_id": inv1, "amount": "1200.00"},
    )
    assert over_inv.status_code == 409
    over_body = over_inv.json()
    assert over_body["detail"].startswith("This invoice can take at most ₹")
    assert "max_allowed=" not in over_body["detail"]
    assert over_body["code"] == "OVERPAYMENT"
    assert over_body["max_allowed"] == "1009.10"

    # Sequential concurrency-style over-allocation of payment
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{pmt_id}/allocations",
            headers=_headers(tokens),
            json={"invoice_id": inv1, "amount": "800.00"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{pmt_id}/allocations",
            headers=_headers(tokens),
            json={"invoice_id": inv2, "amount": "800.00"},
        ).status_code
        == 409
    )

    # Reversed blocked while allocations are active
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{pmt_id}/events",
            headers=_headers(tokens),
            json={"kind": "reversed", "occurred_on": "2026-12-06"},
        ).status_code
        == 409
    )

    # Release frees the amount, then FIFO auto-allocate fills inv1 then inv2
    assert (
        client.post(
            f"/businesses/{biz_id}/payments/{pmt_id}/allocations/release",
            headers=_headers(tokens),
            json={"invoice_id": inv1, "amount": "800.00"},
        ).status_code
        == 201
    )
    auto = client.post(
        f"/businesses/{biz_id}/payments/{pmt_id}/auto-allocate",
        headers=_headers(tokens),
    )
    assert auto.status_code == 200
    assert auto.json()["allocated_now"] == "1500.00"
    assert auto.json()["unallocated_remaining"] == "0.00"
    assert len(auto.json()["allocations"]) == 2
    assert auto.json()["allocations"][0]["invoice_id"] == inv1
    assert auto.json()["allocations"][1]["invoice_id"] == inv2
    assert all(a["invoice_id"] != inv3 for a in auto.json()["allocations"])


def test_money_vectors_l2_l4_verified_unverified_and_settle_via_summary(
    client: TestClient, db_session: Session
) -> None:
    tokens, biz_id, buyer_id = _setup_biz_buyer(client, "Vector Biz")

    # Vector L2: invoice accepted 2026-10-20 + 45d -> interest_start 2026-12-05
    inv_l2 = _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id)
    chq_id = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "cheque",
            "amount": "20000.00",
            "received_on": "2026-12-10",
            "cheque_number": "CHQ-L2",
        },
    ).json()["id"]
    client.post(
        f"/businesses/{biz_id}/payments/{chq_id}/events",
        headers=_headers(tokens),
        json={"kind": "deposited", "occurred_on": "2026-12-17"},
    )
    client.post(
        f"/businesses/{biz_id}/payments/{chq_id}/events",
        headers=_headers(tokens),
        json={"kind": "cleared", "occurred_on": "2026-12-20"},
    )
    client.post(
        f"/businesses/{biz_id}/payments/{chq_id}/allocations",
        headers=_headers(tokens),
        json={"invoice_id": inv_l2, "amount": "20000.00"},
    )

    s_l2 = client.get(
        f"/businesses/{biz_id}/invoices/{inv_l2}/summary?as_of=2027-02-04",
        headers=_headers(tokens),
    ).json()
    assert s_l2["principal_remaining"] == "80756.05"
    assert s_l2["interest_unpaid_total"] == "1923.25"
    assert s_l2["balance_due"] == "82679.30"
    assert s_l2["total_paid"] == "20000.00"
    assert s_l2["verified_paid_total"] == "0.00"
    assert s_l2["unverified_paid_total"] == "20000.00"
    assert s_l2["status"] == "PART_PAID"

    # Mark verified -> shifts to verified_paid_total
    client.post(
        f"/businesses/{biz_id}/payments/{chq_id}/events",
        headers=_headers(tokens),
        json={"kind": "verified", "occurred_on": "2026-12-21", "method": "bank_statement"},
    )
    s_l2_v = client.get(
        f"/businesses/{biz_id}/invoices/{inv_l2}/summary?as_of=2027-02-04",
        headers=_headers(tokens),
    ).json()
    assert s_l2_v["verified_paid_total"] == "20000.00"
    assert s_l2_v["unverified_paid_total"] == "0.00"

    # Vector L4: credit note 10000.00 on 2026-12-05 -> balance 91406.25 on 2027-01-04
    inv_l4 = _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id)
    adj = client.post(
        f"/businesses/{biz_id}/invoices/{inv_l4}/adjustments",
        headers=_headers(tokens),
        json={
            "kind": "credit_note",
            "amount": "10000.00",
            "effective_on": "2026-12-05",
            "reason": "Price revision",
        },
    )
    assert adj.status_code == 201
    s_l4 = client.get(
        f"/businesses/{biz_id}/invoices/{inv_l4}/summary?as_of=2027-01-04",
        headers=_headers(tokens),
    ).json()
    assert s_l4["balance_due"] == "91406.25"

    # Bounced cheque leaves invoice balance unchanged
    chq_b = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "cheque",
            "amount": "5000.00",
            "received_on": "2026-12-10",
            "cheque_number": "CHQ-BOUNCE",
        },
    ).json()["id"]
    client.post(
        f"/businesses/{biz_id}/payments/{chq_b}/events",
        headers=_headers(tokens),
        json={"kind": "deposited", "occurred_on": "2026-12-11"},
    )
    client.post(
        f"/businesses/{biz_id}/payments/{chq_b}/events",
        headers=_headers(tokens),
        json={"kind": "bounced", "occurred_on": "2026-12-12"},
    )
    s_l4_bounced = client.get(
        f"/businesses/{biz_id}/invoices/{inv_l4}/summary?as_of=2027-01-04",
        headers=_headers(tokens),
    ).json()
    assert s_l4_bounced["balance_due"] == "91406.25"

    # Voiding the adjustment restores the full balance
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv_l4}/adjustments/{adj.json()['id']}/void",
            headers=_headers(tokens),
            json={"reason": "Issued in error"},
        ).status_code
        == 200
    )
    s_l4_void = client.get(
        f"/businesses/{biz_id}/invoices/{inv_l4}/summary?as_of=2027-01-04",
        headers=_headers(tokens),
    ).json()
    assert s_l4_void["balance_due"] == "101562.50"

    # Settle invoice fully with payment + TDS adjustment -> SETTLED
    inv_settle = _seed_confirmed_invoice_sql(
        db_session, biz_id, buyer_id, total="10000.00", taxable="10000.00"
    )
    tds = client.post(
        f"/businesses/{biz_id}/invoices/{inv_settle}/adjustments",
        headers=_headers(tokens),
        json={"kind": "tds", "amount": "1000.00", "effective_on": "2026-12-05", "reason": "TDS 10%"},
    )
    assert tds.status_code == 201
    pmt_s = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "neft_rtgs",
            "amount": "9000.00",
            "received_on": "2026-12-05",
            "allocations": [{"invoice_id": inv_settle, "amount": "9000.00"}],
        },
    )
    assert pmt_s.status_code == 201
    s_settle = client.get(
        f"/businesses/{biz_id}/invoices/{inv_settle}/summary?as_of=2027-01-04",
        headers=_headers(tokens),
    ).json()
    assert s_settle["balance_due"] == "0.00"
    assert s_settle["status"] == "SETTLED"

    # Ledger endpoint returns chronological lines
    led = client.get(
        f"/businesses/{biz_id}/invoices/{inv_l2}/ledger?as_of=2027-02-04",
        headers=_headers(tokens),
    )
    assert led.status_code == 200
    assert led.json()["balance_due"] == "82679.30"
    assert len(led.json()["lines"]) >= 3


def test_payment_roles_and_tenant_isolation(
    client: TestClient, db_session: Session
) -> None:
    owner_a, biz_a, buyer_a = _setup_biz_buyer(client, "Role A")
    owner_b, biz_b, _ = _setup_biz_buyer(client, "Role B")

    staff_email = f"st-{uuid.uuid4().hex[:6]}@example.com"
    client.post("/auth/register", json={"email": staff_email, "password": "StrongPass123!", "full_name": "Staff"})
    staff_tokens = client.post("/auth/login", json={"email": staff_email, "password": "StrongPass123!"}).json()
    client.post(f"/businesses/{biz_a}/members", headers=_headers(owner_a), json={"email": staff_email, "role": "staff"})

    acct_email = f"ac-{uuid.uuid4().hex[:6]}@example.com"
    client.post("/auth/register", json={"email": acct_email, "password": "StrongPass123!", "full_name": "Acct"})
    acct_tokens = client.post("/auth/login", json={"email": acct_email, "password": "StrongPass123!"}).json()
    client.post(f"/businesses/{biz_a}/members", headers=_headers(owner_a), json={"email": acct_email, "role": "accountant"})

    inv_id = _seed_confirmed_invoice_sql(db_session, biz_a, buyer_a, total="5000.00", taxable="5000.00")
    pmt_id = client.post(
        f"/businesses/{biz_a}/payments",
        headers=_headers(staff_tokens),
        json={"buyer_id": buyer_a, "mode": "upi", "amount": "1000.00", "received_on": "2026-12-05"},
    ).json()["id"]

    # Staff cannot verify, reverse, create adjustment, release allocation
    assert client.post(f"/businesses/{biz_a}/payments/{pmt_id}/events", headers=_headers(staff_tokens), json={"kind": "verified", "occurred_on": "2026-12-05"}).status_code == 403
    assert client.post(f"/businesses/{biz_a}/payments/{pmt_id}/events", headers=_headers(staff_tokens), json={"kind": "reversed", "occurred_on": "2026-12-05"}).status_code == 403
    assert client.post(f"/businesses/{biz_a}/invoices/{inv_id}/adjustments", headers=_headers(staff_tokens), json={"kind": "discount", "amount": "100.00", "effective_on": "2026-12-05", "reason": "No"}).status_code == 403
    assert client.post(f"/businesses/{biz_a}/payments/{pmt_id}/allocations/release", headers=_headers(staff_tokens), json={"invoice_id": inv_id, "amount": "100.00"}).status_code == 403

    # Accountant can create adjustment but cannot void it (owner only)
    adj = client.post(
        f"/businesses/{biz_a}/invoices/{inv_id}/adjustments",
        headers=_headers(acct_tokens),
        json={"kind": "discount", "amount": "100.00", "effective_on": "2026-12-05", "reason": "OK"},
    )
    assert adj.status_code == 201
    assert (
        client.post(
            f"/businesses/{biz_a}/invoices/{inv_id}/adjustments/{adj.json()['id']}/void",
            headers=_headers(acct_tokens),
            json={"reason": "No"},
        ).status_code
        == 403
    )

    # Tenant isolation
    assert client.get(f"/businesses/{biz_a}/payments", headers=_headers(owner_b)).status_code == 404
    assert client.get(f"/businesses/{biz_a}/payments/{pmt_id}", headers=_headers(owner_b)).status_code == 404
    assert client.get(f"/businesses/{biz_b}/payments/{pmt_id}", headers=_headers(owner_b)).status_code == 404
    assert client.get(f"/businesses/{biz_a}/payments/{pmt_id}/receipt", headers=_headers(owner_b)).status_code == 404
    assert client.get(f"/businesses/{biz_a}/invoices/{inv_id}/adjustments", headers=_headers(owner_b)).status_code == 404
    assert client.get(f"/businesses/{biz_a}/invoices/{inv_id}/ledger", headers=_headers(owner_b)).status_code == 404


def test_payment_and_adjustment_tables_are_append_only_in_sql(
    client: TestClient, db_session: Session
) -> None:
    tokens, biz_id, buyer_id = _setup_biz_buyer(client, "Immutable Biz")
    inv_id = _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id, total="5000.00", taxable="5000.00")

    pmt_id = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={"buyer_id": buyer_id, "mode": "neft_rtgs", "amount": "1000.00", "received_on": "2026-12-05"},
    ).json()["id"]
    client.post(
        f"/businesses/{biz_id}/payments/{pmt_id}/events",
        headers=_headers(tokens),
        json={"kind": "verified", "occurred_on": "2026-12-05", "method": "bank_statement"},
    )
    client.post(
        f"/businesses/{biz_id}/payments/{pmt_id}/allocations",
        headers=_headers(tokens),
        json={"invoice_id": inv_id, "amount": "1000.00"},
    )
    adj_id = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/adjustments",
        headers=_headers(tokens),
        json={"kind": "discount", "amount": "100.00", "effective_on": "2026-12-05", "reason": "Cash disc"},
    ).json()["id"]
    client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/adjustments/{adj_id}/void",
        headers=_headers(tokens),
        json={"reason": "Mistake"},
    )

    for table, col, val in [
        ("payments", "note", "'x'"),
        ("payment_events", "note", "'x'"),
        ("payment_allocations", "amount", "1.00"),
        ("adjustments", "reason", "'x'"),
        ("adjustment_voids", "reason", "'x'"),
    ]:
        with pytest.raises(DBAPIError, match="append-only"):
            db_session.execute(text(f"UPDATE {table} SET {col} = {val}"))
        db_session.rollback()
        with pytest.raises(DBAPIError, match="append-only"):
            db_session.execute(text(f"DELETE FROM {table}"))
        db_session.rollback()


def test_duplicate_deposited_and_cleared_events_return_409(
    client: TestClient, db_session: Session
) -> None:
    tokens, biz_id, buyer_id = _setup_biz_buyer(client, "DupCheque")
    chq = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "cheque",
            "amount": "10000.00",
            "received_on": "2026-12-10",
            "cheque_number": "CHQ-DUP1",
        },
    ).json()["id"]

    d1 = client.post(
        f"/businesses/{biz_id}/payments/{chq}/events",
        headers=_headers(tokens),
        json={"kind": "deposited", "occurred_on": "2026-12-11"},
    )
    assert d1.status_code == 201
    d2 = client.post(
        f"/businesses/{biz_id}/payments/{chq}/events",
        headers=_headers(tokens),
        json={"kind": "deposited", "occurred_on": "2026-12-12"},
    )
    assert d2.status_code == 409
    assert "already deposited" in d2.json()["detail"].lower()

    c1 = client.post(
        f"/businesses/{biz_id}/payments/{chq}/events",
        headers=_headers(tokens),
        json={"kind": "cleared", "occurred_on": "2026-12-15"},
    )
    assert c1.status_code == 201
    c2 = client.post(
        f"/businesses/{biz_id}/payments/{chq}/events",
        headers=_headers(tokens),
        json={"kind": "cleared", "occurred_on": "2026-12-16"},
    )
    assert c2.status_code == 409
    assert "already cleared" in c2.json()["detail"].lower()


def test_invoice_summary_interest_working_with_payment_stretches(
    client: TestClient, db_session: Session
) -> None:
    tokens, biz_id, buyer_id = _setup_biz_buyer(client, "IntWork")
    inv_id = _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id)

    chq = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "cheque",
            "amount": "20000.00",
            "received_on": "2026-12-10",
            "cheque_number": "CHQ-WORK",
        },
    ).json()["id"]
    client.post(
        f"/businesses/{biz_id}/payments/{chq}/events",
        headers=_headers(tokens),
        json={"kind": "deposited", "occurred_on": "2026-12-12"},
    )
    client.post(
        f"/businesses/{biz_id}/payments/{chq}/events",
        headers=_headers(tokens),
        json={"kind": "cleared", "occurred_on": "2026-12-15"},
    )
    alloc = client.post(
        f"/businesses/{biz_id}/payments/{chq}/allocations",
        headers=_headers(tokens),
        json={"invoice_id": inv_id, "amount": "20000.00"},
    )
    assert alloc.status_code == 201

    s = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2026-12-26",
        headers=_headers(tokens),
    )
    assert s.status_code == 200
    data = s.json()
    working = data["interest_working"]
    assert len(working) == 3

    assert working[0]["kind"] == "INTEREST"
    assert working[0]["period_start"] == "2026-12-05"
    assert working[0]["period_end"] == "2026-12-14"
    assert working[0]["interest_bearing_base"] == "100000.00"
    assert working[0]["amount"] == "504.03"

    assert working[1]["kind"] == "PAYMENT"
    assert working[1]["line_date"] == "2026-12-15"
    assert working[1]["amount"] == "20000.00"
    assert working[1]["applied_to_interest"] == "504.03"
    assert working[1]["applied_to_principal"] == "19495.97"

    assert working[2]["kind"] == "INTEREST"
    assert working[2]["period_start"] == "2026-12-15"
    assert working[2]["period_end"] == "2026-12-26"
    assert working[2]["interest_bearing_base"] == "80504.03"
    assert working[2]["amount"] == "486.92"

    stretch_sum = sum(
        Decimal(r["amount"]) for r in working if r["kind"] == "INTEREST"
    )
    assert stretch_sum == Decimal("990.95")
    assert data["balance_due"] == "80990.95"


def test_bug2_api_early_payment_settled_and_no_reminder_draft(
    client: TestClient, db_session: Session
) -> None:
    from app.jobs.handlers import handle_generate_reminders
    from app.models.reminder import Reminder
    from sqlalchemy import select

    tokens, biz_id, buyer_id = _setup_biz_buyer(client, "EarlyPay")
    inv_id = _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id)
    # Delivery 2026-10-20 + 45 days -> appointed_day 2026-12-04, interest_start 2026-12-05

    pmt = client.post(
        f"/businesses/{biz_id}/payments",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "mode": "upi",
            "amount": "100000.00",
            "received_on": "2026-11-20",
            "reference": "EARLY-UPI-1",
        },
    ).json()["id"]
    alloc = client.post(
        f"/businesses/{biz_id}/payments/{pmt}/allocations",
        headers=_headers(tokens),
        json={"invoice_id": inv_id, "amount": "100000.00"},
    )
    assert alloc.status_code == 201

    s = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2026-12-01",
        headers=_headers(tokens),
    )
    assert s.status_code == 200
    assert s.json()["balance_due"] == "0.00"
    assert s.json()["status"] == "SETTLED"

    # Reminder generation on 2026-12-02 (PRE_DUE window) creates NO draft
    res = handle_generate_reminders(
        db_session, {"business_id": biz_id, "day": "2026-12-02"}
    )
    assert res["drafts_created"] == 0
    rems = db_session.execute(
        select(Reminder).where(Reminder.invoice_id == uuid.UUID(inv_id))
    ).scalars().all()
    assert rems == []


def test_bug3_invoice_list_detail_summary_status_and_sql_count(
    client: TestClient, db_session: Session
) -> None:
    from sqlalchemy import event

    tokens, biz_id, buyer_id = _setup_biz_buyer(client, "ListStatusCo")
    h = _headers(tokens)

    # Create 6 invoices covering different statuses
    inv_settled = _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id)
    inv_part = _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id)
    inv_claim = _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id)
    inv_wo = _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id)
    inv_overdue = _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id)
    inv_draft = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=h,
        json={
            "buyer_id": buyer_id,
            "invoice_number": "INV-DRAFT-1",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "10000.00",
            "gst_amount": "0.00",
            "has_written_agreement": False,
        },
    ).json()["id"]

    # Settle inv_settled
    p1 = client.post(
        f"/businesses/{biz_id}/payments",
        headers=h,
        json={
            "buyer_id": buyer_id,
            "mode": "upi",
            "amount": "200000.00",
            "received_on": "2026-11-20",
            "reference": "SETTLE-1",
        },
    ).json()["id"]
    client.post(
        f"/businesses/{biz_id}/payments/{p1}/allocations",
        headers=h,
        json={"invoice_id": inv_settled, "amount": "100000.00"},
    )
    # Part-pay inv_part
    p2 = client.post(
        f"/businesses/{biz_id}/payments",
        headers=h,
        json={
            "buyer_id": buyer_id,
            "mode": "upi",
            "amount": "10000.00",
            "received_on": "2026-11-25",
            "reference": "PART-1",
        },
    ).json()["id"]
    client.post(
        f"/businesses/{biz_id}/payments/{p2}/allocations",
        headers=h,
        json={"invoice_id": inv_part, "amount": "10000.00"},
    )
    # Write off inv_wo
    client.post(
        f"/businesses/{biz_id}/invoices/{inv_wo}/write-off",
        headers=h,
        json={"reason": "Bad debt"},
    )
    # File claim on inv_claim
    cl = client.post(
        f"/businesses/{biz_id}/claims",
        headers=h,
        json={"buyer_id": buyer_id, "invoice_ids": [inv_claim], "as_of": "2026-12-26"},
    ).json()["id"]
    db_session.execute(
        text("UPDATE claims SET status = 'filed' WHERE id = :cid"),
        {"cid": uuid.UUID(cl)},
    )
    db_session.commit()

    # Verify list, detail, and summary match for all 6
    lst = client.get(f"/businesses/{biz_id}/invoices?limit=50", headers=h).json()
    by_id = {it["id"]: it["status"] for it in lst["items"]}
    assert by_id[inv_settled] == "SETTLED"
    assert by_id[inv_part] == "PART_PAID"
    assert by_id[inv_claim] == "CLAIM_FILED"
    assert by_id[inv_wo] == "WRITTEN_OFF"
    assert by_id[inv_overdue] == "OVERDUE"
    assert by_id[inv_draft] == "DRAFT"

    for iid in (inv_settled, inv_part, inv_claim, inv_wo, inv_overdue, inv_draft):
        det = client.get(f"/businesses/{biz_id}/invoices/{iid}", headers=h).json()
        summ = client.get(f"/businesses/{biz_id}/invoices/{iid}/summary", headers=h).json()
        assert det["status"] == by_id[iid]
        assert summ["status"] == by_id[iid]

    # Filter status=SETTLED returns inv_settled
    f_settled = client.get(
        f"/businesses/{biz_id}/invoices?status=SETTLED", headers=h
    ).json()
    assert [it["id"] for it in f_settled["items"]] == [inv_settled]

    # Add more invoices up to 30 and assert constant SQL statement count <= 12
    for _ in range(24):
        _seed_confirmed_invoice_sql(db_session, biz_id, buyer_id)

    sql_count = 0

    def _count_sql(*_a, **_kw):
        nonlocal sql_count
        sql_count += 1

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", _count_sql)
    try:
        r30 = client.get(f"/businesses/{biz_id}/invoices?limit=50", headers=h)
        assert r30.status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", _count_sql)
    assert sql_count <= 12
    assert all("balance_due" in item for item in r30.json()["items"])

    # Pagination page 2 with status=OVERDUE
    p2_res = client.get(
        f"/businesses/{biz_id}/invoices?status=OVERDUE&limit=2&offset=2", headers=h
    ).json()
    assert len(p2_res["items"]) == 2
    assert p2_res["total"] >= 25
