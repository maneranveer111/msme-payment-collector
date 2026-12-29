from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.interest import PartialPeriodMethod, compute_interest_schedule
from app.domain.ledger import (
    LedgerEvent,
    LedgerEventKind,
    OverpaymentError,
    PaymentOrder,
    compute_ledger,
)
from app.domain.rates import RateEntry, RateTable


def _default_rate_table() -> RateTable:
    return RateTable([RateEntry(date(2026, 12, 4), Decimal("6.25"))])


def test_l1_no_events_matches_interest_schedule() -> None:
    table = _default_rate_table()
    start = date(2026, 12, 5)
    as_of = date(2027, 2, 4)
    principal = Decimal("100000.00")

    sched = compute_interest_schedule(principal, start, as_of, table)
    ledger = compute_ledger(
        principal=principal,
        non_interest_amount=Decimal("0.00"),
        interest_start=start,
        as_of=as_of,
        rate_table=table,
        events=[],
    )

    assert ledger.total_interest_charged == sched.total_interest == Decimal("3149.41")
    assert ledger.balance_due == sched.closing_balance == Decimal("103149.41")
    assert ledger.principal_remaining == principal
    assert ledger.interest_unpaid_total == Decimal("3149.41")


@settings(max_examples=40)
@given(
    principal=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("5000000.00"), places=2),
    days_offset=st.integers(min_value=-5, max_value=200),
    bank_rate=st.decimals(min_value=Decimal("0.50"), max_value=Decimal("12.00"), places=2),
    partial_method=st.sampled_from(list(PartialPeriodMethod)),
)
def test_l1_hypothesis_matches_interest_schedule_for_all_partial_methods(
    principal: Decimal,
    days_offset: int,
    bank_rate: Decimal,
    partial_method: PartialPeriodMethod,
) -> None:
    start = date(2026, 1, 31)
    as_of = start + timedelta(days=days_offset)
    table = RateTable([RateEntry(date(2020, 1, 1), bank_rate)])

    sched = compute_interest_schedule(
        principal, start, as_of, table, partial_method=partial_method
    )
    ledger = compute_ledger(
        principal=principal,
        non_interest_amount=Decimal("0.00"),
        interest_start=start,
        as_of=as_of,
        rate_table=table,
        events=[],
        partial_method=partial_method,
    )

    assert ledger.total_interest_charged == sched.total_interest
    assert ledger.balance_due == sched.closing_balance


def test_l2_interest_first_payment_mid_period() -> None:
    table = _default_rate_table()
    ledger = compute_ledger(
        principal=Decimal("100000.00"),
        non_interest_amount=Decimal("0.00"),
        interest_start=date(2026, 12, 5),
        as_of=date(2027, 2, 4),
        rate_table=table,
        events=[LedgerEvent(date(2026, 12, 20), Decimal("20000.00"), LedgerEventKind.PAYMENT)],
        payment_order=PaymentOrder.INTEREST_FIRST,
    )

    assert ledger.principal_remaining == Decimal("80756.05")
    assert ledger.interest_unpaid_total == Decimal("1923.25")
    assert ledger.balance_due == Decimal("82679.30")
    assert ledger.total_interest_charged == Decimal("2679.30")
    assert ledger.total_interest_paid == Decimal("756.05")
    assert ledger.total_payments_applied == Decimal("20000.00")


def test_l3_principal_first_payment_mid_period() -> None:
    table = _default_rate_table()
    ledger = compute_ledger(
        principal=Decimal("100000.00"),
        non_interest_amount=Decimal("0.00"),
        interest_start=date(2026, 12, 5),
        as_of=date(2027, 2, 4),
        rate_table=table,
        events=[LedgerEvent(date(2026, 12, 20), Decimal("20000.00"), LedgerEventKind.PAYMENT)],
        payment_order=PaymentOrder.PRINCIPAL_FIRST,
    )

    assert ledger.principal_remaining == Decimal("80000.00")
    assert ledger.interest_unpaid_total == Decimal("2673.10")
    assert ledger.balance_due == Decimal("82673.10")


def test_l4_principal_adjustment_on_interest_start() -> None:
    table = _default_rate_table()
    ledger = compute_ledger(
        principal=Decimal("100000.00"),
        non_interest_amount=Decimal("0.00"),
        interest_start=date(2026, 12, 5),
        as_of=date(2027, 1, 4),
        rate_table=table,
        events=[
            LedgerEvent(
                date(2026, 12, 5),
                Decimal("10000.00"),
                LedgerEventKind.PRINCIPAL_ADJUSTMENT,
            )
        ],
    )

    assert ledger.principal_remaining == Decimal("90000.00")
    assert ledger.total_interest_charged == Decimal("1406.25")
    assert ledger.balance_due == Decimal("91406.25")


