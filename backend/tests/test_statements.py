import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.storage import LocalStorage, get_storage_backend

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "statements"


def _headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _setup_biz_buyer(client: TestClient, name: str = "Stmt Works"):
    email = f"stmt-{uuid.uuid4().hex[:8]}@example.com"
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
    acc_id = client.post(
        f"/businesses/{biz_id}/bank-accounts",
        headers=_headers(tokens),
        json={"label": "Main Current", "bank_name": "HDFC", "account_last4": "1234"},
    ).json()["id"]
    return tokens, biz_id, buyer_id, acc_id


def _seed_confirmed_invoice_sql(
    db: Session,
    biz_id: str,
    buyer_id: str,
    *,
    invoice_date: date = date(2026, 10, 20),
    total: str = "100000.00",
) -> str:
    inv_id = uuid.uuid4()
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
                :total, 0.00, :total,
                true, 45, :now
            )
            """
        ),
        {
            "id": inv_id,
            "bid": uuid.UUID(biz_id),
            "buyer_id": uuid.UUID(buyer_id),
            "num": f"INV-{uuid.uuid4().hex[:6]}",
            "inv_dt": invoice_date,
            "fy": fy,
            "sup_dt": invoice_date,
            "total": total,
            "now": datetime.now(timezone.utc),
        },
    )
    db.commit()
    return str(inv_id)


def test_bank_account_validation_and_statement_roles(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_storage_backend.cache_clear()
    try:
        owner, biz_id, _, acc_id = _setup_biz_buyer(client, "Role Stmt")

        # Reject full account number (>4 chars)
        bad_acc = client.post(
            f"/businesses/{biz_id}/bank-accounts",
            headers=_headers(owner),
            json={"label": "Full", "account_last4": "1234567890"},
        )
        assert bad_acc.status_code == 422

        # Add staff -> 403 on all statement endpoints
        staff_email = f"st-{uuid.uuid4().hex[:6]}@example.com"
        client.post(
            "/auth/register",
            json={"email": staff_email, "password": "StrongPass123!", "full_name": "Staff"},
        )
        staff = client.post(
            "/auth/login", json={"email": staff_email, "password": "StrongPass123!"}
        ).json()
        client.post(
            f"/businesses/{biz_id}/members",
            headers=_headers(owner),
            json={"email": staff_email, "role": "staff"},
        )

        assert (
            client.get(
                f"/businesses/{biz_id}/bank-accounts", headers=_headers(staff)
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/businesses/{biz_id}/statements", headers=_headers(staff)
            ).status_code
            == 403
        )

        csv_bytes = (_FIXTURES / "style_b_amount_drcr.csv").read_bytes()
        assert (
            client.post(
                f"/businesses/{biz_id}/statements/preview",
                headers=_headers(staff),
                files={"file": ("s.csv", csv_bytes, "text/csv")},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/businesses/{biz_id}/statements/import",
                headers=_headers(staff),
                data={"bank_account_id": acc_id},
                files={"file": ("s.csv", csv_bytes, "text/csv")},
            ).status_code
            == 403
        )
    finally:
        monkeypatch.delenv("STORAGE_LOCAL_DIR", raising=False)
        get_settings.cache_clear()
        get_storage_backend.cache_clear()


def test_statement_preview_three_styles_duplicates_and_limits(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    monkeypatch.setenv("STATEMENT_MAX_MB", "1")
    monkeypatch.setenv("STATEMENT_MAX_ROWS", "10")
    get_settings.cache_clear()
    get_storage_backend.cache_clear()
    try:
        tokens, biz_id, _, acc_id = _setup_biz_buyer(client, "Import Styles")

        # Preview writes nothing
        b_bytes = (_FIXTURES / "style_b_amount_drcr.csv").read_bytes()
        prev = client.post(
            f"/businesses/{biz_id}/statements/preview",
            headers=_headers(tokens),
            files={"file": ("b.csv", b_bytes, "text/csv")},
        )
        assert prev.status_code == 200
        assert prev.json()["rows_total"] == 3
        assert (
            client.get(f"/businesses/{biz_id}/statements", headers=_headers(tokens)).json()
            == []
        )

        # Import style A, B, C
        for fname in (
            "style_a_debit_credit.csv",
            "style_b_amount_drcr.csv",
            "style_c_signed.csv",
        ):
            raw = (_FIXTURES / fname).read_bytes()
            imp = client.post(
                f"/businesses/{biz_id}/statements/import",
                headers=_headers(tokens),
                data={"bank_account_id": acc_id},
                files={"file": (fname, raw, "text/csv")},
            )
            assert imp.status_code == 201, imp.text

        # Same file twice -> 409
        dup = client.post(
            f"/businesses/{biz_id}/statements/import",
            headers=_headers(tokens),
            data={"bank_account_id": acc_id},
            files={"file": ("b.csv", b_bytes, "text/csv")},
        )
        assert dup.status_code == 409

        # Overlapping file with 1 overlapping row + 1 new row
        overlap_csv = (
            "Date,Description,Amount,Dr/Cr,Closing Balance\n"
            "2026-12-05,IMPS-9876543210AB-ABC Industries,₹ 20000.00,Cr,120000.00\n"
            "2026-12-28,New Credit Row,500.00,Cr,120500.00\n"
        ).encode("utf-8")
        ov = client.post(
            f"/businesses/{biz_id}/statements/import",
            headers=_headers(tokens),
            data={"bank_account_id": acc_id},
            files={"file": ("overlap.csv", overlap_csv, "text/csv")},
        )
        assert ov.status_code == 201
        assert ov.json()["rows_duplicate"] == 1
        assert ov.json()["rows_new"] == 1

        # Oversize -> 413; > STATEMENT_MAX_ROWS -> 422
        too_big = b"x" * (1024 * 1024 + 10)
        assert (
            client.post(
                f"/businesses/{biz_id}/statements/import",
                headers=_headers(tokens),
                data={"bank_account_id": acc_id},
                files={"file": ("big.csv", too_big, "text/csv")},
            ).status_code
            == 413
        )
        many_rows = (
            "Date,Narration,Credit,Debit\n"
            + "".join(f"01/12/2026,Row {i},{i}.00,\n" for i in range(1, 15))
        ).encode("utf-8")
        assert (
            client.post(
                f"/businesses/{biz_id}/statements/import",
                headers=_headers(tokens),
                data={"bank_account_id": acc_id},
                files={"file": ("many.csv", many_rows, "text/csv")},
            ).status_code
            == 422
        )
    finally:
        for k in ("STORAGE_LOCAL_DIR", "STATEMENT_MAX_MB", "STATEMENT_MAX_ROWS"):
            monkeypatch.delenv(k, raising=False)
        get_settings.cache_clear()
        get_storage_backend.cache_clear()


def test_matching_cheque_auto_clear_postdated_ambiguous_and_summary(
    client: TestClient, db_session: Session, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_storage_backend.cache_clear()
    try:
        tokens, biz_id, buyer_id, acc_id = _setup_biz_buyer(client, "Match Biz")
        _, biz_b, _, _ = _setup_biz_buyer(client, "Other Match Biz")
        inv_id = _seed_confirmed_invoice_sql(
            db_session, biz_id, buyer_id, invoice_date=date(2026, 10, 20), total="100000.00"
        )

        # Create RECEIVED cheque (20000.00) allocated to inv_id? Wait: cheque isn't effective until cleared,
        # so we match it first, which auto-deposits & clears on 2026-12-20, then allocate to inv_id!
        chq_id = client.post(
            f"/businesses/{biz_id}/payments",
            headers=_headers(tokens),
            json={
                "buyer_id": buyer_id,
                "mode": "cheque",
                "amount": "20000.00",
                "received_on": "2026-12-10",
                "cheque_number": "777888",
                "cheque_date": "2026-12-15",
            },
        ).json()["id"]

        # Two identical UPI payments (10000.00) -> ambiguous suggestion
        u1 = client.post(
            f"/businesses/{biz_id}/payments",
            headers=_headers(tokens),
            json={
                "buyer_id": buyer_id,
                "mode": "upi",
                "amount": "10000.00",
                "received_on": "2026-12-21",
                "reference": "123456789012",
            },
        ).json()["id"]
        u2 = client.post(
            f"/businesses/{biz_id}/payments",
            headers=_headers(tokens),
            json={
                "buyer_id": buyer_id,
                "mode": "upi",
                "amount": "10000.00",
                "received_on": "2026-12-21",
                "reference": "123456789012",
            },
        ).json()["id"]

        # Post-dated cheque (cheque_date 2026-12-25 > txn_date 2026-12-20) -> 409 on match
        postdated_chq = client.post(
            f"/businesses/{biz_id}/payments",
            headers=_headers(tokens),
            json={
                "buyer_id": buyer_id,
                "mode": "cheque",
                "amount": "5000.00",
                "received_on": "2026-12-10",
                "cheque_number": "999000",
                "cheque_date": "2026-12-25",
            },
        ).json()["id"]

        stmt_csv = (
            "Date,Narration,Credit,Debit\n"
            "20/12/2026,CHQ 777888 ABC Industries,20000.00,\n"
            "21/12/2026,UPI/123456789012/ABC Industries,10000.00,\n"
            "20/12/2026,CHQ 999000 Postdated,5000.00,\n"
        ).encode("utf-8")
        up = client.post(
            f"/businesses/{biz_id}/statements/import",
            headers=_headers(tokens),
            data={"bank_account_id": acc_id},
            files={"file": ("m.csv", stmt_csv, "text/csv")},
        ).json()

        rows_resp = client.get(
            f"/businesses/{biz_id}/statements/{up['id']}/rows",
            headers=_headers(tokens),
        ).json()
        r_chq, r_upi, r_post = rows_resp["items"]

        assert r_chq["suggestions"][0]["payment_id"] == chq_id
        assert r_upi["suggestions"][0]["ambiguous"] is True

        # Post-dated cheque match -> 409
        assert (
            client.post(
                f"/businesses/{biz_id}/statement-rows/{r_post['id']}/match",
                headers=_headers(tokens),
                json={"payment_id": postdated_chq},
            ).status_code
            == 409
        )

        # Amount mismatch -> 409
        assert (
            client.post(
                f"/businesses/{biz_id}/statement-rows/{r_chq['id']}/match",
                headers=_headers(tokens),
                json={"payment_id": u1},
            ).status_code
            == 409
        )

        # Match cheque -> auto-deposits, clears on 2026-12-20, verifies
        m_chq = client.post(
            f"/businesses/{biz_id}/statement-rows/{r_chq['id']}/match",
            headers=_headers(tokens),
            json={"payment_id": chq_id},
        )
        assert m_chq.status_code == 201

        # Row cannot be matched twice; payment cannot be matched twice
        assert (
            client.post(
                f"/businesses/{biz_id}/statement-rows/{r_chq['id']}/match",
                headers=_headers(tokens),
                json={"payment_id": chq_id},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/businesses/{biz_id}/statement-rows/{r_upi['id']}/match",
                headers=_headers(tokens),
                json={"payment_id": u1},
            ).status_code
            == 201
        )
        # u1 cannot be matched to another row
        assert (
            client.post(
                f"/businesses/{biz_id}/statement-rows/{r_post['id']}/match",
                headers=_headers(tokens),
                json={"payment_id": u1},
            ).status_code
            == 409
        )

        # Allocate cleared+verified cheque to invoice -> L2 balance & verified_paid_total=20000.00
        assert (
            client.post(
                f"/businesses/{biz_id}/payments/{chq_id}/allocations",
                headers=_headers(tokens),
                json={"invoice_id": inv_id, "amount": "20000.00"},
            ).status_code
            == 201
        )
        summary = client.get(
            f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2027-02-04",
            headers=_headers(tokens),
        ).json()
        assert summary["balance_due"] == "82679.30"
        assert summary["verified_paid_total"] == "20000.00"
        assert summary["unverified_paid_total"] == "0.00"

        # Cannot match against another business's payment (404)
        other_pmt = client.post(
            f"/businesses/{biz_id}/payments",
            headers=_headers(tokens),
            json={
                "buyer_id": buyer_id,
                "mode": "upi",
                "amount": "5000.00",
                "received_on": "2026-12-20",
            },
        ).json()["id"]
        # Use u2 (same business) vs other_biz -> 404
        tokens_b, _, _, _ = _setup_biz_buyer(client, "Other B")
        assert (
            client.post(
                f"/businesses/{biz_b}/statement-rows/{r_post['id']}/match",
                headers=_headers(tokens_b),
                json={"payment_id": other_pmt},
            ).status_code
            == 404
        )
    finally:
        monkeypatch.delenv("STORAGE_LOCAL_DIR", raising=False)
        get_settings.cache_clear()
        get_storage_backend.cache_clear()


def test_create_payment_ignore_purge_redact_triggers_and_tenant_isolation(
    client: TestClient, db_session: Session, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_storage_backend.cache_clear()
    try:
        tokens, biz_id, buyer_id, acc_id = _setup_biz_buyer(client, "Privacy Biz")
        tokens_b, _, _, _ = _setup_biz_buyer(client, "Other Privacy Biz")
        inv_id = _seed_confirmed_invoice_sql(
            db_session, biz_id, buyer_id, invoice_date=date(2026, 10, 20), total="5000.00"
        )

        stmt_csv = (
            "Date,Narration,Credit,Debit\n"
            "05/12/2026,UPI/111222333444/Secret Personal Note,2000.00,\n"
            "06/12/2026,Personal Grocery Spend,,500.00\n"
            "07/12/2026,Another Unmatched Credit,300.00,\n"
        ).encode("utf-8")
        up = client.post(
            f"/businesses/{biz_id}/statements/import",
            headers=_headers(tokens),
            data={"bank_account_id": acc_id},
            files={"file": ("priv.csv", stmt_csv, "text/csv")},
        ).json()
        upload_id = up["id"]
        doc_id = up["document_id"]

        rows = client.get(
            f"/businesses/{biz_id}/statements/{upload_id}/rows",
            headers=_headers(tokens),
        ).json()["items"]
        r_cred, r_deb, r_ign = rows

        # Debit row cannot create payment
        assert (
            client.post(
                f"/businesses/{biz_id}/statement-rows/{r_deb['id']}/create-payment",
                headers=_headers(tokens),
                json={"buyer_id": buyer_id, "allocate": "auto"},
            ).status_code
            == 409
        )
        # Unknown buyer -> 404
        assert (
            client.post(
                f"/businesses/{biz_id}/statement-rows/{r_cred['id']}/create-payment",
                headers=_headers(tokens),
                json={"buyer_id": str(uuid.uuid4()), "allocate": "none"},
            ).status_code
            == 404
        )

        # create-payment with allocate=auto -> verified payment & invoice balance drops
        cp = client.post(
            f"/businesses/{biz_id}/statement-rows/{r_cred['id']}/create-payment",
            headers=_headers(tokens),
            json={"buyer_id": buyer_id, "allocate": "auto"},
        )
        assert cp.status_code == 201
        summary = client.get(
            f"/businesses/{biz_id}/invoices/{inv_id}/summary?as_of=2027-01-04",
            headers=_headers(tokens),
        ).json()
        assert summary["verified_paid_total"] == "2000.00"
        assert summary["balance_due"] < "5000.00"

        # Matched row cannot be ignored
        assert (
            client.post(
                f"/businesses/{biz_id}/statement-rows/{r_cred['id']}/ignore",
                headers=_headers(tokens),
                json={"reason": "No"},
            ).status_code
            == 409
        )

        # Ignore/unignore flow on unmatched row
        assert (
            client.post(
                f"/businesses/{biz_id}/statement-rows/{r_ign['id']}/ignore",
                headers=_headers(tokens),
                json={"reason": "Personal"},
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/businesses/{biz_id}/statement-rows/{r_ign['id']}/unignore",
                headers=_headers(tokens),
            ).status_code
            == 201
        )

        # File purge deletes bytes from storage and sets file_purged_at while keeping rows
        storage_key = db_session.execute(
            text("SELECT storage_key FROM documents WHERE id = :id"),
            {"id": uuid.UUID(doc_id)},
        ).scalar_one()
        assert (
            client.request(
                "DELETE",
                f"/businesses/{biz_id}/statements/{upload_id}/file",
                headers=_headers(tokens),
                json={"reason": "Privacy cleanup"},
            ).status_code
            == 204
        )
        with pytest.raises(FileNotFoundError):
            LocalStorage(tmp_path).get(storage_key)

        # Redact unmatched replaces only unmatched rows
        red = client.post(
            f"/businesses/{biz_id}/statements/{upload_id}/redact-unmatched",
            headers=_headers(tokens),
        )
        assert red.status_code == 200
        assert red.json()["redacted_count"] == 2

        rows_after = client.get(
            f"/businesses/{biz_id}/statements/{upload_id}/rows",
            headers=_headers(tokens),
        ).json()["items"]
        assert rows_after[0]["narration"] != "[removed]"
        assert rows_after[1]["narration"] == "[removed]"
        assert rows_after[2]["narration"] == "[removed]"

        # Audit payloads contain no narration text
        audit_payloads = db_session.execute(
            text("SELECT payload::text FROM audit_log WHERE business_id = :bid"),
            {"bid": uuid.UUID(biz_id)},
        ).all()
        for (p_text,) in audit_payloads:
            assert "Secret Personal Note" not in p_text
            assert "Personal Grocery Spend" not in p_text

        # DB triggers: statement_row_decisions is append-only; statement_rows blocks amount UPDATE & DELETE
        with pytest.raises(DBAPIError, match="append-only"):
            db_session.execute(
                text("UPDATE statement_row_decisions SET note = 'x'")
            )
        db_session.rollback()
        with pytest.raises(DBAPIError, match="append-only"):
            db_session.execute(text("DELETE FROM statement_row_decisions"))
        db_session.rollback()
        with pytest.raises(DBAPIError, match="redaction"):
            db_session.execute(text("UPDATE statement_rows SET credit = 1.00"))
        db_session.rollback()
        with pytest.raises(DBAPIError, match="append-only"):
            db_session.execute(text("DELETE FROM statement_rows"))
        db_session.rollback()

        # Tenant isolation on statement endpoints
        assert client.get(f"/businesses/{biz_id}/statements", headers=_headers(tokens_b)).status_code == 404
        assert client.get(f"/businesses/{biz_id}/statements/{upload_id}/rows", headers=_headers(tokens_b)).status_code == 404
        assert client.post(f"/businesses/{biz_id}/statements/{upload_id}/redact-unmatched", headers=_headers(tokens_b)).status_code == 404
    finally:
        monkeypatch.delenv("STORAGE_LOCAL_DIR", raising=False)
        get_settings.cache_clear()
        get_storage_backend.cache_clear()
