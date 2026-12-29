import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class DashboardTotals(BaseModel):
    principal_outstanding: Decimal
    interest_unpaid: Decimal
    balance_due: Decimal
    overdue_amount: Decimal
    due_next_7_days: Decimal
    due_next_30_days: Decimal


class AgeingBucketSummary(BaseModel):
    bucket: str
    amount: Decimal
    count: int


class ReceivedLast30Days(BaseModel):
    verified: Decimal
    unverified: Decimal
    total: Decimal


class CountAmountSummary(BaseModel):
    count: int
    amount: Decimal


class LimitationWarningItem(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str
    buyer_name: str
    expiry_date: date
    days_left: int
    status: str
    balance_due: Decimal


class BuyerDashboardRow(BaseModel):
    buyer_id: uuid.UUID
    buyer_name: str
    pending: Decimal
    overdue: Decimal
    oldest_days_overdue: int
    average_actual_delay: Decimal | None
    delay_sample_count: int
    relationship_sensitive: bool


class NeedsReviewItem(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str


class DashboardResponse(BaseModel):
    as_of: date
    truncated: bool
    totals: DashboardTotals
    ageing_buckets: list[AgeingBucketSummary]
    received_last_30_days: ReceivedLast30Days
    pending_realisation: CountAmountSummary
    open_disputes: CountAmountSummary
    promises_due_next_7_days: int
    missed_promises: int
    limitation_warnings: list[LimitationWarningItem]
    buyers: list[BuyerDashboardRow]
    expected_incoming_next_30_days: Decimal
    excluded_unknown_delay_amount: Decimal
    needs_review_count: int = 0
    needs_review: list[NeedsReviewItem] = Field(default_factory=list)