def test_l5_payment_before_interest_start_clamped() -> None:
    table = _default_rate_table()
    ledger = compute_ledger(
        principal=Decimal("100000.00"),
        non_interest_amount=Decimal("0.00"),
        interest_start=date(2026, 12, 5),
        as_of=date(2027, 1, 4),
        rate_table=table,
        events=[
            LedgerEvent(date(2026, 11, 1), Decimal("30000.00"), LedgerEventKind.PAYMENT)
        ],
    )

    assert ledger.principal_remaining == Decimal("70000.00")
    assert ledger.total_interest_charged == Decimal("1093.75")
    assert ledger.balance_due == Decimal("71093.75")


def test_l6_payment_on_interest_start_zero_day_stretch() -> None:
    table = _default_rate_table()
    ledger = compute_ledger(
        principal=Decimal("100000.00"),
        non_interest_amount=Decimal("0.00"),
        interest_start=date(2026, 12, 5),
        as_of=date(2027, 1, 4),
        rate_table=table,
        events=[
            LedgerEvent(date(2026, 12, 5), Decimal("10000.00"), LedgerEventKind.PAYMENT)
        ],
    )
    assert ledger.principal_remaining == Decimal("90000.00")
    assert ledger.total_interest_charged == Decimal("1406.25")


def test_l7_overpayment_adjustment_overflow_and_events_after_as_of_ignored() -> None:
    table = _default_rate_table()
    with pytest.raises(OverpaymentError) as exc_info:
        compute_ledger(
            principal=Decimal("100000.00"),
            non_interest_amount=Decimal("0.00"),
            interest_start=date(2026, 12, 5),
            as_of=date(2027, 1, 4),
            rate_table=table,
            events=[
                LedgerEvent(date(2026, 12, 5), Decimal("100000.01"), LedgerEventKind.PAYMENT)
            ],
        )
    assert exc_info.value.max_allowed == Decimal("100000.00")
    assert exc_info.value.event_date == date(2026, 12, 5)

    with pytest.raises(OverpaymentError) as exc_adj:
        compute_ledger(
            principal=Decimal("100000.00"),
            non_interest_amount=Decimal("0.00"),
            interest_start=date(2026, 12, 5),
            as_of=date(2027, 1, 4),
            rate_table=table,
            events=[
                LedgerEvent(
                    date(2026, 12, 5),
                    Decimal("100000.01"),
                    LedgerEventKind.PRINCIPAL_ADJUSTMENT,
                )
            ],
        )
    assert exc_adj.value.max_allowed == Decimal("100000.00")

    # Events after as_of ignored
    ignored = compute_ledger(
        principal=Decimal("100000.00"),
        non_interest_amount=Decimal("0.00"),
        interest_start=date(2026, 12, 5),
        as_of=date(2027, 1, 4),
        rate_table=table,
        events=[
            LedgerEvent(date(2027, 1, 5), Decimal("50000.00"), LedgerEventKind.PAYMENT)
        ],
    )
    assert ignored.total_payments_applied == Decimal("0.00")
    assert ignored.balance_due == Decimal("101562.50")


def test_l8_non_interest_amount_does_not_accrue_and_paid_last() -> None:
    table = _default_rate_table()
    ledger = compute_ledger(
        principal=Decimal("82000.00"),
        non_interest_amount=Decimal("18000.00"),
        interest_start=date(2026, 12, 5),
        as_of=date(2027, 1, 4),
        rate_table=table,
        events=[
            LedgerEvent(date(2027, 1, 4), Decimal("50000.00"), LedgerEventKind.PAYMENT)
        ],
        payment_order=PaymentOrder.INTEREST_FIRST,
    )
    # 82000 * 18.75% / 12 = 1281.25
    assert ledger.non_interest_remaining == Decimal("18000.00")
    assert ledger.total_interest_charged > Decimal("0.00")
    assert ledger.balance_due == (
        ledger.principal_remaining
        + ledger.non_interest_remaining
        + ledger.interest_unpaid_total
    )


def test_l9_interest_waiver_leaves_only_principal() -> None:
    table = _default_rate_table()
    ledger = compute_ledger(
        principal=Decimal("100000.00"),
        non_interest_amount=Decimal("0.00"),
        interest_start=date(2026, 12, 5),
        as_of=date(2027, 1, 4),
        rate_table=table,
        events=[
            LedgerEvent(
                date(2027, 1, 4),
                Decimal("1512.10"),
                LedgerEventKind.INTEREST_WAIVER,
            )
        ],
    )
    assert ledger.principal_remaining == Decimal("100000.00")
    # Remaining interest accrued only for 4 Jan (1 day of 31): 50.40
    assert ledger.interest_unpaid_total == Decimal("50.40")

    # Full waiver on 2027-01-05 (after period 1 rest has capitalized 1562.50)
    full_waive = compute_ledger(
        principal=Decimal("100000.00"),
        non_interest_amount=Decimal("0.00"),
        interest_start=date(2026, 12, 5),
        as_of=date(2027, 1, 5),
        rate_table=table,
        partial_method=PartialPeriodMethod.NONE,
        events=[
            LedgerEvent(
                date(2027, 1, 5),
                Decimal("1562.50"),
                LedgerEventKind.INTEREST_WAIVER,
            )
        ],
    )
    assert full_waive.interest_unpaid_total == Decimal("0.00")
    assert full_waive.balance_due == Decimal("100000.00")


