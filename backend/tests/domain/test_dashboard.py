from datetime import date
from decimal import Decimal

import pytest

from app.domain.dashboard import (
    AgeingBucket,
    ageing_bucket,
    average_payment_delay,
    expected_collection_date,
)


@pytest.mark.parametrize(
    "days_overdue,expected",
    [
        (-5, AgeingBucket.NOT_DUE),
        (0, AgeingBucket.NOT_DUE),
        (1, AgeingBucket.D1_30),
        (30, AgeingBucket.D1_30),
        (31, AgeingBucket.D31_60),
        (60, AgeingBucket.D31_60),
        (61, AgeingBucket.D61_90),
        (90, AgeingBucket.D61_90),
        (91, AgeingBucket.D90_PLUS),
    ],
)
def test_ageing_bucket_boundaries(days_overdue: int, expected: AgeingBucket) -> None:
    assert ageing_bucket(days_overdue) == expected


def test_average_payment_delay() -> None:
    assert average_payment_delay([]) is None

    # Single late payment: 20 days
    assert average_payment_delay(
        [(Decimal("50000.00"), date(2026, 10, 5), date(2026, 9, 15))]
    ) == Decimal("20.0")

    # Early payment counts as 0 delay
    assert average_payment_delay(
        [(Decimal("50000.00"), date(2026, 9, 10), date(2026, 9, 15))]
    ) == Decimal("0.0")

    # Weighted: (100000, 10 days) and (50000, 40 days) -> 20.0
    assert average_payment_delay(
        [
            (Decimal("100000.00"), date(2026, 9, 25), date(2026, 9, 15)),
            (Decimal("50000.00"), date(2026, 10, 25), date(2026, 9, 15)),
        ]
    ) == Decimal("20.0")


def test_expected_collection_date() -> None:
    assert expected_collection_date(date(2026, 9, 15), None, date(2026, 9, 20)) is None
    assert (
        expected_collection_date(
            date(2026, 9, 15), Decimal("20.0"), date(2026, 9, 20)
        )
        == date(2026, 10, 5)
    )
    # Clamps to as_of when projected date is in the past
    assert (
        expected_collection_date(
            date(2026, 9, 15), Decimal("10.0"), date(2026, 10, 1)
        )
        == date(2026, 10, 1)
    )
