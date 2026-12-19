from datetime import date
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.interest import PartialPeriodMethod, compute_interest_schedule
from app.domain.rates import RateEntry, RateTable


def _has_at_most_2_decimals(value: Decimal) -> bool:
    return value == value.quantize(Decimal("0.01"))


def test_golden_vector_two_full_months() -> None:
    table = RateTable([RateEntry(date(2026, 12, 4), Decimal("6.25"))])
    schedule = compute_interest_schedule(
        principal=Decimal("100000.00"),
        interest_start_date=date(2026, 12, 5),
        as_of_date=date(2027, 2, 4),
        rate_table=table,
    )

    assert len(schedule.rows) == 2
    assert schedule.rows[0].annual_rate == Decimal("18.75")
    assert schedule.rows[0].interest == Decimal("1562.50")
    assert schedule.rows[0].is_partial is False

    assert schedule.rows[1].annual_rate == Decimal("18.75")
    assert schedule.rows[1].interest == Decimal("1586.91")
    assert schedule.rows[1].is_partial is False

    assert schedule.total_interest == Decimal("3149.41")
    assert schedule.closing_balance == Decimal("103149.41")


def test_rate_change_on_second_rest() -> None:
    table = RateTable(
        [
            RateEntry(date(2026, 12, 4), Decimal("6.25")),
            RateEntry(date(2027, 1, 5), Decimal("6.00")),
        ]
    )
    schedule = compute_interest_schedule(
        principal=Decimal("100000.00"),
        interest_start_date=date(2026, 12, 5),
        as_of_date=date(2027, 2, 4),
        rate_table=table,
    )

    assert len(schedule.rows) == 2
    assert schedule.rows[0].interest == Decimal("1562.50")
    assert schedule.rows[1].annual_rate == Decimal("18.00")
    assert schedule.rows[1].interest == Decimal("1523.44")
    assert schedule.closing_balance == Decimal("103085.94")


def test_partial_period_methods() -> None:
    table = RateTable([RateEntry(date(2026, 12, 4), Decimal("6.25"))])
    start = date(2026, 12, 5)
    as_of = date(2026, 12, 20)  # 16 days inclusive
    principal = Decimal("100000.00")

    s_none = compute_interest_schedule(
        principal, start, as_of, table, partial_method=PartialPeriodMethod.NONE
    )
    assert len(s_none.rows) == 1
    assert s_none.rows[0].is_partial is True
    assert s_none.rows[0].interest == Decimal("0.00")

    s_365 = compute_interest_schedule(
        principal, start, as_of, table, partial_method=PartialPeriodMethod.PRO_RATA_365
    )
    assert s_365.rows[0].interest == Decimal("821.92")

    s_actual = compute_interest_schedule(
        principal,
        start,
        as_of,
        table,
        partial_method=PartialPeriodMethod.PRO_RATA_ACTUAL_PERIOD,
    )
    assert s_actual.rows[0].interest == Decimal("806.45")


def test_month_end_anchor_no_drift_and_leap_year() -> None:
    table = RateTable([RateEntry(date(2024, 1, 1), Decimal("6.00"))])

    non_leap = compute_interest_schedule(
        Decimal("10000.00"), date(2027, 1, 31), date(2027, 4, 15), table
    )
    assert [r.period_start for r in non_leap.rows[:3]] == [
        date(2027, 1, 31),
        date(2027, 2, 28),
        date(2027, 3, 31),
    ]

    leap = compute_interest_schedule(
        Decimal("10000.00"), date(2024, 1, 31), date(2024, 4, 15), table
    )
    assert [r.period_start for r in leap.rows[:3]] == [
        date(2024, 1, 31),
        date(2024, 2, 29),
        date(2024, 3, 31),
    ]


def test_as_of_before_interest_start_returns_empty_schedule() -> None:
    table = RateTable([RateEntry(date(2026, 12, 4), Decimal("6.25"))])
    schedule = compute_interest_schedule(
        principal=Decimal("50000.00"),
        interest_start_date=date(2026, 12, 10),
        as_of_date=date(2026, 12, 9),
        rate_table=table,
    )

    assert schedule.rows == ()
    assert schedule.total_interest == Decimal("0.00")
    assert schedule.closing_balance == Decimal("50000.00")


@settings(max_examples=50)
@given(
    principal=st.decimals(
        min_value=Decimal("0.00"),
        max_value=Decimal("10000000.00"),
        places=2,
    ),
    days_offset=st.integers(min_value=-5, max_value=400),
    bank_rate=st.decimals(
        min_value=Decimal("0.00"),
        max_value=Decimal("15.00"),
        places=2,
    ),
    partial_method=st.sampled_from(list(PartialPeriodMethod)),
)
def test_interest_schedule_invariants(
    principal: Decimal,
    days_offset: int,
    bank_rate: Decimal,
    partial_method: PartialPeriodMethod,
) -> None:
    from datetime import timedelta

    start = date(2026, 1, 31)
    as_of = start + timedelta(days=days_offset)
    table = RateTable([RateEntry(date(2020, 1, 1), bank_rate)])

    s1 = compute_interest_schedule(principal, start, as_of, table, partial_method)
    s2 = compute_interest_schedule(principal, start, as_of, table, partial_method)

    assert s1 == s2
    assert isinstance(s1.total_interest, Decimal)
    assert isinstance(s1.closing_balance, Decimal)
    assert _has_at_most_2_decimals(s1.total_interest)
    assert _has_at_most_2_decimals(s1.closing_balance)
    assert s1.closing_balance == principal + s1.total_interest

    prev_closing = principal
    for row in s1.rows:
        assert isinstance(row.opening_balance, Decimal)
        assert isinstance(row.interest, Decimal)
        assert isinstance(row.closing_balance, Decimal)
        assert _has_at_most_2_decimals(row.opening_balance)
        assert _has_at_most_2_decimals(row.interest)
        assert _has_at_most_2_decimals(row.closing_balance)
        assert row.opening_balance == prev_closing
        assert row.closing_balance >= row.opening_balance
        prev_closing = row.closing_balance
