import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.invoice import _validate_money

ReminderTone = Literal["POLITE", "FIRM", "FORMAL"]
ReminderLang = Literal["en", "hi", "gu", "mr"]
ReminderChannel = Literal["email", "whatsapp"]
PromiseSource = Literal["phone", "whatsapp", "email", "in_person", "other"]


class ReminderPreviewRequest(BaseModel):
    step: str | None = None
    tone: ReminderTone = "POLITE"
    language: ReminderLang = "en"
    channel: ReminderChannel = "email"


class ReminderPreviewResponse(BaseModel):
    subject: str
    text: str
    html: str


class ReminderCreateManualRequest(BaseModel):
    tone: ReminderTone = "POLITE"
    language: ReminderLang = "en"
    channel: ReminderChannel = "email"


class ReminderEditRequest(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=300)
    body_text: str | None = Field(default=None, min_length=1, max_length=4000)


class ReminderMarkSentRequest(BaseModel):
    proof_document_id: uuid.UUID | None = None


class ReminderEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    actor_user_id: uuid.UUID | None
    detail: dict[str, Any]
    created_at: datetime


class ReminderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    invoice_id: uuid.UUID
    buyer_id: uuid.UUID
    step: str
    tone: str
    language: str
    channel: str
    status: str
    subject: str
    body_text: str
    body_html: str | None
    amount_due: Decimal
    as_of: date
    promise_id: uuid.UUID | None
    recipient: str | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    sent_at: datetime | None
    owner_confirmed_sent_at: datetime | None
    proof_document_id: uuid.UUID | None
    send_attempts: int
    last_error: str | None
    provider_message_id: str | None
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    wa_link: str | None = None
    events: list[ReminderEventResponse] = Field(default_factory=list)


class ReminderListResponse(BaseModel):
    items: list[ReminderResponse]
    total: int
    limit: int
    offset: int


class PromiseCreateRequest(BaseModel):
    promised_on: date
    promised_amount: Decimal | None = None
    source: PromiseSource = "phone"
    note: str | None = Field(default=None, max_length=500)

    @field_validator("promised_amount", mode="before")
    @classmethod
    def validate_amount(cls, v: Any) -> Decimal | None:
        return _validate_money(v, allow_zero=False)


class PromiseCancelRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class PromiseResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    invoice_id: uuid.UUID
    buyer_id: uuid.UUID
    promised_on: date
    promised_amount: Decimal | None
    balance_at_promise: Decimal
    source: str
    note: str | None
    status: str
    recorded_by: uuid.UUID | None
    created_at: datetime
    cancelled_at: datetime | None
    cancelled_reason: str | None


class NotificationResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    user_id: uuid.UUID | None
    kind: str
    title: str
    body: str
    link: str | None
    created_at: datetime
    is_read: bool


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    limit: int
    offset: int
