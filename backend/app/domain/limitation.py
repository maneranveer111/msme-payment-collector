from dataclasses import dataclass
from datetime import date
from enum import Enum

from dateutil.relativedelta import relativedelta


class LimitationStatus(str, Enum):
    OK = "OK"
    WARN_180 = "WARN_180"
    WARN_90 = "WARN_90"
    WARN_30 = "WARN_30"
    EXPIRED = "EXPIRED"


@dataclass(frozen=True)
class LimitationResult:
    start_date: date
    expiry_date: date
    days_left: int
    status: LimitationStatus


def compute_limitation(
    appointed_day: date,
    last_payment_date: date | None,
    last_acknowledgement_date: date | None,
    as_of: date,
    years: int = 3,
) -> LimitationResult:
    """Compute statutory limitation window from appointed day, payments, and acknowledgements.

    # VERIFY with a lawyer: when the limitation clock starts and restarts
    """
    candidates = [
        d
        for d in (appointed_day, last_payment_date, last_acknowledgement_date)
        if d is not None
    ]
    start_date = max(candidates)
    expiry_date = start_date + relativedelta(years=years)
    days_left = (expiry_date - as_of).days

    if days_left > 180:
        status = LimitationStatus.OK
    elif days_left >= 91:
        status = LimitationStatus.WARN_180
    elif days_left >= 31:
        status = LimitationStatus.WARN_90
    elif days_left >= 0:
        status = LimitationStatus.WARN_30
    else:
        status = LimitationStatus.EXPIRED

    return LimitationResult(
        start_date=start_date,
        expiry_date=expiry_date,
        days_left=days_left,
        status=status,
    )
