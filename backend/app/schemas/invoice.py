import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_MAX_MONEY = Decimal("9999999999.99")
ActivityType = Literal["manufacturing", "services", "trading"]


def _validate_money(
    v: Decimal | int | str | None, *, allow_zero: bool
) -> Decimal | None:
    if v is None:
        return None
    if isinstance(v, float):
        raise ValueError("Money values must not be float; pass string or Decimal")
    d = Decimal(str(v))
    if not d.is_finite():
        raise ValueError("Money value must be finite")
    exp = d.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        raise ValueError("Money value must have at most 2 decimal places")
    if allow_zero:
        if d < Decimal("0"):
            raise ValueError("Money value must be >= 0")
    else:
        if d <= Decimal("0"):
            raise ValueError("Money value must be > 0")
    if d > _MAX_MONEY:
        raise ValueError("Money value must not exceed 9999999999.99")
    return d.quantize(Decimal("0.01"))


class InvoiceCreate(BaseModel):
    buyer_id: uuid.UUID
    invoice_number: str = Field(min_length=1, max_length=100)
    invoice_date: date
    po_number: str | None = Field(default=None, max_length=100)
    po_date: date | None = None
    contract_date: date | None = None
    supply_date: date
    delivery_date: date | None = None
    activity: ActivityType
    taxable_value: Decimal
    gst_amount: Decimal = Decimal("0.00")
    total_amount: Decimal | None = None
    has_written_agreement: bool = False
    agreed_days: int | None = Field(default=None, ge=0, le=365)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("invoice_number")
    @classmethod
    def strip_invoice_number(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("invoice_number must not be empty")
        return cleaned

    @field_validator("taxable_value", mode="before")
    @classmethod
    def validate_taxable(cls, v: Any) -> Decimal:
        res = _validate_money(v, allow_zero=False)
        assert res is not None
        return res

    @field_validator("gst_amount", mode="before")
    @classmethod
    def validate_gst(cls, v: Any) -> Decimal:
        res = _validate_money(v, allow_zero=True)
        assert res is not None
        return res

    @field_validator("total_amount", mode="before")
    @classmethod
    def validate_total(cls, v: Any) -> Decimal | None:
        return _validate_money(v, allow_zero=False)

    @model_validator(mode="after")
    def validate_agreement_and_totals(self) -> "InvoiceCreate":
        if self.has_written_agreement and self.agreed_days is None:
            raise ValueError(
                "agreed_days is required when has_written_agreement is true"
            )
        expected_total = self.taxable_value + self.gst_amount
        if expected_total > _MAX_MONEY:
            raise ValueError("total_amount must not exceed 9999999999.99")
        if self.total_amount is None:
            self.total_amount = expected_total
        elif self.total_amount != expected_total:
            raise ValueError(
                "total_amount must equal taxable_value + gst_amount"
            )
        return self


class InvoiceUpdate(BaseModel):
    buyer_id: uuid.UUID | None = None
    invoice_number: str | None = Field(default=None, min_length=1, max_length=100)
    invoice_date: date | None = None
    po_number: str | None = Field(default=None, max_length=100)
    po_date: date | None = None
    contract_date: date | None = None
    supply_date: date | None = None
    delivery_date: date | None = None
    activity: ActivityType | None = None
    taxable_value: Decimal | None = None
    gst_amount: Decimal | None = None
    total_amount: Decimal | None = None
    has_written_agreement: bool | None = None
    agreed_days: int | None = Field(default=None, ge=0, le=365)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("invoice_number")
    @classmethod
    def strip_invoice_number(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("invoice_number must not be empty")
        return cleaned

    @field_validator("taxable_value", mode="before")
    @classmethod
    def validate_taxable(cls, v: Any) -> Decimal | None:
        return _validate_money(v, allow_zero=False)

    @field_validator("gst_amount", mode="before")
    @classmethod
    def validate_gst(cls, v: Any) -> Decimal | None:
        return _validate_money(v, allow_zero=True)

    @field_validator("total_amount", mode="before")
    @classmethod
    def validate_total(cls, v: Any) -> Decimal | None:
        return _validate_money(v, allow_zero=False)


class InvoiceCancelRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("reason must not be empty")
        return cleaned


class InvoiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    buyer_id: uuid.UUID
    invoice_number: str
    invoice_date: date
    financial_year: str
    po_number: str | None
    po_date: date | None
    contract_date: date | None
    supply_date: date
    delivery_date: date | None
    activity: str
    taxable_value: Decimal
    gst_amount: Decimal
    total_amount: Decimal
    has_written_agreement: bool
    agreed_days: int | None
    notes: str | None
    supersedes_invoice_id: uuid.UUID | None
    confirmed_at: datetime | None
    confirmed_by: uuid.UUID | None
    eligibility_at_confirmation: dict[str, Any] | None
    cancelled_at: datetime | None
    cancelled_reason: str | None
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    status: str | None = None
    needs_review_warning: str | None = None
    balance_due: Decimal | None = None


class InvoiceListResponse(BaseModel):
    items: list[InvoiceResponse]
    total: int
    limit: int
    offset: int


class EligibilitySummary(BaseModel):
    eligibility: str
    reasons: list[str]


class InterestRowResponse(BaseModel):
    period_start: date
    period_end: date
    bank_rate: Decimal
    annual_rate: Decimal
    opening_balance: Decimal
    interest: Decimal
    closing_balance: Decimal
    is_partial: bool


class InterestScheduleResponse(BaseModel):
    rows: list[InterestRowResponse]
    total_interest: Decimal
    closing_balance: Decimal


class InterestWorkingRowResponse(BaseModel):
    kind: str
    line_date: date
    period_start: date | None = None
    period_end: date | None = None
    bank_rate: Decimal | None = None
    annual_rate: Decimal | None = None
    interest_bearing_base: Decimal | None = None
    amount: Decimal
    is_partial: bool | None = None
    applied_to_interest: Decimal | None = None
    applied_to_principal: Decimal | None = None
    principal_after: Decimal
    interest_unpaid_after: Decimal
    balance_after: Decimal


class OpenPromiseSummary(BaseModel):
    id: uuid.UUID
    promised_on: date
    promised_amount: Decimal | None
    status: str


class LimitationSummary(BaseModel):
    start_date: date
    expiry_date: date
    days_left: int
    status: str


class InvoiceSummaryResponse(BaseModel):
    invoice: InvoiceResponse
    as_of: date
    status: str
    eligibility: EligibilitySummary
    acceptance_date: date | None
    appointed_day: date | None
    agreed_days: int | None = None
    agreed_days_capped: bool = False
    interest_start: date | None
    interest_principal: Decimal
    interest_includes_gst: bool
    partial_period_method: str
    open_disputed_amount: Decimal
    undisputed_amount: Decimal
    reminders_paused_for_disputed_amount: bool
    open_promise: OpenPromiseSummary | None = None
    reminders_paused_reasons: list[str] = Field(default_factory=list)
    principal_remaining: Decimal
    interest_unpaid_total: Decimal
    balance_due: Decimal
    total_paid: Decimal
    verified_paid_total: Decimal
    unverified_paid_total: Decimal
    limitation: LimitationSummary | None = None
    interest_schedule: InterestScheduleResponse | None
    interest_working: list[InterestWorkingRowResponse] = Field(default_factory=list)
