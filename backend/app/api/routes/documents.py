import hashlib
import os
import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, get_business_context, require_role
from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.storage import get_storage_backend
from app.db.session import get_db
from app.models.document import Document
from app.models.invoice import Invoice
from app.schemas.document import (
    DocumentDeleteRequest,
    DocumentKind,
    DocumentResponse,
    EvidenceManifestItem,
    EvidenceManifestResponse,
)

router = APIRouter(tags=["documents"])

_ALLOWED_KINDS: set[str] = {
    "invoice_copy",
    "purchase_order",
    "challan",
    "e_way_bill",
    "transport_receipt",
    "buyer_email",
    "payment_proof",
    "cheque_image",
    "cash_receipt",
    "dispute_letter",
    "statement",
    "other",
}


def _sanitize_filename(raw: str | None) -> str:
    base = os.path.basename((raw or "upload").replace("\\", "/"))
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", "", base).strip()
    if not cleaned:
        cleaned = "upload"
    return cleaned[:150]


def _detect_magic_type(data: bytes, filename: str, kind: str) -> str | None:
    """Detect allowed file MIME type from magic bytes (and CSV text for statements)."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"

    if kind == "statement" and filename.lower().endswith(".csv"):
        if b"\x00" not in data and not data.startswith(b"MZ"):
            try:
                data.decode("utf-8-sig")
                return "text/csv"
            except UnicodeDecodeError:
                return None
    return None


def _extension_matches_mime(filename: str, detected_mime: str) -> bool:
    ext = os.path.splitext(filename.lower())[1]
    if not ext:
        return True
    allowed_exts = {
        "application/pdf": {".pdf"},
        "image/png": {".png"},
        "image/jpeg": {".jpg", ".jpeg"},
        "image/webp": {".webp"},
        "text/csv": {".csv"},
    }
    return ext in allowed_exts.get(detected_mime, set())


@router.post(
    "/businesses/{business_id}/invoices/{invoice_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_invoice_document(
    invoice_id: uuid.UUID,
    kind: DocumentKind = Form(...),
    file: UploadFile = File(...),
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> Document:
    if kind not in _ALLOWED_KINDS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid document kind",
        )

    inv = db.execute(
        select(Invoice).where(
            Invoice.id == invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found",
        )
    if inv.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot attach documents to a cancelled invoice",
        )

    settings = get_settings()
    max_upload_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    max_business_bytes = settings.MAX_BUSINESS_STORAGE_MB * 1024 * 1024

    data = await file.read(max_upload_bytes + 1)
    if len(data) > max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum upload size of {settings.MAX_UPLOAD_MB} MB",
        )
    if len(data) == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Uploaded file is empty",
        )

    safe_name = _sanitize_filename(file.filename)
    detected_mime = _detect_magic_type(data, safe_name, kind)
    if detected_mime is None or not _extension_matches_mime(safe_name, detected_mime):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported or mismatched file type",
        )

    current_usage = db.execute(
        select(func.coalesce(func.sum(Document.size_bytes), 0)).where(
            Document.business_id == ctx.business.id,
            Document.deleted_at.is_(None),
        )
    ).scalar_one()
    if int(current_usage) + len(data) > max_business_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Upload would exceed business storage cap of {settings.MAX_BUSINESS_STORAGE_MB} MB",
        )

    sha256_hex = hashlib.sha256(data).hexdigest()
    storage_key = f"{ctx.business.id}/{inv.id}/{uuid.uuid4()}"

    storage = get_storage_backend()
    storage.put(storage_key, data, detected_mime)

    doc = Document(
        business_id=ctx.business.id,
        invoice_id=inv.id,
        kind=kind,
        original_filename=safe_name,
        content_type=detected_mime,
        size_bytes=len(data),
        sha256=sha256_hex,
        storage_key=storage_key,
        is_evidence=True,
        uploaded_by=ctx.user.id,
    )
    db.add(doc)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="document.uploaded",
        entity_type="document",
        entity_id=doc.id,
        payload={
            "invoice_id": str(inv.id),
            "kind": doc.kind,
            "original_filename": doc.original_filename,
            "size_bytes": doc.size_bytes,
            "sha256": doc.sha256,
        },
    )
    db.commit()
    db.refresh(doc)
    return doc


@router.get(
    "/businesses/{business_id}/invoices/{invoice_id}/documents",
    response_model=list[DocumentResponse],
)
def list_invoice_documents(
    invoice_id: uuid.UUID,
    include_deleted: bool = False,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[Document]:
    inv = db.execute(
        select(Invoice.id).where(
            Invoice.id == invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found",
        )

    filters = [
        Document.business_id == ctx.business.id,
        Document.invoice_id == invoice_id,
    ]
    if not include_deleted:
        filters.append(Document.deleted_at.is_(None))

    return list(
        db.execute(
            select(Document).where(*filters).order_by(Document.uploaded_at.asc())
        )
        .scalars()
        .all()
    )


@router.get("/businesses/{business_id}/documents/{doc_id}/download")
def download_document(
    doc_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> Response:
    doc = db.execute(
        select(Document).where(
            Document.id == doc_id,
            Document.business_id == ctx.business.id,
            Document.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )

    storage = get_storage_backend()
    try:
        data = storage.get(doc.storage_key)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document bytes not found",
        ) from exc

    actual_hash = hashlib.sha256(data).hexdigest()
    if actual_hash != doc.sha256:
        write_audit(
            db,
            business_id=ctx.business.id,
            actor_user_id=ctx.user.id,
            action="document.integrity_failed",
            entity_type="document",
            entity_id=doc.id,
            payload={"expected_sha256": doc.sha256, "actual_sha256": actual_hash},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document integrity check failed: SHA-256 mismatch",
        )

    return Response(
        content=data,
        media_type=doc.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{doc.original_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete(
    "/businesses/{business_id}/documents/{doc_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def soft_delete_document(
    doc_id: uuid.UUID,
    payload: DocumentDeleteRequest,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> Response:
    doc = db.execute(
        select(Document).where(
            Document.id == doc_id,
            Document.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )

    if doc.deleted_at is None:
        doc.deleted_at = datetime.now(timezone.utc)
        doc.deleted_reason = payload.reason
        write_audit(
            db,
            business_id=ctx.business.id,
            actor_user_id=ctx.user.id,
            action="document.deleted",
            entity_type="document",
            entity_id=doc.id,
            payload={"reason": payload.reason},
        )
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/businesses/{business_id}/invoices/{invoice_id}/evidence-manifest",
    response_model=EvidenceManifestResponse,
)
def get_evidence_manifest(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> EvidenceManifestResponse:
    inv = db.execute(
        select(Invoice.id).where(
            Invoice.id == invoice_id,
            Invoice.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found",
        )

    docs = (
        db.execute(
            select(Document)
            .where(
                Document.business_id == ctx.business.id,
                Document.invoice_id == invoice_id,
                Document.deleted_at.is_(None),
                Document.is_evidence.is_(True),
            )
            .order_by(Document.uploaded_at.asc())
        )
        .scalars()
        .all()
    )
    sorted_hashes = sorted(d.sha256 for d in docs)
    manifest_sha256 = hashlib.sha256("\n".join(sorted_hashes).encode("utf-8")).hexdigest()

    return EvidenceManifestResponse(
        invoice_id=invoice_id,
        documents=[
            EvidenceManifestItem(
                id=d.id,
                kind=d.kind,
                original_filename=d.original_filename,
                size_bytes=d.size_bytes,
                sha256=d.sha256,
                uploaded_at=d.uploaded_at,
                uploaded_by=d.uploaded_by,
            )
            for d in docs
        ],
        manifest_sha256=manifest_sha256,
    )
