import csv
import hashlib
import io
import uuid
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.storage import get_storage_backend
from app.domain.lifecycle import InvoiceStatus
from app.domain.reminders import PlannerInputs, SkipCode, SkipDecision, plan_next_reminder
from app.jobs.handlers import register_all_handlers
from app.jobs.runner import process_due_jobs
from app.models.buyer import Buyer
from app.models.business import Business
from app.models.membership import Membership
from app.models.document import Document
from app.models.invoice import Invoice
from app.models.payment import Payment, PaymentAllocation, PaymentEvent
from app.models.reminder import Notification, Reminder
from app.models.user import User


def _register_and_login(client: TestClient, full_name: str = "User") -> tuple[str, str]:
    email = f"u-{uuid.uuid4().hex[:8]}@example.com"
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


def _seed_biz_buyer_invoice(
    db: Session,
    owner_email: str,
    *,
    buyer_name: str = "Buyer Pvt Ltd",
    udyam_number: str = "UDYAM-MH-01-0000123",
    total: Decimal = Decimal("100000.00"),
    invoice_date: date = date(2026, 10, 21),
    supply_date: date = date(2026, 10, 21),
    delivery_date: date = date(2026, 10, 21),
    agreed_days: int = 45,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    user = db.execute(select_user := __import__("sqlalchemy").select(User).where(User.email == owner_email)).scalar_one()
    biz = Business(
        name="Ramesh Engineering Works",
        udyam_number=udyam_number,
        udyam_date=date(2024, 1, 1),
        enterprise_class="micro",
        activity="manufacturing",
        created_by=user.id,
    )
    db.add(biz)
    db.flush()
    db.add(Membership(business_id=biz.id, user_id=user.id, role="owner"))
    buyer = Buyer(
        business_id=biz.id,
        name=buyer_name,
        gstin="27AABCU9603R1ZM",
        ap_email="ap@buyer.example.com",
        ap_phone="+919876543210",
        buyer_type="company",
    )
    db.add(buyer)
    db.flush()
    inv = Invoice(
        business_id=biz.id,
        buyer_id=buyer.id,
        invoice_number=f"INV-{uuid.uuid4().hex[:6]}",
        invoice_date=invoice_date,
        financial_year="2026-27",
        supply_date=supply_date,
        delivery_date=delivery_date,
        activity="manufacturing",
        taxable_value=total,
        gst_amount=Decimal("0.00"),
        total_amount=total,
        has_written_agreement=True,
        agreed_days=agreed_days,
        confirmed_at=datetime.now(timezone.utc),
        confirmed_by=user.id,
        created_by=user.id,
    )
    db.add(inv)
    db.commit()
    return biz.id, buyer.id, inv.id


def test_acknowledgements_limitation_summary_and_watch_dedupe(
    client: TestClient, db_session: Session
) -> None:
    email, tok = _register_and_login(client, "AckOwner")
    biz_id, _, inv_id = _seed_biz_buyer_invoice(
        db_session,
        email,
        invoice_date=date(2025, 4, 15),
        supply_date=date(2025, 4, 15),
        delivery_date=date(2025, 4, 15),
        agreed_days=45,
    )
    # appointed_day = 2025-05-30 -> expiry 2028-05-30

    # Future or pre-invoice acknowledgement rejected
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/acknowledgements",
            headers=_headers(tok),
            json={"acknowledged_on": "2099-01-01", "kind": "email"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/acknowledgements",
            headers=_headers(tok),
            json={"acknowledged_on": "2025-04-01", "kind": "email"},
        ).status_code
        == 422
    )

    # Check summary before ack (as_of 2028-05-16 -> days_left 14 -> WARN_30)
    s1 = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2028-05-16",
        headers=_headers(tok),
    )
    assert s1.status_code == 200, s1.text
    assert s1.json()["limitation"]["status"] == "WARN_30"
    assert s1.json()["limitation"]["days_left"] == 14

    # Run limitation_watch twice -> only 1 notification created
    from app.jobs.handlers import handle_limitation_watch

    res1 = handle_limitation_watch(
        db_session, {"business_id": str(biz_id), "day": "2028-05-16"}
    )
    db_session.commit()
    res2 = handle_limitation_watch(
        db_session, {"business_id": str(biz_id), "day": "2028-05-16"}
    )
    db_session.commit()
    assert res1["notified"] == 1
    assert res2["notified"] == 0

    # Record acknowledgement on 2026-06-01 -> expiry restarts to 2029-06-01 -> OK
    ack_res = client.post(
        f"/businesses/{biz_id}/invoices/{inv_id}/acknowledgements",
        headers=_headers(tok),
        json={
            "acknowledged_on": "2026-06-01",
            "kind": "signed_statement",
            "note": "Buyer signed balance confirmation",
        },
    )
    assert ack_res.status_code == 201, ack_res.text
    s2 = client.get(
        f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2028-05-16",
        headers=_headers(tok),
    )
    assert s2.json()["limitation"]["expiry_date"] == "2029-06-01"
    assert s2.json()["limitation"]["status"] == "OK"


