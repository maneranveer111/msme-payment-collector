from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum


class AgeingBucket(str, Enum):
    NOT_DUE = "NOT_DUE"
    D1_30 = "D1_30"
    D31_60 = "D31_60"
    D61_90 = "D61_90"
    D90_PLUS = "D90_PLUS"


def ageing_bucket(days_overdue: int) -> AgeingBucket:
    if days_overdue <= 0:
        return AgeingBucket.NOT_DUE
    if days_overdue <= 30:
        return AgeingBucket.D1_30
    if days_overdue <= 60:
        return AgeingBucket.D31_60
    if days_overdue <= 90:
        return AgeingBucket.D61_90
    return AgeingBucket.D90_PLUS


def average_payment_delay(
    samples: Sequence[tuple[Decimal, date, date]],
) -> Decimal | None:
    """Weighted average payment delay in days (early payments count as 0)."""
    total_weight = Decimal("0")
    weighted_sum = Decimal("0")
    for amount, effective_on, appointed_day in samples:
        if amount <= Decimal("0"):
            continue
        delay_days = max(0, (effective_on - appointed_day).days)
        total_weight += amount
        weighted_sum += amount * Decimal(delay_days)
    if total_weight <= Decimal("0"):
        return None
    return (weighted_sum / total_weight).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )


def expected_collection_date(
    appointed_day: date | None,
    avg_delay: Decimal | None,
    as_of: date,
) -> date | None:
    if appointed_day is None or avg_delay is None:
        return None
    delay_days = int(avg_delay.to_integral_value(rounding=ROUND_HALF_UP))
    projected = appointed_day + timedelta(days=delay_days)
    return max(as_of, projected)
