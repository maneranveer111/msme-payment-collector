import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BankAccountCreate(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    bank_name: str | None = Field(default=None, max_length=120)
    account_last4: str | None = None

    @field_validator("label")
    @classmethod
    def strip_label(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("label must not be empty")
        return cleaned

    @field_validator("account_last4")
    @classmethod
    def validate_last4(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if cleaned == "":
            return None
        if not re.match(r"^[0-9]{4}$", cleaned):
            raise ValueError("account_last4 must be exactly 4 digits")
        return cleaned


class BankAccountUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    bank_name: str | None = Field(default=None, max_length=120)
    account_last4: str | None = None

    @field_validator("label")
    @classmethod
    def strip_label(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("label must not be empty")
        return cleaned

    @field_validator("account_last4")
    @classmethod
    def validate_last4(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if cleaned == "":
            return None
        if not re.match(r"^[0-9]{4}$", cleaned):
            raise ValueError("account_last4 must be exactly 4 digits")
        return cleaned


class BankAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    label: str
    bank_name: str | None
    account_last4: str | None
    created_at: datetime
    archived_at: datetime | None


class ExtractedRefSchema(BaseModel):
    kind: str
    value: str


class PreviewRowSchema(BaseModel):
    row_no: int
    txn_date: date
    narration: str
    debit: Decimal
    credit: Decimal
    balance: Decimal | None
    reference: str | None
    extracted_refs: list[ExtractedRefSchema]


class ColumnMappingSchema(BaseModel):
    date_col: int
    narration_col: int | None = None
    debit_col: int | None = None
    credit_col: int | None = None
    amount_col: int | None = None
    type_col: int | None = None
    balance_col: int | None = None
    reference_col: int | None = None


class StatementPreviewResponse(BaseModel):
    detected_mapping: ColumnMappingSchema | None
    rows: list[PreviewRowSchema]
    warnings: list[str]
    rows_total: int


class StatementUploadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    bank_account_id: uuid.UUID
    document_id: uuid.UUID | None
    file_sha256: str
    filename: str
    period_from: date | None
    period_to: date | None
    rows_total: int
    rows_new: int
    rows_duplicate: int
    rows_warning: int
    mapping: dict[str, Any] | None
    created_at: datetime
    file_purged_at: datetime | None


class SuggestionSchema(BaseModel):
    payment_id: uuid.UUID
    score: int
    reasons: list[str]
    ambiguous: bool


class StatementRowResponse(BaseModel):
    id: uuid.UUID
    upload_id: uuid.UUID
    bank_account_id: uuid.UUID
    row_no: int
    txn_date: date
    narration: str
    debit: Decimal
    credit: Decimal
    balance: Decimal | None
    reference: str | None
    extracted_refs: list[dict[str, Any]]
    state: str
    matched_payment_id: uuid.UUID | None = None
    suggestions: list[SuggestionSchema] = Field(default_factory=list)
    redacted_at: datetime | None = None


class StatementRowListResponse(BaseModel):
    items: list[StatementRowResponse]
    total: int
    limit: int
    offset: int


class MatchRowRequest(BaseModel):
    payment_id: uuid.UUID
    note: str | None = Field(default=None, max_length=500)


class CreatePaymentFromRowRequest(BaseModel):
    buyer_id: uuid.UUID
    mode: Literal["cash", "cheque", "upi", "neft_rtgs", "other"] | None = None
    allocate: Literal["none", "auto"] = "none"


class IgnoreRowRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class PurgeFileRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class StatementDecisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    row_id: uuid.UUID
    decision: str
    payment_id: uuid.UUID | None
    score: int | None
    reasons: list[str] | None
    note: str | None
    decided_at: datetime


class RedactResponse(BaseModel):
    redacted_count: int