def test_l10_rate_change_mid_run_with_payment_in_period_1() -> None:
    table = RateTable(
        [
            RateEntry(date(2026, 12, 4), Decimal("6.25")),
            RateEntry(date(2027, 1, 5), Decimal("6.00")),
        ]
    )
    ledger = compute_ledger(
        principal=Decimal("100000.00"),
        non_interest_amount=Decimal("0.00"),
        interest_start=date(2026, 12, 5),
        as_of=date(2027, 2, 4),
        rate_table=table,
        events=[
            LedgerEvent(date(2026, 12, 20), Decimal("20000.00"), LedgerEventKind.PAYMENT)
        ],
    )
    # Period 2 base = 81407.31 at 18.00% annual / 12 = 1.50% -> 1221.11
    assert ledger.total_interest_charged == Decimal("756.05") + Decimal("651.26") + Decimal("1221.11")
    assert ledger.balance_due == Decimal("80756.05") + Decimal("651.26") + Decimal("1221.11")


@settings(max_examples=40)
@given(
    principal=st.decimals(min_value=Decimal("1000.00"), max_value=Decimal("500000.00"), places=2),
    non_interest=st.decimals(min_value=Decimal("0.00"), max_value=Decimal("50000.00"), places=2),
    pay_amt=st.decimals(min_value=Decimal("0.00"), max_value=Decimal("500.00"), places=2),
    adj_amt=st.decimals(min_value=Decimal("0.00"), max_value=Decimal("200.00"), places=2),
    pay_offset=st.integers(min_value=-10, max_value=60),
    order=st.sampled_from(list(PaymentOrder)),
    partial=st.sampled_from(list(PartialPeriodMethod)),
)
def test_l11_hypothesis_conservation_invariants(
    principal: Decimal,
    non_interest: Decimal,
    pay_amt: Decimal,
    adj_amt: Decimal,
    pay_offset: int,
    order: PaymentOrder,
    partial: PartialPeriodMethod,
) -> None:
    start = date(2026, 12, 5)
    as_of = date(2027, 2, 10)
    table = _default_rate_table()
    events = []
    if adj_amt > 0:
        events.append(LedgerEvent(start, adj_amt, LedgerEventKind.PRINCIPAL_ADJUSTMENT, seq=1))
    if pay_amt > 0:
        events.append(LedgerEvent(start + timedelta(days=pay_offset), pay_amt, LedgerEventKind.PAYMENT, seq=2))

    r1 = compute_ledger(principal, non_interest, start, as_of, table, events, partial, order)
    r2 = compute_ledger(principal, non_interest, start, as_of, table, events, partial, order)

    assert r1 == r2
    assert r1.balance_due >= Decimal("0.00")
    assert r1.balance_due == (
        principal
        + non_interest
        + r1.total_interest_charged
        - r1.total_payments_applied
        - adj_amt
    )
    for val in (
        r1.principal_remaining,
        r1.non_interest_remaining,
        r1.interest_capitalized_unpaid,
        r1.interest_accrued_unpaid,
        r1.interest_unpaid_total,
        r1.total_interest_charged,
        r1.total_interest_paid,
        r1.total_payments_applied,
        r1.balance_due,
    ):
        assert isinstance(val, Decimal)
        assert val == val.quantize(Decimal("0.01"))


def test_bug1_payoff_independent_of_as_of() -> None:
    table = _default_rate_table()
    start = date(2026, 12, 5)
    principal = Decimal("100000.00")

    payoff = compute_ledger(
        principal=principal,
        non_interest_amount=Decimal("0.00"),
        interest_start=start,
        as_of=date(2026, 12, 19),
        rate_table=table,
        events=[],
        payment_order=PaymentOrder.INTEREST_FIRST,
    ).balance_due

    ev = LedgerEvent(date(2026, 12, 20), payoff, LedgerEventKind.PAYMENT)
    for check_date in (
        date(2026, 12, 20),
        date(2026, 12, 31),
        date(2027, 1, 4),
        date(2027, 1, 10),
        date(2027, 3, 1),
    ):
        res = compute_ledger(
            principal=principal,
            non_interest_amount=Decimal("0.00"),
            interest_start=start,
            as_of=check_date,
            rate_table=table,
            events=[ev],
            payment_order=PaymentOrder.INTEREST_FIRST,
        )
        assert res.balance_due == Decimal("0.00"), f"Failed at as_of={check_date}"


