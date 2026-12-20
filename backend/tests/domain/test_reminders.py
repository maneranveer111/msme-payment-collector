from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.lifecycle import InvoiceStatus
from app.domain.reminders import (
    PlanDecision,
    PlannerInputs,
    PromiseStatus,
    SkipCode,
    SkipDecision,
    Step,
    Tone,
    plan_next_reminder,
    promise_status,
)


def _base_inputs(**overrides) -> PlannerInputs:
    defaults = dict(
        as_of=date(2026, 9, 16),
        appointed_day=date(2026, 9, 15),
        status=InvoiceStatus.OVERDUE,
        balance_due=Decimal("10000.00"),
        undisputed_amount=Decimal("10000.00"),
        pending_realisation_amount=Decimal("0.00"),
        has_open_dispute=False,
        buyer_opted_out=False,
        relationship_sensitive=False,
        existing_steps=set(),
        last_generated_on=None,
        open_promise_until=None,
        missed_promise_ids_without_reminder=[],
        min_gap_days=5,
    )
    defaults.update(overrides)
    return PlannerInputs(**defaults)


@pytest.mark.parametrize(
    "as_of,expected",
    [
        # D = 2026-09-15
        (date(2026, 9, 11), SkipDecision(SkipCode.NOT_DUE_YET)),  # D - 4
        (date(2026, 9, 12), (Step.PRE_DUE, Tone.POLITE)),  # D - 3
        (date(2026, 9, 15), (Step.PRE_DUE, Tone.POLITE)),  # D
        (date(2026, 9, 16), (Step.OVERDUE_1, Tone.POLITE)),  # D + 1
        (date(2026, 9, 21), (Step.OVERDUE_1, Tone.POLITE)),  # D + 6 (before OVERDUE_7)
        (date(2026, 9, 22), (Step.OVERDUE_7, Tone.FIRM)),  # D + 7
        (date(2026, 9, 29), (Step.OVERDUE_7, Tone.FIRM)),  # D + 14
        (date(2026, 9, 30), (Step.OVERDUE_15, Tone.FIRM)),  # D + 15
        (date(2026, 10, 14), (Step.OVERDUE_15, Tone.FIRM)),  # D + 29
        (date(2026, 10, 15), (Step.OVERDUE_30, Tone.FORMAL)),  # D + 30
        (date(2026, 11, 13), (Step.OVERDUE_30, Tone.FORMAL)),  # D + 59
        (date(2026, 11, 14), (Step.OVERDUE_60, Tone.FORMAL)),  # D + 60
    ],
)
def test_step_thresholds_standard_buyer(as_of: date, expected) -> None:
    status = (
        InvoiceStatus.ACCEPTED_NOT_DUE
        if as_of <= date(2026, 9, 15)
        else InvoiceStatus.OVERDUE
    )
    res = plan_next_reminder(_base_inputs(as_of=as_of, status=status))
    if isinstance(expected, SkipDecision):
        assert res == expected
    else:
        assert isinstance(res, PlanDecision)
        assert (res.step, res.tone) == expected


@pytest.mark.parametrize(
    "as_of,expected",
    [
        # Sensitive buyer: no PRE_DUE, +7d delay on every overdue threshold, FORMAL downgraded to FIRM
        (date(2026, 9, 15), SkipDecision(SkipCode.NOT_DUE_YET)),  # D
        (date(2026, 9, 22), SkipDecision(SkipCode.NOT_DUE_YET)),  # D + 7 (1 + 7 = 8 needed)
        (date(2026, 9, 23), (Step.OVERDUE_1, Tone.POLITE)),  # D + 8
        (date(2026, 9, 29), (Step.OVERDUE_7, Tone.FIRM)),  # D + 14 (7 + 7)
        (date(2026, 10, 7), (Step.OVERDUE_15, Tone.FIRM)),  # D + 22 (15 + 7)
        (date(2026, 10, 22), (Step.OVERDUE_30, Tone.FIRM)),  # D + 37 (30 + 7, FORMAL -> FIRM)
        (date(2026, 11, 21), (Step.OVERDUE_60, Tone.FIRM)),  # D + 67 (60 + 7, FORMAL -> FIRM)
    ],
)
def test_step_thresholds_relationship_sensitive_buyer(as_of: date, expected) -> None:
    status = (
        InvoiceStatus.ACCEPTED_NOT_DUE
        if as_of <= date(2026, 9, 15)
        else InvoiceStatus.OVERDUE
    )
    res = plan_next_reminder(
        _base_inputs(as_of=as_of, status=status, relationship_sensitive=True)
    )
    if isinstance(expected, SkipDecision):
        assert res == expected
    else:
        assert isinstance(res, PlanDecision)
        assert (res.step, res.tone) == expected


