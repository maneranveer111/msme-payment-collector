import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

AckKind = Literal["email", "letter", "signed_statement", "part_payment_letter", "other"]
ClaimClosedReason = Literal["settled", "withdrawn", "award_received", "other"]
ClaimUserEventKind = Literal["status_update", "hearing", "note"]


class AcknowledgementCreate(BaseModel):
    acknowledged_on: date
    kind: AckKind
    document_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)


class AcknowledgementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    invoice_id: uuid.UUID
    acknowledged_on: date
    kind: str
    document_id: uuid.UUID | None
    note: str | None
    recorded_by: uuid.UUID | None
    created_at: datetime


class WriteOffCreate(BaseModel):
    written_off_on: date | None = None
    reason: str = Field(min_length=1, max_length=500)


class WriteOffResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    invoice_id: uuid.UUID
    written_off_on: date
    amount: Decimal
    reason: str
    recorded_by: uuid.UUID | None
    created_at: datetime


class ClaimReadinessRequest(BaseModel):
    buyer_id: uuid.UUID
    invoice_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    as_of: date | None = None


class InvoiceReadinessItem(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str | None = None
    blockers: list[str]
    warnings: list[str]


class ClaimReadinessResponse(BaseModel):
    can_proceed: bool
    as_of: date
    invoices: list[InvoiceReadinessItem]


class ClaimCreateRequest(BaseModel):
    buyer_id: uuid.UUID
    invoice_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    as_of: date | None = None


class ClaimEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    occurred_on: date
    detail: dict[str, Any]
    actor_user_id: uuid.UUID | None
    created_at: datetime


class ClaimInvoiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    balance_due: Decimal
    interest_unpaid: Decimal


class ClaimResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    buyer_id: uuid.UUID
    status: str
    as_of: date
    snapshot: dict[str, Any]
    pack_storage_key: str | None
    pack_sha256: str | None
    pack_size_bytes: int | None
    pack_generated_at: datetime | None
    manifest_sha256: str | None
    generation_error: str | None
    filed_on: date | None
    portal_reference: str | None
    council_name: str | None
    closed_on: date | None
    closed_reason: str | None
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    claim_invoices: list[ClaimInvoiceResponse] = Field(default_factory=list)
    events: list[ClaimEventResponse] = Field(default_factory=list)


class ClaimListResponse(BaseModel):
    items: list[ClaimResponse]
    total: int
    limit: int
    offset: int


class ClaimFiledRequest(BaseModel):
    filed_on: date
    portal_reference: str | None = Field(default=None, max_length=120)
    council_name: str | None = Field(default=None, max_length=200)


class ClaimEventCreate(BaseModel):
    kind: ClaimUserEventKind
    occurred_on: date
    detail: dict[str, Any] = Field(default_factory=dict)


class ClaimCloseRequest(BaseModel):
    closed_on: date
    closed_reason: ClaimClosedReason
    note: str | None = Field(default=None, max_length=500)