@settings(max_examples=40)
@given(
    principal=st.decimals(min_value=Decimal("1000.00"), max_value=Decimal("500000.00"), places=2),
    bank_rate=st.decimals(min_value=Decimal("1.00"), max_value=Decimal("10.00"), places=2),
    start_day=st.integers(min_value=1, max_value=28),
    ev_offset=st.integers(min_value=0, max_value=45),
    pay_amt=st.decimals(min_value=Decimal("1.00"), max_value=Decimal("900.00"), places=2),
    x_offset=st.integers(min_value=0, max_value=60),
    y_extra=st.integers(min_value=0, max_value=60),
    order=st.sampled_from(list(PaymentOrder)),
)
def test_bug1_hypothesis_as_of_monotonic_prefix(
    principal: Decimal,
    bank_rate: Decimal,
    start_day: int,
    ev_offset: int,
    pay_amt: Decimal,
    x_offset: int,
    y_extra: int,
    order: PaymentOrder,
) -> None:
    start = date(2026, 11, start_day)
    table = RateTable([RateEntry(date(2020, 1, 1), bank_rate)])
    ev_date = start + timedelta(days=ev_offset)
    events = [LedgerEvent(ev_date, pay_amt, LedgerEventKind.PAYMENT, seq=1)]
    x = start + timedelta(days=x_offset)
    y = x + timedelta(days=y_extra)

    # Event accepted at its own date must be accepted at every later as_of
    compute_ledger(principal, Decimal("0.00"), start, ev_date, table, events, payment_order=order)
    res_x = compute_ledger(principal, Decimal("0.00"), start, x, table, events, payment_order=order)
    res_y = compute_ledger(principal, Decimal("0.00"), start, y, table, events, payment_order=order)

    # All non-open lines strictly before x (and all event lines <= x) are identical
    lines_x = [
        ln for ln in res_x.lines
        if ln.line_date <= x and (ln.line_date < x or ln.kind != "INTEREST")
    ]
    lines_y_prefix = [
        ln for ln in res_y.lines
        if ln.line_date <= x and (ln.line_date < x or ln.kind != "INTEREST")
    ]
    assert lines_x == lines_y_prefix


def test_bug2_early_payments_before_interest_start() -> None:
    table = _default_rate_table()
    start = date(2026, 12, 5)
    principal = Decimal("100000.00")

    # Full early payment on 2026-11-20 -> 0.00 at 2026-12-01 and 2027-02-04 with 0 interest
    full_ev = [LedgerEvent(date(2026, 11, 20), Decimal("100000.00"), LedgerEventKind.PAYMENT)]
    r_before = compute_ledger(principal, Decimal("0.00"), start, date(2026, 12, 1), table, full_ev)
    assert r_before.balance_due == Decimal("0.00")
    assert len(r_before.lines) == 1
    assert r_before.lines[0].amount == Decimal("100000.00")

    r_after = compute_ledger(principal, Decimal("0.00"), start, date(2027, 2, 4), table, full_ev)
    assert r_after.balance_due == Decimal("0.00")
    assert r_after.total_interest_charged == Decimal("0.00")

    # Partial early payment reduces principal and later interest base
    part_ev = [LedgerEvent(date(2026, 11, 20), Decimal("40000.00"), LedgerEventKind.PAYMENT)]
    r_part_before = compute_ledger(principal, Decimal("0.00"), start, date(2026, 12, 1), table, part_ev)
    assert r_part_before.balance_due == Decimal("60000.00")
    assert r_part_before.principal_remaining == Decimal("60000.00")

    r_part_later = compute_ledger(principal, Decimal("0.00"), start, date(2027, 1, 4), table, part_ev)
    assert r_part_later.total_interest_charged == Decimal("937.50")  # 60000 * 18.75% / 12

    # Overpayment before interest_start raises OverpaymentError
    over_ev = [LedgerEvent(date(2026, 11, 20), Decimal("100000.01"), LedgerEventKind.PAYMENT)]
    with pytest.raises(OverpaymentError):
        compute_ledger(principal, Decimal("0.00"), start, date(2026, 12, 1), table, over_ev)

    # Event dated after as_of is ignored
    future_ev = [LedgerEvent(date(2026, 12, 2), Decimal("50000.00"), LedgerEventKind.PAYMENT)]
    r_fut = compute_ledger(principal, Decimal("0.00"), start, date(2026, 12, 1), table, future_ev)
    assert r_fut.balance_due == Decimal("100000.00")
    assert r_fut.lines == ()
