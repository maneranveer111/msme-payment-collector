from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum

from app.domain.lifecycle import InvoiceStatus


class Step(str, Enum):
    PRE_DUE = "PRE_DUE"
    OVERDUE_1 = "OVERDUE_1"
    OVERDUE_7 = "OVERDUE_7"
    OVERDUE_15 = "OVERDUE_15"
    OVERDUE_30 = "OVERDUE_30"
    OVERDUE_60 = "OVERDUE_60"
    PROMISE_MISSED = "PROMISE_MISSED"


class Tone(str, Enum):
    POLITE = "POLITE"
    FIRM = "FIRM"
    FORMAL = "FORMAL"


class SkipCode(str, Enum):
    CANCELLED_OR_DRAFT = "CANCELLED_OR_DRAFT"
    AWAITING_ACCEPTANCE = "AWAITING_ACCEPTANCE"
    SETTLED = "SETTLED"
    WRITTEN_OFF = "WRITTEN_OFF"
    CLAIM_FILED = "CLAIM_FILED"
    OPTED_OUT = "OPTED_OUT"
    NOTHING_TO_CHASE = "NOTHING_TO_CHASE"
    PROMISE_ACTIVE = "PROMISE_ACTIVE"
    MIN_GAP = "MIN_GAP"
    NOT_DUE_YET = "NOT_DUE_YET"
    ALREADY_GENERATED = "ALREADY_GENERATED"


class PromiseStatus(str, Enum):
    OPEN = "OPEN"
    KEPT = "KEPT"
    MISSED = "MISSED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class PlannerInputs:
    as_of: date
    appointed_day: date | None
    status: InvoiceStatus
    balance_due: Decimal
    undisputed_amount: Decimal
    pending_realisation_amount: Decimal
    has_open_dispute: bool
    buyer_opted_out: bool
    relationship_sensitive: bool
    existing_steps: set[Step]
    last_generated_on: date | None
    open_promise_until: date | None
    missed_promise_ids_without_reminder: Sequence[str]
    min_gap_days: int = 5


@dataclass(frozen=True)
class PlanDecision:
    step: Step
    tone: Tone
    amount_to_chase: Decimal
    reason: str
    promise_id: str | None = None


@dataclass(frozen=True)
class SkipDecision:
    reason_code: SkipCode


# Ordered from earliest to latest scheduled step
_SCHEDULE_STEPS: tuple[tuple[Step, int, Tone], ...] = (
    (Step.PRE_DUE, -3, Tone.POLITE),
    (Step.OVERDUE_1, 1, Tone.POLITE),
    (Step.OVERDUE_7, 7, Tone.FIRM),
    (Step.OVERDUE_15, 15, Tone.FIRM),
    (Step.OVERDUE_30, 30, Tone.FORMAL),
    (Step.OVERDUE_60, 60, Tone.FORMAL),
)


def _compute_amount_to_chase(inputs: PlannerInputs) -> Decimal:
    base = (
        min(inputs.balance_due, inputs.undisputed_amount)
        if inputs.has_open_dispute
        else inputs.balance_due
    )
    return max(Decimal("0.00"), base - inputs.pending_realisation_amount)


def plan_next_reminder(inputs: PlannerInputs) -> PlanDecision | SkipDecision:
    """Pure reminder planner.

    Skip code precedence order:
    1. CANCELLED_OR_DRAFT
    2. AWAITING_ACCEPTANCE
    3. SETTLED
    4. WRITTEN_OFF
    5. CLAIM_FILED
    6. OPTED_OUT
    7. NOTHING_TO_CHASE
    (PROMISE_MISSED bypasses PROMISE_ACTIVE and MIN_GAP for its own promise)
    8. PROMISE_ACTIVE
    9. MIN_GAP
    10. NOT_DUE_YET (or no appointed_day)
    11. ALREADY_GENERATED (including when any later step already exists)
    """
    if inputs.status in (InvoiceStatus.CANCELLED, InvoiceStatus.DRAFT):
        return SkipDecision(SkipCode.CANCELLED_OR_DRAFT)
    if inputs.status == InvoiceStatus.AWAITING_ACCEPTANCE:
        return SkipDecision(SkipCode.AWAITING_ACCEPTANCE)
    if inputs.status == InvoiceStatus.SETTLED:
        return SkipDecision(SkipCode.SETTLED)
    if inputs.status == InvoiceStatus.WRITTEN_OFF:
        return SkipDecision(SkipCode.WRITTEN_OFF)
    if inputs.status == InvoiceStatus.CLAIM_FILED:
        return SkipDecision(SkipCode.CLAIM_FILED)
    if inputs.buyer_opted_out:
        return SkipDecision(SkipCode.OPTED_OUT)

    amount_to_chase = _compute_amount_to_chase(inputs)
    if amount_to_chase <= Decimal("0.00"):
        return SkipDecision(SkipCode.NOTHING_TO_CHASE)

    if inputs.missed_promise_ids_without_reminder:
        promise_id = str(inputs.missed_promise_ids_without_reminder[0])
        return PlanDecision(
            step=Step.PROMISE_MISSED,
            tone=Tone.FIRM,
            amount_to_chase=amount_to_chase,
            reason="Buyer missed a recorded payment promise",
            promise_id=promise_id,
        )

    if inputs.open_promise_until is not None and inputs.open_promise_until >= inputs.as_of:
        return SkipDecision(SkipCode.PROMISE_ACTIVE)

    if (
        inputs.last_generated_on is not None
        and (inputs.as_of - inputs.last_generated_on).days < inputs.min_gap_days
    ):
        return SkipDecision(SkipCode.MIN_GAP)

    if inputs.appointed_day is None:
        return SkipDecision(SkipCode.NOT_DUE_YET)

    days_from_due = (inputs.as_of - inputs.appointed_day).days
    delay = 7 if inputs.relationship_sensitive else 0

    eligible_idx: int | None = None
    for idx, (step, threshold, _tone) in enumerate(_SCHEDULE_STEPS):
        if step == Step.PRE_DUE:
            if not inputs.relationship_sensitive and -3 <= days_from_due <= 0:
                eligible_idx = idx
        else:
            if days_from_due >= threshold + delay:
                eligible_idx = idx

    if eligible_idx is None:
        return SkipDecision(SkipCode.NOT_DUE_YET)

    # If the eligible step or any later step already exists, skip (no backfill)
    for idx in range(eligible_idx, len(_SCHEDULE_STEPS)):
        if _SCHEDULE_STEPS[idx][0] in inputs.existing_steps:
            return SkipDecision(SkipCode.ALREADY_GENERATED)

    chosen_step, _, base_tone = _SCHEDULE_STEPS[eligible_idx]
    tone = (
        Tone.FIRM
        if (inputs.relationship_sensitive and base_tone == Tone.FORMAL)
        else base_tone
    )
    return PlanDecision(
        step=chosen_step,
        tone=tone,
        amount_to_chase=amount_to_chase,
        reason=f"Threshold met for {chosen_step.value} ({days_from_due} days from due date)",
    )


def promise_status(
    promised_on: date,
    balance_at_promise: Decimal,
    promised_amount: Decimal | None,
    paid_after_promise: Decimal,
    as_of: date,
    grace_days: int = 1,
) -> PromiseStatus:
    """Derive promise status (OPEN, KEPT, MISSED). CANCELLED is handled by caller."""
    target = promised_amount if promised_amount is not None else balance_at_promise
    if paid_after_promise >= target:
        return PromiseStatus.KEPT
    if as_of > promised_on + timedelta(days=grace_days):
        return PromiseStatus.MISSED
    return PromiseStatus.OPEN