def test_skip_codes_and_precedence() -> None:
    # 1. CANCELLED_OR_DRAFT beats all
    assert plan_next_reminder(
        _base_inputs(status=InvoiceStatus.DRAFT, buyer_opted_out=True)
    ) == SkipDecision(SkipCode.CANCELLED_OR_DRAFT)
    assert plan_next_reminder(
        _base_inputs(status=InvoiceStatus.CANCELLED, buyer_opted_out=True)
    ) == SkipDecision(SkipCode.CANCELLED_OR_DRAFT)

    # 2. AWAITING_ACCEPTANCE beats OPTED_OUT / SETTLED
    assert plan_next_reminder(
        _base_inputs(status=InvoiceStatus.AWAITING_ACCEPTANCE, buyer_opted_out=True)
    ) == SkipDecision(SkipCode.AWAITING_ACCEPTANCE)

    # 3. SETTLED beats OPTED_OUT
    assert plan_next_reminder(
        _base_inputs(status=InvoiceStatus.SETTLED, buyer_opted_out=True)
    ) == SkipDecision(SkipCode.SETTLED)

    # 3b. WRITTEN_OFF and CLAIM_FILED beat OPTED_OUT
    assert plan_next_reminder(
        _base_inputs(status=InvoiceStatus.WRITTEN_OFF, buyer_opted_out=True)
    ) == SkipDecision(SkipCode.WRITTEN_OFF)
    assert plan_next_reminder(
        _base_inputs(status=InvoiceStatus.CLAIM_FILED, buyer_opted_out=True)
    ) == SkipDecision(SkipCode.CLAIM_FILED)

    # 4. OPTED_OUT beats NOTHING_TO_CHASE
    assert plan_next_reminder(
        _base_inputs(buyer_opted_out=True, balance_due=Decimal("0.00"))
    ) == SkipDecision(SkipCode.OPTED_OUT)

    # 5. NOTHING_TO_CHASE (covered by pending cheque or dispute)
    assert plan_next_reminder(
        _base_inputs(pending_realisation_amount=Decimal("10000.00"))
    ) == SkipDecision(SkipCode.NOTHING_TO_CHASE)

    # Partial dispute chases only undisputed amount
    disp = plan_next_reminder(
        _base_inputs(
            has_open_dispute=True,
            balance_due=Decimal("10000.00"),
            undisputed_amount=Decimal("4000.00"),
            pending_realisation_amount=Decimal("1000.00"),
        )
    )
    assert isinstance(disp, PlanDecision)
    assert disp.amount_to_chase == Decimal("3000.00")

    # 6. PROMISE_ACTIVE beats MIN_GAP
    assert plan_next_reminder(
        _base_inputs(
            open_promise_until=date(2026, 9, 20),
            last_generated_on=date(2026, 9, 15),
        )
    ) == SkipDecision(SkipCode.PROMISE_ACTIVE)

    # 7. MIN_GAP
    assert plan_next_reminder(
        _base_inputs(
            as_of=date(2026, 9, 19),
            last_generated_on=date(2026, 9, 15),
            min_gap_days=5,
        )
    ) == SkipDecision(SkipCode.MIN_GAP)

    # 8. ALREADY_GENERATED
    assert plan_next_reminder(
        _base_inputs(
            as_of=date(2026, 9, 22),
            existing_steps={Step.OVERDUE_7},
        )
    ) == SkipDecision(SkipCode.ALREADY_GENERATED)


