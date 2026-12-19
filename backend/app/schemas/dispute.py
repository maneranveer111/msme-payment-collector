import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.invoice import _validate_money

DisputeResolution = Literal["settled", "credit_note", "withdrawn", "escalated"]


class DisputeCreate(BaseModel):
    opened_on: date
    disputed_amount: Decimal
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("disputed_amount", mode="before")
    @classmethod
    def validate_amount(cls, v: Any) -> Decimal:
        res = _validate_money(v, allow_zero=False)
        assert res is not None
        return res

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("reason must not be empty")
        return cleaned


class DisputeUpdate(BaseModel):
    disputed_amount: Decimal | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=2000)

    @field_validator("disputed_amount", mode="before")
    @classmethod
    def validate_amount(cls, v: Any) -> Decimal | None:
        return _validate_money(v, allow_zero=False)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("reason must not be empty")
        return cleaned


class DisputeResolveRequest(BaseModel):
    resolution: DisputeResolution
    resolved_on: date
    note: str | None = Field(default=None, max_length=2000)


class DisputeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    invoice_id: uuid.UUID
    opened_on: date
    source: str
    disputed_amount: Decimal
    reason: str
    status: str
    resolved_on: date | None
    resolution: str | None
    resolution_note: str | None
    acceptance_event_id: uuid.UUID | None
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
