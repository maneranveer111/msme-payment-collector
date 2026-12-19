import hashlib
import uuid

import boto3
import pytest
from botocore.stub import Stubber
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.storage import LocalStorage, S3Storage, get_storage_backend, validate_storage_config
from app.db.session import get_db
from app.main import app

_PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
_PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
_JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
_EXE_BYTES = b"MZ\x90\x00\x03\x00\x00\x00"


def _headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _register_login_biz_buyer(client: TestClient, name: str = "Doc Works"):
    email = f"doc-{uuid.uuid4().hex[:8]}@example.com"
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
        json={"name": "Buyer One"},
    ).json()["id"]
    inv = client.post(
        f"/businesses/{biz_id}/invoices",
        headers=_headers(tokens),
        json={
            "buyer_id": buyer_id,
            "invoice_number": f"INV-{uuid.uuid4().hex[:6]}",
            "invoice_date": "2026-10-20",
            "supply_date": "2026-10-20",
            "activity": "manufacturing",
            "taxable_value": "10000.00",
        },
    ).json()
    return email, tokens, biz_id, buyer_id, inv["id"]


@pytest.fixture(scope="module")
def doc_ctx(throwaway_db):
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
            return _register_login_biz_buyer(c, "Doc Module Works")
    finally:
        app.dependency_overrides.clear()


def test_local_storage_put_get_delete_and_blocks_path_traversal(tmp_path) -> None:
    storage = LocalStorage(tmp_path)
    storage.put("biz1/inv1/file1", b"hello-bytes", "application/pdf")
    assert storage.get("biz1/inv1/file1") == b"hello-bytes"
    storage.delete("biz1/inv1/file1")
    with pytest.raises(FileNotFoundError):
        storage.get("biz1/inv1/file1")

    with pytest.raises(ValueError, match="Invalid storage key"):
        storage.put("../escape", b"bad", "text/plain")
    with pytest.raises(ValueError, match="Invalid storage key"):
        storage.get("../../etc/passwd")


def test_s3_storage_with_botocore_stubber() -> None:
    s3_client = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    stubber = Stubber(s3_client)
    stubber.add_response(
        "put_object",
        {},
        {"Bucket": "my-bucket", "Key": "k1", "Body": b"abc", "ContentType": "application/pdf"},
    )
    from io import BytesIO

    stubber.add_response(
        "get_object",
        {"Body": BytesIO(b"abc")},
        {"Bucket": "my-bucket", "Key": "k1"},
    )
    stubber.add_response(
        "delete_object",
        {},
        {"Bucket": "my-bucket", "Key": "k1"},
    )

    with stubber:
        store = S3Storage(bucket="my-bucket", client=s3_client)
        store.put("k1", b"abc", "application/pdf")
        assert store.get("k1") == b"abc"
        store.delete("k1")


def test_production_refuses_local_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="ephemeral"):
            validate_storage_config()
    finally:
        monkeypatch.delenv("APP_ENV", raising=False)
        monkeypatch.delenv("STORAGE_BACKEND", raising=False)
        get_settings.cache_clear()


def test_upload_valid_pdf_png_jpeg_sanitizes_filename_and_computes_sha256(
    client: TestClient, doc_ctx, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_storage_backend.cache_clear()
    try:
        _, tokens, biz_id, _, inv_id = doc_ctx
        for fname, payload, kind in [
            ("../../evil\x00/challan.pdf", _PDF_BYTES, "challan"),
            ("photo.png", _PNG_BYTES, "cheque_image"),
            ("receipt.jpg", _JPEG_BYTES, "cash_receipt"),
        ]:
            res = client.post(
                f"/businesses/{biz_id}/invoices/{inv_id}/documents",
                headers=_headers(tokens),
                data={"kind": kind},
                files={"file": (fname, payload, "application/octet-stream")},
            )
            assert res.status_code == 201, res.text
            body = res.json()
            assert body["sha256"] == hashlib.sha256(payload).hexdigest()
            assert ".." not in body["original_filename"]
            assert "\x00" not in body["original_filename"]
            assert body["storage_key"].startswith(f"{biz_id}/{inv_id}/")
    finally:
        monkeypatch.delenv("STORAGE_LOCAL_DIR", raising=False)
        get_settings.cache_clear()
        get_storage_backend.cache_clear()


def test_upload_rejects_magic_byte_mismatch_and_exe_with_415(
    client: TestClient, doc_ctx, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_storage_backend.cache_clear()
    try:
        _, tokens, biz_id, _, inv_id = doc_ctx
        bad_pdf = client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/documents",
            headers=_headers(tokens),
            data={"kind": "invoice_copy"},
            files={"file": ("fake.pdf", _PNG_BYTES, "application/pdf")},
        )
        assert bad_pdf.status_code == 415

        exe = client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/documents",
            headers=_headers(tokens),
            data={"kind": "other"},
            files={"file": ("payload.pdf", _EXE_BYTES, "application/pdf")},
        )
        assert exe.status_code == 415
    finally:
        monkeypatch.delenv("STORAGE_LOCAL_DIR", raising=False)
        get_settings.cache_clear()
        get_storage_backend.cache_clear()