def test_no_backfill_when_later_step_already_exists() -> None:
    res = plan_next_reminder(
        _base_inputs(
            as_of=date(2026, 9, 30),
            existing_steps={Step.OVERDUE_15},
        )
    )
    assert res == SkipDecision(SkipCode.ALREADY_GENERATED)


def test_promise_missed_bypasses_promise_active_and_min_gap() -> None:
    res = plan_next_reminder(
        _base_inputs(
            as_of=date(2026, 9, 20),
            open_promise_until=date(2026, 9, 25),
            last_generated_on=date(2026, 9, 19),
            missed_promise_ids_without_reminder=["p-1"],
        )
    )
    assert isinstance(res, PlanDecision)
    assert res.step == Step.PROMISE_MISSED
    assert res.tone == Tone.FIRM
    assert res.promise_id == "p-1"


def test_promise_status_branches_and_grace_boundary() -> None:
    # Kept when paid >= promised_amount
    assert (
        promise_status(
            promised_on=date(2026, 9, 20),
            balance_at_promise=Decimal("10000.00"),
            promised_amount=Decimal("5000.00"),
            paid_after_promise=Decimal("5000.00"),
            as_of=date(2026, 9, 25),
        )
        == PromiseStatus.KEPT
    )
    # Kept when promised_amount is None and paid >= balance_at_promise
    assert (
        promise_status(
            promised_on=date(2026, 9, 20),
            balance_at_promise=Decimal("10000.00"),
            promised_amount=None,
            paid_after_promise=Decimal("10000.00"),
            as_of=date(2026, 9, 25),
        )
        == PromiseStatus.KEPT
    )
    # Within grace (promised_on + 1 day) -> still OPEN
    assert (
        promise_status(
            promised_on=date(2026, 9, 20),
            balance_at_promise=Decimal("10000.00"),
            promised_amount=Decimal("5000.00"),
            paid_after_promise=Decimal("0.00"),
            as_of=date(2026, 9, 21),
            grace_days=1,
        )
        == PromiseStatus.OPEN
    )
    # Past grace -> MISSED
    assert (
        promise_status(
            promised_on=date(2026, 9, 20),
            balance_at_promise=Decimal("10000.00"),
            promised_amount=Decimal("5000.00"),
            paid_after_promise=Decimal("0.00"),
            as_of=date(2026, 9, 22),
            grace_days=1,
        )
        == PromiseStatus.MISSED
    )


@settings(max_examples=40)
@given(
    days_offset=st.integers(min_value=-10, max_value=100),
    balance=st.decimals(min_value=Decimal("0.00"), max_value=Decimal("500000.00"), places=2),
    undisputed=st.decimals(min_value=Decimal("0.00"), max_value=Decimal("500000.00"), places=2),
    pending=st.decimals(min_value=Decimal("0.00"), max_value=Decimal("500000.00"), places=2),
    existing=st.sets(st.sampled_from([s for s in Step if s != Step.PROMISE_MISSED])),
    sensitive=st.booleans(),
)
def test_planner_hypothesis_invariants(
    days_offset: int,
    balance: Decimal,
    undisputed: Decimal,
    pending: Decimal,
    existing: set[Step],
    sensitive: bool,
) -> None:
    from datetime import timedelta

    app_day = date(2026, 9, 15)
    as_of = app_day + timedelta(days=days_offset)
    status = InvoiceStatus.ACCEPTED_NOT_DUE if days_offset <= 0 else InvoiceStatus.OVERDUE
    inp = _base_inputs(
        as_of=as_of,
        appointed_day=app_day,
        status=status,
        balance_due=balance,
        undisputed_amount=undisputed,
        pending_realisation_amount=pending,
        existing_steps=existing,
        relationship_sensitive=sensitive,
    )
    r1 = plan_next_reminder(inp)
    r2 = plan_next_reminder(inp)
    assert r1 == r2
    if isinstance(r1, PlanDecision):
        assert r1.step not in existing
        assert r1.amount_to_chase >= Decimal("0.00")
