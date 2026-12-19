import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AcceptanceKind = Literal[
    "delivery_recorded",
    "buyer_confirmed",
    "objection_raised",
    "objection_removed",
]


class AcceptanceEventCreate(BaseModel):
    kind: AcceptanceKind
    occurred_on: date
    buyer_name: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=2000)


class AcceptanceEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    invoice_id: uuid.UUID
    kind: str
    occurred_on: date
    source: str
    actor_user_id: uuid.UUID | None
    buyer_name: str | None
    note: str | None
    created_at: datetime


class AcceptanceLinkResponse(BaseModel):
    path: str
    expires_at: datetime


class PublicAcceptanceView(BaseModel):
    business_name: str
    invoice_number: str
    invoice_date: date
    total_amount: Decimal
    buyer_name: str


class PublicConfirmRequest(BaseModel):
    buyer_name: str = Field(min_length=2, max_length=120)
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("buyer_name")
    @classmethod
    def strip_buyer_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("buyer_name must be at least 2 characters")
        return cleaned


class PublicObjectRequest(BaseModel):
    buyer_name: str = Field(min_length=2, max_length=120)
    reason: str = Field(min_length=5, max_length=2000)

    @field_validator("buyer_name")
    @classmethod
    def strip_buyer_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("buyer_name must be at least 2 characters")
        return cleaned

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 5:
            raise ValueError("reason must be at least 5 characters")
        return cleaned
