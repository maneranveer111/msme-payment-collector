import uuid

from fastapi.testclient import TestClient


def _headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _setup_biz(client: TestClient, name: str = "Dispute & Import Works"):
    email = f"di-{uuid.uuid4().hex[:8]}@example.com"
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
        json={"name": "ABC Industries", "gstin": "24ABCDE1234F1Z5"},
    ).json()["id"]
    return tokens, biz_id, buyer_id


def _create_confirmed_invoice(
    client: TestClient,
    tokens: dict,
    biz_id: str,
    buyer_id: str,
    total: str = "10000.00",
    supply_date: str = "2026-08-01",
) -> str:
    inv = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "invoice_number": f"INV-{uuid.uuid4().hex[:6]}",
            "invoice_date": supply_date,
            "supply_date": supply_date,
            "activity": "manufacturing",
            "taxable_value": total,
        },
    ).json()
    conf = client.post(
        f"/businesses/{biz_id}/invoices/{inv['id']}/confirm",
        headers=_headers(tokens),
    )
    assert conf.status_code == 200
    return inv["id"]


def test_dispute_create_sum_limit_patch_and_resolve_roles(client: TestClient) -> None:
    tokens, biz_id, buyer_id = _setup_biz(client, "Dispute Biz")
    inv_id = _create_confirmed_invoice(client, tokens, biz_id, buyer_id, total="1000.00")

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

    d1 = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/disputes",
        headers=_headers(staff_tokens),
        json={"opened_on": "2026-08-10", "disputed_amount": "600.00", "reason": "Shortage"},
    )
    assert d1.status_code == 201
    d1_id = d1.json()["id"]

    # Sum limit > 1000.00 -> 409
    d2_over = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/disputes",
        headers=_headers(tokens),
        json={"opened_on": "2026-08-11", "disputed_amount": "500.00", "reason": "Quality"},
    )
    assert d2_over.status_code == 409

    # Summary reflects open dispute
    summary = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2026-09-01",
        headers=_headers(tokens),
    ).json()
    assert summary["status"] == "DISPUTED"
    assert summary["open_disputed_amount"] == "600.00"
    assert summary["undisputed_amount"] == "400.00"
    assert summary["reminders_paused_for_disputed_amount"] is True

    # Patch while open
    patched = client.patch(
        f"/businesses/{biz_id}/invoices/{inv_id}/disputes/{d1_id}",
        headers=_headers(staff_tokens),
        json={"disputed_amount": "500.00", "reason": "Revised shortage"},
    )
    assert patched.status_code == 200
    assert patched.json()["disputed_amount"] == "500.00"

    # Staff cannot resolve (403); owner resolves -> patch after resolve fails (409)
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/disputes/{d1_id}/resolve",
            headers=_headers(staff_tokens),
            json={"resolution": "settled", "resolved_on": "2026-08-15", "note": "Paid"},
        ).status_code
        == 403
    )
    resolved = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/disputes/{d1_id}/resolve",
        headers=_headers(tokens),
        json={"resolution": "settled", "resolved_on": "2026-08-15", "note": "Settled"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    assert (
        client.patch(
            f"/businesses/{biz_id}/invoices/{inv_id}/disputes/{d1_id}",
            headers=_headers(tokens),
            json={"reason": "Too late"},
        ).status_code
        == 409
    )


def test_dispute_auto_created_and_withdrawn_by_objection_events(
    client: TestClient,
) -> None:
    tokens, biz_id, buyer_id = _setup_biz(client, "Auto Dispute Biz")
    inv_id = _create_confirmed_invoice(
        client, tokens, biz_id, buyer_id, total="2500.00", supply_date="2026-08-01"
    )

    ev = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-events",
        headers=_headers(tokens),
        json={"kind": "objection_raised", "occurred_on": "2026-08-05", "note": "Damaged"},
    )
    assert ev.status_code == 201

    disputes = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/disputes",
        headers=_headers(tokens),
    ).json()
    assert len(disputes) == 1
    assert disputes[0]["status"] == "open"
    assert disputes[0]["source"] == "buyer_objection"
    assert disputes[0]["disputed_amount"] == "2500.00"
    assert disputes[0]["acceptance_event_id"] == ev.json()["id"]

    rem = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/acceptance-events",
        headers=_headers(tokens),
        json={"kind": "objection_removed", "occurred_on": "2026-08-10", "note": "Fixed"},
    )
    assert rem.status_code == 201

    disputes_after = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/disputes",
        headers=_headers(tokens),
    ).json()
    assert disputes_after[0]["status"] == "resolved"
    assert disputes_after[0]["resolution"] == "withdrawn"


def test_disputes_tenant_isolation(client: TestClient) -> None:
    owner_a, biz_a, buyer_a = _setup_biz(client, "Disp A")
    owner_b, _, _ = _setup_biz(client, "Disp B")
    inv_a = _create_confirmed_invoice(client, owner_a, biz_a, buyer_a)

    assert (
        client.get(
            f"/businesses/{biz_a}/invoices/{inv_a}/disputes",
            headers=_headers(owner_b),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/businesses/{biz_a}/invoices/{inv_a}/disputes",
            headers=_headers(owner_b),
            json={"opened_on": "2026-08-10", "disputed_amount": "100.00", "reason": "No"},
        ).status_code
        == 404
    )