def test_upload_rejects_oversize_and_business_storage_cap_413(
    client: TestClient, doc_ctx, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    monkeypatch.setenv("MAX_BUSINESS_STORAGE_MB", "1")
    get_settings.cache_clear()
    get_storage_backend.cache_clear()
    try:
        _, tokens, biz_id, _, inv_id = doc_ctx
        oversize = _PDF_BYTES + b"0" * (1024 * 1024 + 10)
        res1 = client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/documents",
            headers=_headers(tokens),
            data={"kind": "invoice_copy"},
            files={"file": ("big.pdf", oversize, "application/pdf")},
        )
        assert res1.status_code == 413

        # Upload 600KB twice -> second exceeds 1MB business cap
        chunk = _PDF_BYTES + b"a" * (600 * 1024)
        ok = client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/documents",
            headers=_headers(tokens),
            data={"kind": "invoice_copy"},
            files={"file": ("part1.pdf", chunk, "application/pdf")},
        )
        assert ok.status_code == 201
        cap = client.post(
            f"/businesses/{biz_id}/invoices/{inv_id}/documents",
            headers=_headers(tokens),
            data={"kind": "invoice_copy"},
            files={"file": ("part2.pdf", chunk, "application/pdf")},
        )
        assert cap.status_code == 413
    finally:
        for k in ("STORAGE_LOCAL_DIR", "MAX_UPLOAD_MB", "MAX_BUSINESS_STORAGE_MB"):
            monkeypatch.delenv(k, raising=False)
        get_settings.cache_clear()
        get_storage_backend.cache_clear()