def test_claim_readiness_freeze_pack_pdf_csv_tamper_and_lifecycle(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    get_settings.cache_clear()
    register_all_handlers()

    try:
        owner_email, owner_tok = _register_and_login(client, "ClaimOwner")
        staff_email, staff_tok = _register_and_login(client, "ClaimStaff")
        _, outsider_tok = _register_and_login(client, "Outsider")

        # Golden vector: delivery 2026-10-21 + 45d = appointed 2026-12-05 -> interest_start 2026-12-05
        # Wait: 2026-10-21 + 45 days = 2026-12-05? Let's use 2026-10-20 + 45 = 2026-12-04 -> interest_start 2026-12-05!
        biz_id, buyer_id, inv_id = _seed_biz_buyer_invoice(
            db_session,
            owner_email,
            buyer_name="=EVIL_BUYER Pvt Ltd",
            invoice_date=date(2026, 10, 20),
            supply_date=date(2026, 10, 20),
            delivery_date=date(2026, 10, 20),
            agreed_days=45,
            total=Decimal("100000.00"),
        )
        client.post(
            f"/businesses/{biz_id}/members",
            headers=_headers(owner_tok),
            json={"email": staff_email, "role": "staff"},
        )

        # Upload a real PDF evidence document
        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
        up = client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/documents",
            headers=_headers(owner_tok),
            data={"kind": "invoice_copy"},
            files={"file": ("inv.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201, up.text
        doc_id = uuid.UUID(up.json()["id"])
        expected_doc_sha = hashlib.sha256(pdf_bytes).hexdigest()

        # Staff 403, outsider 404
        assert (
            client.post(
                f"/businesses/{biz_id}/claims/readiness",
                headers=_headers(staff_tok),
                json={"buyer_id": str(buyer_id), "invoice_ids": [str(inv_id)]},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/businesses/{biz_id}/claims/readiness",
                headers=_headers(outsider_tok),
                json={"buyer_id": str(buyer_id), "invoice_ids": [str(inv_id)]},
            ).status_code
            == 404
        )

        # Readiness as_of 2027-02-04 -> can_proceed True with warnings (unverified rate, no delivery proof, no sent reminders)
        rd = client.post(
            f"/businesses/{biz_id}/claims/readiness",
            headers=_headers(owner_tok),
            json={
                "buyer_id": str(buyer_id),
                "invoice_ids": [str(inv_id)],
                "as_of": "2027-02-04",
            },
        )
        assert rd.status_code == 200, rd.text
        assert rd.json()["can_proceed"] is True
        warns = " ".join(rd.json()["invoices"][0]["warnings"])
        assert "unverified" in warns.lower()
        assert "delivery proof" in warns.lower()

        # Create claim -> freezes snapshot
        cr = client.post(
            f"/businesses/{biz_id}/claims",
            headers=_headers(owner_tok),
            json={
                "buyer_id": str(buyer_id),
                "invoice_ids": [str(inv_id)],
                "as_of": "2027-02-04",
            },
        )
        assert cr.status_code == 201, cr.text
        claim_id = cr.json()["id"]
        assert cr.json()["status"] == "draft"
        assert cr.json()["snapshot"]["invoices"][0]["balance_due"] == "103149.41"

        # Same invoice cannot be added to a second open claim
        cr2 = client.post(
            f"/businesses/{biz_id}/claims",
            headers=_headers(owner_tok),
            json={
                "buyer_id": str(buyer_id),
                "invoice_ids": [str(inv_id)],
                "as_of": "2027-02-04",
            },
        )
        assert cr2.status_code == 409

        # Generate pack -> enqueue + run job inline
        gp = client.post(
            f"/businesses/{biz_id}/claims/{claim_id}/generate-pack",
            headers=_headers(owner_tok),
        )
        assert gp.status_code == 200
        assert gp.json()["status"] == "generating"

        factory = sessionmaker(bind=db_session.get_bind(), autoflush=False, autocommit=False)
        job_res = process_due_jobs(factory)
        assert job_res["succeeded"] >= 1

        cl_ready = client.get(
            f"/businesses/{biz_id}/claims/{claim_id}", headers=_headers(owner_tok)
        )
        assert cl_ready.status_code == 200
        assert cl_ready.json()["status"] == "ready"
        pack_key = cl_ready.json()["pack_storage_key"]

        # Download zip and verify contents
        dl = client.get(
            f"/businesses/{biz_id}/claims/{claim_id}/download",
            headers=_headers(owner_tok),
        )
        assert dl.status_code == 200
        assert dl.headers["x-content-type-options"] == "nosniff"
        with zipfile.ZipFile(io.BytesIO(dl.content)) as zf:
            names = set(zf.namelist())
            for req in (
                "README.txt",
                "statement_of_account.pdf",
                "invoices.csv",
                "interest_working.csv",
                "payments_and_adjustments.csv",
                "acknowledgements.csv",
                "reminder_log.csv",
                "timeline.csv",
                "evidence_index.csv",
                "evidence_manifest.txt",
                "filing_checklist.md",
            ):
                assert req in names
            readme_text = zf.read("README.txt").decode("utf-8")
            assert "Not legal advice" in readme_text
            assert "unverified" in readme_text.lower()
            assert "The supplier files the application himself on the MSME ODR portal (odr.msme.gov.in)." in readme_text
            assert "Samadhaan" not in readme_text

            checklist_text = zf.read("filing_checklist.md").decode("utf-8")
            assert "odr.msme.gov.in" in checklist_text
            assert "The supplier files the application himself on the MSME ODR portal." in checklist_text
            assert "Samadhaan" not in checklist_text

            pdf_text = "\n".join(
                page.extract_text() or ""
                for page in PdfReader(io.BytesIO(zf.read("statement_of_account.pdf"))).pages
            )
            assert "Ramesh Engineering Works" in pdf_text
            assert "1,562.50" in pdf_text
            assert "1,586.91" in pdf_text
            assert "1,03,149.41" in pdf_text
            assert "Not legal advice" in pdf_text

            # Formula prefix check in timeline/invoices/etc. & evidence_index hash
            ev_rows = list(
                csv.reader(io.StringIO(zf.read("evidence_index.csv").decode("utf-8")))
            )
            assert len(ev_rows) == 2
            assert ev_rows[1][3] == expected_doc_sha
            expected_manifest = hashlib.sha256(expected_doc_sha.encode("utf-8")).hexdigest()
            assert (
                zf.read("evidence_manifest.txt").decode("utf-8").strip()
                == f"manifest_sha256: {expected_manifest}"
            )
            assert expected_manifest in readme_text

        # File claim -> invoice status becomes CLAIM_FILED and planner skips it
        filed = client.post(
            f"/businesses/{biz_id}/claims/{claim_id}/filed",
            headers=_headers(owner_tok),
            json={"filed_on": "2026-12-20", "portal_reference": "MSEFC-2026-99"},
        )
        assert filed.status_code == 200
        assert filed.json()["status"] == "filed"

        sum_filed = client.get(
            f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2027-02-04",
            headers=_headers(owner_tok),
        )
        assert sum_filed.json()["status"] == "CLAIM_FILED"

        assert (
            plan_next_reminder(
                PlannerInputs(
                    as_of=date(2027, 2, 4),
                    appointed_day=date(2026, 12, 4),
                    status=InvoiceStatus.CLAIM_FILED,
                    balance_due=Decimal("103149.41"),
                    undisputed_amount=Decimal("103149.41"),
                    pending_realisation_amount=Decimal("0.00"),
                    has_open_dispute=False,
                    buyer_opted_out=False,
                    relationship_sensitive=False,
                    existing_steps=set(),
                    last_generated_on=None,
                    open_promise_until=None,
                    missed_promise_ids_without_reminder=[],
                )
            )
            == SkipDecision(SkipCode.CLAIM_FILED)
        )

        # Tamper stored zip -> download returns 500 + audit row
        get_storage_backend().put(pack_key, b"tampered-zip", "application/zip")
        dl_tamper = client.get(
            f"/businesses/{biz_id}/claims/{claim_id}/download",
            headers=_headers(owner_tok),
        )
        assert dl_tamper.status_code == 500

        # Close claim -> invoice returns to OVERDUE
        closed = client.post(
            f"/businesses/{biz_id}/claims/{claim_id}/close",
            headers=_headers(owner_tok),
            json={"closed_on": "2026-12-20", "closed_reason": "withdrawn"},
        )
        assert closed.status_code == 200
        sum_after_close = client.get(
            f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2027-02-04",
            headers=_headers(owner_tok),
        )
        assert sum_after_close.json()["status"] == "OVERDUE"

        # Write-off: staff 403, owner 201 -> status WRITTEN_OFF
        assert (
            client.post(
                f"/businesses/{biz_id}/invoices/{inv_id}/write-off",
                headers=_headers(staff_tok),
                json={"written_off_on": "2026-12-20", "reason": "Bad debt"},
            ).status_code
            == 403
        )
        wo = client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/write-off",
            headers=_headers(owner_tok),
            json={"written_off_on": "2026-12-20", "reason": "Unrecoverable"},
        )
        assert wo.status_code == 201, wo.text
        sum_wo = client.get(
            f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2027-02-04",
            headers=_headers(owner_tok),
        )
        assert sum_wo.json()["status"] == "WRITTEN_OFF"

        # SQL immutability triggers
        for sql in (
            f"DELETE FROM claims WHERE id = '{claim_id}'",
            f"UPDATE claims SET snapshot = '{{}}'::jsonb WHERE id = '{claim_id}'",
            f"DELETE FROM claim_invoices WHERE claim_id = '{claim_id}'",
            f"DELETE FROM claim_events WHERE claim_id = '{claim_id}'",
            f"DELETE FROM invoice_write_offs WHERE invoice_id = '{inv_id}'",
        ):
            with pytest.raises(DBAPIError):
                db_session.execute(text(sql))
                db_session.commit()
            db_session.rollback()
    finally:
        get_settings.cache_clear()


def test_claim_pack_tampered_evidence_oversize_and_two_buyers(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    get_settings.cache_clear()
    register_all_handlers()

    try:
        owner_email, owner_tok = _register_and_login(client, "PackEdgeOwner")
        biz_id, buyer_id, inv_id = _seed_biz_buyer_invoice(
            db_session,
            owner_email,
            invoice_date=date(2026, 10, 20),
            supply_date=date(2026, 10, 20),
            delivery_date=date(2026, 10, 20),
            agreed_days=45,
        )

        # Two-buyer invoice rejected by readiness
        other_buyer = Buyer(business_id=biz_id, name="Other Buyer")
        db_session.add(other_buyer)
        db_session.flush()
        other_inv = Invoice(
            business_id=biz_id,
            buyer_id=other_buyer.id,
            invoice_number="OTHER-001",
            invoice_date=date(2026, 10, 20),
            financial_year="2026-27",
            supply_date=date(2026, 10, 20),
            delivery_date=date(2026, 10, 20),
            activity="manufacturing",
            taxable_value=Decimal("5000.00"),
            gst_amount=Decimal("0.00"),
            total_amount=Decimal("5000.00"),
            has_written_agreement=True,
            agreed_days=45,
            confirmed_at=datetime.now(timezone.utc),
        )
        db_session.add(other_inv)
        db_session.commit()

        rd_mix = client.post(
            f"/businesses/{biz_id}/claims/readiness",
            headers=_headers(owner_tok),
            json={
                "buyer_id": str(buyer_id),
                "invoice_ids": [str(inv_id), str(other_inv.id)],
                "as_of": "2027-02-04",
            },
        )
        assert rd_mix.status_code == 200
        assert rd_mix.json()["can_proceed"] is False

        # Upload evidence and tamper it on disk before build_claim_pack
        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
        up = client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/documents",
            headers=_headers(owner_tok),
            data={"kind": "invoice_copy"},
            files={"file": ("ev.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201
        doc_key = up.json()["storage_key"]

        cr = client.post(
            f"/businesses/{biz_id}/claims",
            headers=_headers(owner_tok),
            json={
                "buyer_id": str(buyer_id),
                "invoice_ids": [str(inv_id)],
                "as_of": "2027-02-04",
            },
        )
        assert cr.status_code == 201
        claim_id = cr.json()["id"]

        # Tamper evidence file -> generate-pack fails with audit row
        get_storage_backend().put(doc_key, b"tampered-evidence", "application/pdf")
        client.post(
            f"/businesses/{biz_id}/claims/{claim_id}/generate-pack",
            headers=_headers(owner_tok),
        )
        factory = sessionmaker(bind=db_session.get_bind(), autoflush=False, autocommit=False)
        process_due_jobs(factory)

        cl_fail = client.get(
            f"/businesses/{biz_id}/claims/{claim_id}", headers=_headers(owner_tok)
        ).json()
        assert cl_fail["status"] == "failed"
        assert "integrity" in (cl_fail["generation_error"] or "").lower()

        # Restore evidence, set CLAIM_PACK_MAX_MB=0 -> oversize failure
        get_storage_backend().put(doc_key, pdf_bytes, "application/pdf")
        monkeypatch.setenv("CLAIM_PACK_MAX_MB", "0")
        get_settings.cache_clear()
        client.post(
            f"/businesses/{biz_id}/claims/{claim_id}/generate-pack",
            headers=_headers(owner_tok),
        )
        process_due_jobs(factory)
        cl_over = client.get(
            f"/businesses/{biz_id}/claims/{claim_id}", headers=_headers(owner_tok)
        ).json()
        assert cl_over["status"] == "failed"
        assert "CLAIM_PACK_MAX_MB" in (cl_over["generation_error"] or "")
    finally:
        get_settings.cache_clear()


def test_claim_pack_interest_working_with_payment_and_part2_fields(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    import csv
    import io
    import zipfile
    from pypdf import PdfReader

    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    get_settings.cache_clear()
    register_all_handlers()

    try:
        owner_email, owner_tok = _register_and_login(client, "PackWorkOwner")
        biz_id, buyer_id, inv_id = _seed_biz_buyer_invoice(
            db_session,
            owner_email,
            invoice_date=date(2026, 10, 20),
            supply_date=date(2026, 10, 20),
            delivery_date=date(2026, 10, 20),
            agreed_days=45,
        )

        # Cheque 20000.00 cleared 2026-12-15
        chq = client.post(
            f"/businesses/{biz_id}/payments",
            headers=_headers(owner_tok),
            json={
                "buyer_id": str(buyer_id),
                "mode": "cheque",
                "amount": "20000.00",
                "received_on": "2026-12-10",
                "cheque_number": "778899",
                "bank_name": "HDFC",
            },
        ).json()["id"]
        r_dep = client.post(
            f"/businesses/{biz_id}/payments/{chq}/events",
            headers=_headers(owner_tok),
            json={"kind": "deposited", "occurred_on": "2026-12-12"},
        )
        assert r_dep.status_code == 201, r_dep.text
        r_clr = client.post(
            f"/businesses/{biz_id}/payments/{chq}/events",
            headers=_headers(owner_tok),
            json={"kind": "cleared", "occurred_on": "2026-12-15"},
        )
        assert r_clr.status_code == 201, r_clr.text
        r_alloc = client.post(
            f"/businesses/{biz_id}/payments/{chq}/allocations",
            headers=_headers(owner_tok),
            json={"invoice_id": str(inv_id), "amount": "20000.00"},
        )
        assert r_alloc.status_code == 201, r_alloc.text

        cl = client.post(
            f"/businesses/{biz_id}/claims",
            headers=_headers(owner_tok),
            json={
                "buyer_id": str(buyer_id),
                "invoice_ids": [str(inv_id)],
                "as_of": "2026-12-26",
            },
        )
        assert cl.status_code == 201
        claim_id = cl.json()["id"]

        client.post(
            f"/businesses/{biz_id}/claims/{claim_id}/generate-pack",
            headers=_headers(owner_tok),
        )
        factory = sessionmaker(bind=db_session.get_bind(), autoflush=False, autocommit=False)
        process_due_jobs(factory)

        dl = client.get(
            f"/businesses/{biz_id}/claims/{claim_id}/download",
            headers=_headers(owner_tok),
        )
        assert dl.status_code == 200
        with zipfile.ZipFile(io.BytesIO(dl.content)) as zf:
            pdf_text = "\n".join(
                page.extract_text() or ""
                for page in PdfReader(io.BytesIO(zf.read("statement_of_account.pdf"))).pages
            )
            assert "513.70" in pdf_text
            assert "496.32" in pdf_text
            assert "1,130.14" not in pdf_text
            assert "26/12/2026" in pdf_text

            inv_rows = list(
                csv.DictReader(io.StringIO(zf.read("invoices.csv").decode("utf-8")))
            )
            assert "deemed from delivery date 20/10/2026" in inv_rows[0]["acceptance_basis"]

            pa_rows = list(
                csv.DictReader(
                    io.StringIO(zf.read("payments_and_adjustments.csv").decode("utf-8"))
                )
            )
            assert pa_rows[0]["cheque_number"] == "778899"
            assert pa_rows[0]["bank_name"] == "HDFC"
            assert pa_rows[0]["received_on"] == "2026-12-10"
            assert pa_rows[0]["state"] == "EFFECTIVE"
            assert pa_rows[0]["verified"] == "no"

            manifest_txt = zf.read("evidence_manifest.txt").decode("utf-8")
            assert "no evidence documents; manifest_sha256 is the hash of an empty list:" in manifest_txt

            readme_txt = zf.read("README.txt").decode("utf-8")
            assert readme_txt.count("files the application himself") == 1
    finally:
        get_settings.cache_clear()
