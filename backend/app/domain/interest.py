from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

from dateutil.relativedelta import relativedelta

from app.domain.rates import RateTable

_TWO_PLACES = Decimal("0.01")


class PartialPeriodMethod(str, Enum):
    NONE = "NONE"
    PRO_RATA_365 = "PRO_RATA_365"
    PRO_RATA_ACTUAL_PERIOD = "PRO_RATA_ACTUAL_PERIOD"  # VERIFY: default partial-month convention


@dataclass(frozen=True)
class InterestRow:
    period_start: date
    period_end: date
    bank_rate: Decimal
    annual_rate: Decimal
    opening_balance: Decimal
    interest: Decimal
    closing_balance: Decimal
    is_partial: bool


@dataclass(frozen=True)
class InterestSchedule:
    rows: tuple[InterestRow, ...]
    total_interest: Decimal
    closing_balance: Decimal


def compute_interest_schedule(
    principal: Decimal,
    interest_start_date: date,
    as_of_date: date,
    rate_table: RateTable,
    partial_method: PartialPeriodMethod = PartialPeriodMethod.PRO_RATA_ACTUAL_PERIOD,
) -> InterestSchedule:
    """Compute compound interest with monthly rests from interest_start_date through as_of_date."""
    if principal < Decimal("0"):
        raise ValueError("principal must be non-negative")

    opening = principal.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)

    if as_of_date < interest_start_date:
        return InterestSchedule(
            rows=(),
            total_interest=Decimal("0.00"),
            closing_balance=opening,
        )

    rows: list[InterestRow] = []
    total_interest = Decimal("0.00")
    k = 0

    while True:
        period_start = interest_start_date + relativedelta(months=k)
        if period_start > as_of_date:
            break

        next_start = interest_start_date + relativedelta(months=k + 1)
        period_end = next_start - timedelta(days=1)

        bank_rate = rate_table.bank_rate_on(period_start)
        annual_rate = rate_table.annual_rate_on(period_start)

        if as_of_date >= period_end:
            is_partial = False
            effective_end = period_end
            interest = (
                opening * annual_rate / Decimal("100") / Decimal("12")
            ).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
        else:
            is_partial = True
            effective_end = as_of_date
            days = (as_of_date - period_start).days + 1
            if partial_method == PartialPeriodMethod.NONE:
                interest = Decimal("0.00")
            elif partial_method == PartialPeriodMethod.PRO_RATA_365:
                interest = (
                    opening
                    * annual_rate
                    / Decimal("100")
                    * Decimal(days)
                    / Decimal("365")
                ).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
            elif partial_method == PartialPeriodMethod.PRO_RATA_ACTUAL_PERIOD:
                days_in_period = (period_end - period_start).days + 1
                interest = (
                    opening
                    * annual_rate
                    / Decimal("100")
                    / Decimal("12")
                    * Decimal(days)
                    / Decimal(days_in_period)
                ).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
            else:
                raise ValueError(f"Unsupported partial_method: {partial_method}")

        closing = opening + interest
        rows.append(
            InterestRow(
                period_start=period_start,
                period_end=effective_end,
                bank_rate=bank_rate,
                annual_rate=annual_rate,
                opening_balance=opening,
                interest=interest,
                closing_balance=closing,
                is_partial=is_partial,
            )
        )
        total_interest += interest
        opening = closing

        if is_partial:
            break
        k += 1

    return InterestSchedule(
        rows=tuple(rows),
        total_interest=total_interest,
        closing_balance=opening,
    )
