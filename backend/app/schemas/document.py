import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentKind = Literal[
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
]


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    invoice_id: uuid.UUID | None
    kind: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    storage_key: str
    is_evidence: bool
    uploaded_by: uuid.UUID | None
    uploaded_at: datetime
    deleted_at: datetime | None
    deleted_reason: str | None


class DocumentDeleteRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("reason must not be empty")
        return cleaned


class EvidenceManifestItem(BaseModel):
    id: uuid.UUID
    kind: str
    original_filename: str
    size_bytes: int
    sha256: str
    uploaded_at: datetime
    uploaded_by: uuid.UUID | None


class EvidenceManifestResponse(BaseModel):
    invoice_id: uuid.UUID
    documents: list[EvidenceManifestItem]
    manifest_sha256: str
