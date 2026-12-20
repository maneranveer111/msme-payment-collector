import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

BuyerType = Literal[
    "company",
    "llp",
    "partnership",
    "proprietorship",
    "other",
    "unknown",
]

_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]$")
_PHONE_RE = re.compile(r"^\+?[0-9]{8,15}$")


def _normalize_gstin(v: str | None) -> str | None:
    if v is None:
        return None
    cleaned = v.strip().upper()
    if cleaned == "":
        return None
    if not _GSTIN_RE.match(cleaned):
        raise ValueError("Invalid GSTIN format")
    return cleaned


def _normalize_phone(v: str | None) -> str | None:
    if v is None:
        return None
    cleaned = re.sub(r"[\s\-()]", "", v.strip())
    if cleaned == "":
        return None
    if not _PHONE_RE.match(cleaned):
        raise ValueError("Phone number must be 8-15 digits with optional leading +")
    return cleaned


class BuyerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    gstin: str | None = None
    ap_email: EmailStr | None = None
    ap_phone: str | None = None
    purchasing_contact_name: str | None = Field(default=None, max_length=255)
    purchasing_email: EmailStr | None = None
    purchasing_phone: str | None = None
    relationship_sensitive: bool = False
    buyer_type: BuyerType = "unknown"
    notes: str | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("name must not be empty")
        return cleaned

    @field_validator("gstin")
    @classmethod
    def validate_gstin(cls, v: str | None) -> str | None:
        return _normalize_gstin(v)

    @field_validator("ap_phone", "purchasing_phone")
    @classmethod
    def validate_phone(cls, v: str | None) -> str | None:
        return _normalize_phone(v)


class BuyerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    gstin: str | None = None
    ap_email: EmailStr | None = None
    ap_phone: str | None = None
    purchasing_contact_name: str | None = Field(default=None, max_length=255)
    purchasing_email: EmailStr | None = None
    purchasing_phone: str | None = None
    relationship_sensitive: bool | None = None
    buyer_type: BuyerType | None = None
    notes: str | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("name must not be empty")
        return cleaned

    @field_validator("gstin")
    @classmethod
    def validate_gstin(cls, v: str | None) -> str | None:
        return _normalize_gstin(v)

    @field_validator("ap_phone", "purchasing_phone")
    @classmethod
    def validate_phone(cls, v: str | None) -> str | None:
        return _normalize_phone(v)


class BuyerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    gstin: str | None
    ap_email: str | None
    ap_phone: str | None
    purchasing_contact_name: str | None
    purchasing_email: str | None
    purchasing_phone: str | None
    relationship_sensitive: bool
    buyer_type: str = "unknown"
    reminders_opted_out: bool = False
    opted_out_at: datetime | None = None
    notes: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class BuyerListResponse(BaseModel):
    items: list[BuyerResponse]
    total: int
    limit: int
    offset: int


class BuyerOptInRequest(BaseModel):
    note: str = Field(min_length=1, max_length=500)

    @field_validator("note")
    @classmethod
    def strip_note(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("note must not be empty")
        return cleaned