def test_csv_import_template_dry_run_commit_and_validation(client: TestClient) -> None:
    tokens, biz_id, _ = _setup_biz(client, "CSV Biz")
    owner_b, _, _ = _setup_biz(client, "CSV Biz B")

    tmpl = client.get(
        f"/businesses/{biz_id}/invoices/import-template",
        headers=_headers(tokens),
    )
    assert tmpl.status_code == 200
    assert "invoice_number,invoice_date,buyer_gstin" in tmpl.text

    # Tenant isolation on import endpoints
    assert (
        client.get(
            f"/businesses/{biz_id}/invoices/import-template",
            headers=_headers(owner_b),
        ).status_code
        == 404
    )

    # Bad CSV: unknown buyer + formula cell + duplicate in file -> dry_run reports errors, writes 0
    bad_csv = (
        "invoice_number,invoice_date,buyer_gstin,buyer_name,supply_date,delivery_date,"
        "contract_date,po_number,po_date,activity,taxable_value,gst_amount,total_amount,"
        "has_written_agreement,agreed_days,notes\n"
        "INV-101,01/08/2026,24ABCDE1234F1Z5,ABC Industries,01/08/2026,,,PO-1,,manufacturing,"
        "\"2,00,000.50\",0.00,\"2,00,000.50\",yes,45,OK\n"
        "INV-101,2026-08-02,,Unknown Buyer,2026-08-02,,,,,manufacturing,1000.00,0.00,1000.00,no,,=CMD()\n"
    ).encode("utf-8")

    dry = client.post(
        f"/businesses/{biz_id}/invoices/import?dry_run=true",
        headers=_headers(tokens),
        files={"file": ("bad.csv", bad_csv, "text/csv")},
    )
    assert dry.status_code == 200, dry.text
    dry_data = dry.json()
    assert dry_data["error_rows"] >= 1
    assert dry_data["imported_count"] == 0
    assert (
        client.get(f"/businesses/{biz_id}/invoices", headers=_headers(tokens)).json()["total"]
        == 0
    )

    # Also test dry_run=false with errors writes nothing
    bad_commit = client.post(
        f"/businesses/{biz_id}/invoices/import?dry_run=false",
        headers=_headers(tokens),
        files={"file": ("bad.csv", bad_csv, "text/csv")},
    )
    assert bad_commit.status_code == 422
    assert (
        client.get(f"/businesses/{biz_id}/invoices", headers=_headers(tokens)).json()["total"]
        == 0
    )

    # Clean CSV with UTF-8 BOM, DD/MM/YYYY, Indian grouping
    good_csv = (
        "\ufeffinvoice_number,invoice_date,buyer_gstin,buyer_name,supply_date,delivery_date,"
        "contract_date,po_number,po_date,activity,taxable_value,gst_amount,total_amount,"
        "has_written_agreement,agreed_days,notes\n"
        "INV-CSV-1,01/08/2026,24ABCDE1234F1Z5,,01/08/2026,,,PO-1,,manufacturing,"
        "\"2,00,000.50\",0.00,\"2,00,000.50\",yes,45,Clean row\n"
    ).encode("utf-8")

    imp = client.post(
        f"/businesses/{biz_id}/invoices/import?dry_run=false",
        headers=_headers(tokens),
        files={"file": ("good.csv", good_csv, "text/csv")},
    )
    assert imp.status_code == 200, imp.text
    assert imp.json()["imported_count"] == 1

    invs = client.get(f"/businesses/{biz_id}/invoices", headers=_headers(tokens)).json()
    assert invs["total"] == 1
    assert invs["items"][0]["status"] == "DRAFT"
    assert invs["items"][0]["total_amount"] == "200000.50"

    # Re-importing same file -> 409
    dup_file = client.post(
        f"/businesses/{biz_id}/invoices/import?dry_run=false",
        headers=_headers(tokens),
        files={"file": ("good.csv", good_csv, "text/csv")},
    )
    assert dup_file.status_code == 409

    # More than 500 rows -> 422; > 1 MB -> 413
    header = "invoice_number,invoice_date,buyer_gstin,buyer_name,supply_date,delivery_date,contract_date,po_number,po_date,activity,taxable_value,gst_amount,total_amount,has_written_agreement,agreed_days,notes\n"
    many_rows = (
        header
        + "".join(
            f"INV-R-{i},2026-08-01,24ABCDE1234F1Z5,,2026-08-01,,,,,manufacturing,100.00,0.00,100.00,no,,\n"
            for i in range(501)
        )
    ).encode("utf-8")
    too_many = client.post(
        f"/businesses/{biz_id}/invoices/import?dry_run=true",
        headers=_headers(tokens),
        files={"file": ("501.csv", many_rows, "text/csv")},
    )
    assert too_many.status_code == 422

    too_big = b"a" * (1024 * 1024 + 5)
    oversize = client.post(
        f"/businesses/{biz_id}/invoices/import?dry_run=true",
        headers=_headers(tokens),
        files={"file": ("big.csv", too_big, "text/csv")},
    )
    assert oversize.status_code == 413
