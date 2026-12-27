import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.invoice import _validate_money

PaymentMode = Literal["cash", "cheque", "upi", "neft_rtgs", "other"]
PaymentEventKind = Literal["deposited", "cleared", "bounced", "verified", "reversed"]
VerifyMethod = Literal["owner_confirmed", "bank_statement", "buyer_receipt"]
AdjustmentKind = Literal["tds", "discount", "credit_note", "return", "interest_waiver"]


class AllocationInput(BaseModel):
    invoice_id: uuid.UUID
    amount: Decimal

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount(cls, v: Any) -> Decimal:
        res = _validate_money(v, allow_zero=False)
        assert res is not None
        return res


class PaymentCreate(BaseModel):
    buyer_id: uuid.UUID
    mode: PaymentMode
    amount: Decimal
    received_on: date
    reference: str | None = Field(default=None, max_length=200)
    cheque_number: str | None = Field(default=None, max_length=50)
    cheque_date: date | None = None
    bank_name: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=2000)
    allocations: list[AllocationInput] | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount(cls, v: Any) -> Decimal:
        res = _validate_money(v, allow_zero=False)
        assert res is not None
        return res

    @model_validator(mode="after")
    def validate_cheque_fields(self) -> "PaymentCreate":
        if self.mode == "cheque" and not (self.cheque_number and self.cheque_number.strip()):
            raise ValueError("cheque_number is required when mode is 'cheque'")
        return self


class PaymentEventCreate(BaseModel):
    kind: PaymentEventKind
    occurred_on: date
    method: VerifyMethod | None = None
    reference: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=2000)


class PaymentEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    payment_id: uuid.UUID
    kind: str
    occurred_on: date
    method: str | None
    reference: str | None
    note: str | None
    created_by: uuid.UUID | None
    created_at: datetime


class PaymentAllocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    payment_id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_number: str | None = None
    amount: Decimal
    created_by: uuid.UUID | None
    created_at: datetime


class PaymentResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    buyer_id: uuid.UUID
    mode: str
    amount: Decimal
    received_on: date
    reference: str | None
    cheque_number: str | None
    cheque_date: date | None
    bank_name: str | None
    note: str | None
    state: str
    effective_on: date | None
    verified: bool
    allocated_total: Decimal
    unallocated_amount: Decimal
    warnings: list[str] = Field(default_factory=list)
    events: list[PaymentEventResponse] = Field(default_factory=list)
    allocations: list[PaymentAllocationResponse] = Field(default_factory=list)
    created_at: datetime


class PaymentListResponse(BaseModel):
    items: list[PaymentResponse]
    total: int
    limit: int
    offset: int


class AutoAllocateItem(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str
    amount: Decimal


class AutoAllocateResponse(BaseModel):
    payment_id: uuid.UUID
    allocated_now: Decimal
    unallocated_remaining: Decimal
    allocations: list[AutoAllocateItem]


class AdjustmentCreate(BaseModel):
    kind: AdjustmentKind
    amount: Decimal
    effective_on: date
    reason: str = Field(min_length=1, max_length=500)
    reference: str | None = Field(default=None, max_length=200)

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount(cls, v: Any) -> Decimal:
        res = _validate_money(v, allow_zero=False)
        assert res is not None
        return res


class AdjustmentVoidRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class AdjustmentResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    invoice_id: uuid.UUID
    kind: str
    amount: Decimal
    effective_on: date
    reason: str
    reference: str | None
    voided: bool
    void_reason: str | None = None
    created_by: uuid.UUID | None
    created_at: datetime


class LedgerLineResponse(BaseModel):
    line_date: date
    kind: str
    description: str
    amount: Decimal
    principal_after: Decimal
    interest_unpaid_after: Decimal
    balance_after: Decimal
    period_start: date | None = None
    period_end: date | None = None
    applied_to_interest: Decimal | None = None
    applied_to_principal: Decimal | None = None


class InvoiceLedgerResponse(BaseModel):
    invoice_id: uuid.UUID
    as_of: date
    interest_start: date | None
    payment_order: str
    partial_period_method: str
    interest_includes_gst: bool
    principal_remaining: Decimal
    non_interest_remaining: Decimal
    interest_capitalized_unpaid: Decimal
    interest_accrued_unpaid: Decimal
    interest_unpaid_total: Decimal
    total_interest_charged: Decimal
    total_interest_paid: Decimal
    total_payments_applied: Decimal
    balance_due: Decimal
    lines: list[LedgerLineResponse]


class PaymentReceiptInvoice(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str
    amount: Decimal


class PaymentReceiptResponse(BaseModel):
    payment_id: uuid.UUID
    business_name: str
    buyer_name: str
    amount: Decimal
    mode: str
    received_on: date
    effective_on: date | None
    verified: bool
    reference: str | None
    invoices: list[PaymentReceiptInvoice]
    cash_signature_note: str | None = None
