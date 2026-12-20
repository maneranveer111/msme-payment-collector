from datetime import date

import pytest

from app.domain.limitation import LimitationStatus, compute_limitation


def test_limitation_appointed_only() -> None:
    res = compute_limitation(
        appointed_day=date(2026, 9, 15),
        last_payment_date=None,
        last_acknowledgement_date=None,
        as_of=date(2027, 1, 1),
    )
    assert res.start_date == date(2026, 9, 15)
    assert res.expiry_date == date(2029, 9, 15)
    assert res.status == LimitationStatus.OK


def test_limitation_restarts_on_payment_then_acknowledgement() -> None:
    res_pay = compute_limitation(
        appointed_day=date(2026, 9, 15),
        last_payment_date=date(2027, 3, 10),
        last_acknowledgement_date=None,
        as_of=date(2028, 1, 1),
    )
    assert res_pay.start_date == date(2027, 3, 10)
    assert res_pay.expiry_date == date(2030, 3, 10)

    res_ack = compute_limitation(
        appointed_day=date(2026, 9, 15),
        last_payment_date=date(2027, 3, 10),
        last_acknowledgement_date=date(2028, 1, 1),
        as_of=date(2028, 6, 1),
    )
    assert res_ack.start_date == date(2028, 1, 1)
    assert res_ack.expiry_date == date(2031, 1, 1)


def test_limitation_warn_180_example() -> None:
    res = compute_limitation(
        appointed_day=date(2026, 9, 15),
        last_payment_date=None,
        last_acknowledgement_date=None,
        as_of=date(2029, 6, 1),
    )
    assert res.expiry_date == date(2029, 9, 15)
    assert res.days_left == 106
    assert res.status == LimitationStatus.WARN_180


@pytest.mark.parametrize(
    "days_left,expected_status",
    [
        (181, LimitationStatus.OK),
        (180, LimitationStatus.WARN_180),
        (91, LimitationStatus.WARN_180),
        (90, LimitationStatus.WARN_90),
        (31, LimitationStatus.WARN_90),
        (30, LimitationStatus.WARN_30),
        (0, LimitationStatus.WARN_30),
        (-1, LimitationStatus.EXPIRED),
    ],
)
def test_limitation_status_boundaries(
    days_left: int, expected_status: LimitationStatus
) -> None:
    from datetime import timedelta

    expiry = date(2029, 9, 15)
    as_of = expiry - timedelta(days=days_left)
    res = compute_limitation(
        appointed_day=date(2026, 9, 15),
        last_payment_date=None,
        last_acknowledgement_date=None,
        as_of=as_of,
    )
    assert res.days_left == days_left
    assert res.status == expected_status


def test_limitation_leap_day_clamps_to_feb_28() -> None:
    res = compute_limitation(
        appointed_day=date(2028, 2, 29),
        last_payment_date=None,
        last_acknowledgement_date=None,
        as_of=date(2029, 1, 1),
    )
    assert res.start_date == date(2028, 2, 29)
    assert res.expiry_date == date(2031, 2, 28)
