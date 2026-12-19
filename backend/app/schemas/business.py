import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_UDYAM_RE = re.compile(r"^UDYAM-[A-Z]{2}-[0-9]{2}-[0-9]{7}$")

EnterpriseClass = Literal["micro", "small", "medium"]
ActivityType = Literal["manufacturing", "services", "trading"]
AssignableMemberRole = Literal["staff", "accountant"]


def _validate_udyam(v: str | None) -> str | None:
    if v is None:
        return None
    cleaned = v.strip().upper()
    if cleaned == "":
        return None
    if not _UDYAM_RE.match(cleaned):
        raise ValueError("udyam_number must match UDYAM-XX-00-0000000")
    return cleaned


class BusinessCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    udyam_number: str | None = None
    udyam_date: date | None = None
    enterprise_class: EnterpriseClass
    activity: ActivityType

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("name must not be empty")
        return cleaned

    @field_validator("udyam_number")
    @classmethod
    def validate_udyam(cls, v: str | None) -> str | None:
        return _validate_udyam(v)


class BusinessUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    udyam_number: str | None = None
    udyam_date: date | None = None
    enterprise_class: EnterpriseClass | None = None
    activity: ActivityType | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("name must not be empty")
        return cleaned

    @field_validator("udyam_number")
    @classmethod
    def validate_udyam(cls, v: str | None) -> str | None:
        return _validate_udyam(v)


class BusinessResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    udyam_number: str | None
    udyam_date: date | None
    enterprise_class: str | None
    activity: str | None
    created_at: datetime
    role: str | None = None


class MemberAddRequest(BaseModel):
    email: EmailStr
    role: AssignableMemberRole

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class MemberResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    created_at: datetime