def test_upload_rejected_on_cancelled_invoice(
    client: TestClient, doc_ctx, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_storage_backend.cache_clear()
    try:
        _, tokens, biz_id, buyer_id, _ = doc_ctx
        inv = client.post(
            f"/businesses/{biz_id}/invoices",
            headers=_headers(tokens),
            json={
                "buyer_id": buyer_id,
                "invoice_number": f"INV-CANC-{uuid.uuid4().hex[:5]}",
                "invoice_date": "2026-10-20",
                "supply_date": "2026-10-20",
                "activity": "manufacturing",
                "taxable_value": "1000.00",
            },
        ).json()
        client.post(
            f"/businesses/{biz_id}/invoices/{inv['id']}/cancel",
            headers=_headers(tokens),
            json={"reason": "Void"},
        )
        res = client.post(
            f"/businesses/{biz_id}/invoices/{inv['id']}/documents",
            headers=_headers(tokens),
            data={"kind": "invoice_copy"},
            files={"file": ("inv.pdf", _PDF_BYTES, "application/pdf")},
        )
        assert res.status_code == 409
    finally:
        monkeypatch.delenv("STORAGE_LOCAL_DIR", raising=False)
        get_settings.cache_clear()
        get_storage_backend.cache_clear()


def test_documents_tenant_isolation_soft_delete_tamper_and_manifest(
    client: TestClient, db_session: Session, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_storage_backend.cache_clear()
    try:
        _, owner_a, biz_a, _, inv_a = _register_login_biz_buyer(client, "Biz A Docs")
        _, owner_b, biz_b, _, _ = _register_login_biz_buyer(client, "Biz B Docs")

        # Add staff to biz_a to test owner-only delete
        staff_email = f"staff-{uuid.uuid4().hex[:6]}@example.com"
        client.post(
            "/auth/register",
            json={"email": staff_email, "password": "StrongPass123!", "full_name": "Staff"},
        )
        staff_tokens = client.post(
            "/auth/login", json={"email": staff_email, "password": "StrongPass123!"}
        ).json()
        client.post(
            f"/businesses/{biz_a}/members",
            headers=_headers(owner_a),
            json={"email": staff_email, "role": "staff"},
        )

        up1 = client.post(
            f"/businesses/{biz_a}/invoices/{inv_a}/documents",
            headers=_headers(owner_a),
            data={"kind": "invoice_copy"},
            files={"file": ("doc1.pdf", _PDF_BYTES, "application/pdf")},
        )
        assert up1.status_code == 201
        doc1 = up1.json()
        doc1_id = doc1["id"]

        # Tenant isolation for list/download/delete/manifest
        assert client.get(f"/businesses/{biz_a}/invoices/{inv_a}/documents", headers=_headers(owner_b)).status_code == 404
        assert client.get(f"/businesses/{biz_a}/documents/{doc1_id}/download", headers=_headers(owner_b)).status_code == 404
        assert client.request("DELETE", f"/businesses/{biz_a}/documents/{doc1_id}", headers=_headers(owner_b), json={"reason": "No"}).status_code == 404
        assert client.get(f"/businesses/{biz_a}/invoices/{inv_a}/evidence-manifest", headers=_headers(owner_b)).status_code == 404
        assert client.get(f"/businesses/{biz_b}/documents/{doc1_id}/download", headers=_headers(owner_b)).status_code == 404

        # Download succeeds with security headers
        dl = client.get(
            f"/businesses/{biz_a}/documents/{doc1_id}/download",
            headers=_headers(owner_a),
        )
        assert dl.status_code == 200
        assert dl.content == _PDF_BYTES
        assert "attachment" in dl.headers.get("content-disposition", "")
        assert dl.headers.get("x-content-type-options") == "nosniff"

        # Manifest hash changes when second doc added and when soft-deleted
        m1 = client.get(
            f"/businesses/{biz_a}/invoices/{inv_a}/evidence-manifest",
            headers=_headers(owner_a),
        ).json()
        assert len(m1["documents"]) == 1

        up2 = client.post(
            f"/businesses/{biz_a}/invoices/{inv_a}/documents",
            headers=_headers(owner_a),
            data={"kind": "challan"},
            files={"file": ("doc2.png", _PNG_BYTES, "image/png")},
        )
        doc2 = up2.json()
        m2 = client.get(
            f"/businesses/{biz_a}/invoices/{inv_a}/evidence-manifest",
            headers=_headers(owner_a),
        ).json()
        assert m2["manifest_sha256"] != m1["manifest_sha256"]

        # Staff cannot delete; empty reason rejected; owner soft-deletes
        assert (
            client.request(
                "DELETE",
                f"/businesses/{biz_a}/documents/{doc2['id']}",
                headers=_headers(staff_tokens),
                json={"reason": "Wrong"},
            ).status_code
            == 403
        )
        assert (
            client.request(
                "DELETE",
                f"/businesses/{biz_a}/documents/{doc2['id']}",
                headers=_headers(owner_a),
                json={"reason": ""},
            ).status_code
            == 422
        )
        assert (
            client.request(
                "DELETE",
                f"/businesses/{biz_a}/documents/{doc2['id']}",
                headers=_headers(owner_a),
                json={"reason": "Uploaded wrong scan"},
            ).status_code
            == 204
        )

        # Hidden by default, visible with include_deleted=true
        active_docs = client.get(
            f"/businesses/{biz_a}/invoices/{inv_a}/documents",
            headers=_headers(owner_a),
        ).json()
        assert all(d["id"] != doc2["id"] for d in active_docs)

        all_docs = client.get(
            f"/businesses/{biz_a}/invoices/{inv_a}/documents?include_deleted=true",
            headers=_headers(owner_a),
        ).json()
        assert any(d["id"] == doc2["id"] for d in all_docs)

        m3 = client.get(
            f"/businesses/{biz_a}/invoices/{inv_a}/evidence-manifest",
            headers=_headers(owner_a),
        ).json()
        assert m3["manifest_sha256"] == m1["manifest_sha256"]

        # DB trigger blocks changing sha256 or storage_key
        with pytest.raises(DBAPIError, match="immutable"):
            db_session.execute(
                text("UPDATE documents SET sha256 = :h WHERE id = :id"),
                {"h": "0" * 64, "id": uuid.UUID(doc1_id)},
            )
        db_session.rollback()
        with pytest.raises(DBAPIError, match="immutable"):
            db_session.execute(
                text("UPDATE documents SET storage_key = 'tampered' WHERE id = :id"),
                {"id": uuid.UUID(doc1_id)},
            )
        db_session.rollback()

        # Tamper bytes on disk -> download returns 500 + writes audit row
        storage = LocalStorage(tmp_path)
        storage.put(doc1["storage_key"], b"TAMPERED_BYTES", "application/pdf")
        tampered = client.get(
            f"/businesses/{biz_a}/documents/{doc1_id}/download",
            headers=_headers(owner_a),
        )
        assert tampered.status_code == 500
        audit_actions = [
            r[0]
            for r in db_session.execute(
                text("SELECT action FROM audit_log WHERE business_id = :bid"),
                {"bid": uuid.UUID(biz_a)},
            ).all()
        ]
        assert "document.integrity_failed" in audit_actions
    finally:
        monkeypatch.delenv("STORAGE_LOCAL_DIR", raising=False)
        get_settings.cache_clear()
        get_storage_backend.cache_clear()
