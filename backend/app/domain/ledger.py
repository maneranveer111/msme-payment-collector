from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

from dateutil.relativedelta import relativedelta

from app.domain.interest import PartialPeriodMethod
from app.domain.rates import RateTable

_TWO_PLACES = Decimal("0.01")


class LedgerEventKind(str, Enum):
    PAYMENT = "PAYMENT"
    PRINCIPAL_ADJUSTMENT = "PRINCIPAL_ADJUSTMENT"
    INTEREST_WAIVER = "INTEREST_WAIVER"


class PaymentOrder(str, Enum):
    INTEREST_FIRST = "INTEREST_FIRST"  # VERIFY: default payment allocation order
    PRINCIPAL_FIRST = "PRINCIPAL_FIRST"


def format_inr(amount: Decimal) -> str:
    """Format a Decimal amount with Indian digit grouping and ₹ prefix."""
    q = amount.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
    neg = q < Decimal("0")
    s = f"{abs(q):.2f}"
    int_part, frac_part = s.split(".")
    if len(int_part) <= 3:
        grouped = int_part
    else:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        chunks: list[str] = []
        while len(rest) > 2:
            chunks.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            chunks.append(rest)
        grouped = ",".join(reversed(chunks)) + "," + last3
    prefix = "-₹" if neg else "₹"
    return f"{prefix}{grouped}.{frac_part}"


class OverpaymentError(ValueError):
    """Raised when a payment, adjustment, or waiver exceeds what the ledger can absorb."""

    def __init__(self, event_date: date, max_allowed: Decimal, message: str | None = None) -> None:
        self.event_date = event_date
        self.max_allowed = max_allowed
        super().__init__(
            message
            or f"This invoice can take at most {format_inr(max_allowed)} on {event_date.strftime('%d/%m/%Y')}."
        )


@dataclass(frozen=True)
class LedgerEvent:
    event_date: date
    amount: Decimal
    kind: LedgerEventKind
    seq: int = 0


@dataclass(frozen=True)
class LedgerLine:
    line_date: date
    kind: str
    description: str
    amount: Decimal
    principal_after: Decimal
    interest_unpaid_after: Decimal
    balance_after: Decimal
    period_start: date | None = None
    period_end: date | None = None
    bank_rate: Decimal | None = None
    annual_rate: Decimal | None = None
    interest_bearing_base: Decimal | None = None
    is_partial: bool | None = None
    applied_to_interest: Decimal | None = None
    applied_to_principal: Decimal | None = None


@dataclass(frozen=True)
class LedgerResult:
    lines: tuple[LedgerLine, ...]
    principal_remaining: Decimal
    non_interest_remaining: Decimal
    interest_capitalized_unpaid: Decimal
    interest_accrued_unpaid: Decimal
    interest_unpaid_total: Decimal
    total_interest_charged: Decimal
    total_interest_paid: Decimal
    total_payments_applied: Decimal
    balance_due: Decimal


_EVENT_SORT_PRIORITY = {
    # VERIFY: same-date event ordering
    LedgerEventKind.PRINCIPAL_ADJUSTMENT: 0,
    LedgerEventKind.INTEREST_WAIVER: 1,
    LedgerEventKind.PAYMENT: 2,
}


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _stretch_interest(
    base: Decimal,
    annual_rate: Decimal,
    days: int,
    period_len: int,
    is_complete_period: bool,
    partial_method: PartialPeriodMethod,
) -> Decimal:
    if days <= 0 or base <= Decimal("0"):
        return Decimal("0.00")
    if is_complete_period:
        return _q2(
            base * annual_rate / Decimal("100") / Decimal("12") * Decimal(days) / Decimal(period_len)
        )
    if partial_method == PartialPeriodMethod.NONE:
        return Decimal("0.00")
    if partial_method == PartialPeriodMethod.PRO_RATA_365:
        return _q2(
            base * annual_rate / Decimal("100") * Decimal(days) / Decimal("365")
        )
    if partial_method == PartialPeriodMethod.PRO_RATA_ACTUAL_PERIOD:
        return _q2(
            base * annual_rate / Decimal("100") / Decimal("12") * Decimal(days) / Decimal(period_len)
        )
    raise ValueError(f"Unsupported partial_method: {partial_method}")


def compute_ledger(
    principal: Decimal,
    non_interest_amount: Decimal,
    interest_start: date,
    as_of: date,
    rate_table: RateTable,
    events: Sequence[LedgerEvent],
    partial_method: PartialPeriodMethod = PartialPeriodMethod.PRO_RATA_ACTUAL_PERIOD,
    payment_order: PaymentOrder = PaymentOrder.INTEREST_FIRST,
) -> LedgerResult:
    """Compute chronological invoice ledger with monthly-rest compound interest.

    # VERIFY: Events dated before interest_start are clamped to interest_start.
    # At each event date inside a period, accrued stretch up to event_date - 1 is
    # crystallized into Ia (non-compounding current-period interest), then the event
    # is applied. At period end, remaining Ia is capitalized into Ic.
    """
    p = _q2(principal)
    n = _q2(non_interest_amount)
    if p < Decimal("0") or n < Decimal("0"):
        raise ValueError("principal and non_interest_amount must be non-negative")

    ic = Decimal("0.00")
    ia = Decimal("0.00")
    total_interest_charged = Decimal("0.00")
    total_interest_paid = Decimal("0.00")
    total_payments_applied = Decimal("0.00")
    lines: list[LedgerLine] = []

    def _append_line(
        line_date: date,
        kind: str,
        description: str,
        amount: Decimal,
        *,
        period_start: date | None = None,
        period_end: date | None = None,
        bank_rate: Decimal | None = None,
        annual_rate: Decimal | None = None,
        interest_bearing_base: Decimal | None = None,
        is_partial: bool | None = None,
        applied_to_interest: Decimal | None = None,
        applied_to_principal: Decimal | None = None,
    ) -> None:
        int_unpaid = ic + ia
        bal = p + n + int_unpaid
        lines.append(
            LedgerLine(
                line_date=line_date,
                kind=kind,
                description=description,
                amount=_q2(amount),
                principal_after=p,
                interest_unpaid_after=int_unpaid,
                balance_after=bal,
                period_start=period_start,
                period_end=period_end,
                bank_rate=bank_rate,
                annual_rate=annual_rate,
                interest_bearing_base=interest_bearing_base,
                is_partial=is_partial,
                applied_to_interest=applied_to_interest,
                applied_to_principal=applied_to_principal,
            )
        )

    def _apply_event(ev: LedgerEvent) -> None:
        nonlocal p, n, ic, ia, total_interest_paid, total_payments_applied
        amt = _q2(ev.amount)
        if amt <= Decimal("0"):
            raise ValueError("Event amount must be positive")

        if ev.kind == LedgerEventKind.PRINCIPAL_ADJUSTMENT:
            max_allowed = p + n
            if amt > max_allowed:
                raise OverpaymentError(ev.event_date, max_allowed)
            take_p = min(amt, p)
            p -= take_p
            rem = amt - take_p
            if rem > Decimal("0"):
                n -= rem
            _append_line(
                ev.event_date,
                ev.kind.value,
                "Principal adjustment",
                amt,
                applied_to_interest=Decimal("0.00"),
                applied_to_principal=amt,
            )
        elif ev.kind == LedgerEventKind.INTEREST_WAIVER:
            max_allowed = ic + ia
            if amt > max_allowed:
                raise OverpaymentError(ev.event_date, max_allowed)
            take_ic = min(amt, ic)
            ic -= take_ic
            rem = amt - take_ic
            if rem > Decimal("0"):
                ia -= rem
            _append_line(
                ev.event_date,
                ev.kind.value,
                "Interest waiver",
                amt,
                applied_to_interest=amt,
                applied_to_principal=Decimal("0.00"),
            )
        elif ev.kind == LedgerEventKind.PAYMENT:
            max_allowed = p + n + ic + ia
            if amt > max_allowed:
                raise OverpaymentError(ev.event_date, max_allowed)
            rem = amt
            applied_int = Decimal("0.00")
            applied_prin = Decimal("0.00")
            if payment_order == PaymentOrder.INTEREST_FIRST:
                pay_ic = min(rem, ic)
                ic -= pay_ic
                rem -= pay_ic
                pay_ia = min(rem, ia)
                ia -= pay_ia
                rem -= pay_ia
                pay_p = min(rem, p)
                p -= pay_p
                rem -= pay_p
                pay_n = Decimal("0.00")
                if rem > Decimal("0"):
                    pay_n = rem
                    n -= rem
                applied_int = pay_ic + pay_ia
                applied_prin = pay_p + pay_n
                total_interest_paid += applied_int
            elif payment_order == PaymentOrder.PRINCIPAL_FIRST:
                pay_p = min(rem, p)
                p -= pay_p
                rem -= pay_p
                pay_n = min(rem, n)
                n -= pay_n
                rem -= pay_n
                pay_ic = min(rem, ic)
                ic -= pay_ic
                rem -= pay_ic
                pay_ia = min(rem, ia)
                ia -= pay_ia
                rem -= pay_ia
                applied_int = pay_ic + pay_ia
                applied_prin = pay_p + pay_n
                total_interest_paid += applied_int
            else:
                raise ValueError(f"Unsupported payment_order: {payment_order}")
            total_payments_applied += amt
            _append_line(
                ev.event_date,
                ev.kind.value,
                "Payment applied",
                amt,
                applied_to_interest=applied_int,
                applied_to_principal=applied_prin,
            )
        else:
            raise ValueError(f"Unsupported event kind: {ev.kind}")

    # Filter out events after as_of; if as_of < interest_start apply events without interest
    if as_of < interest_start:
        early_events = [
            LedgerEvent(
                event_date=ev.event_date,
                amount=ev.amount,
                kind=ev.kind,
                seq=ev.seq,
            )
            for ev in events
            if ev.event_date <= as_of
        ]
        early_events.sort(
            key=lambda e: (e.event_date, _EVENT_SORT_PRIORITY[e.kind], e.seq)
        )
        for ev in early_events:
            _apply_event(ev)
        return LedgerResult(
            lines=tuple(lines),
            principal_remaining=p,
            non_interest_remaining=n,
            interest_capitalized_unpaid=ic,
            interest_accrued_unpaid=ia,
            interest_unpaid_total=ic + ia,
            total_interest_charged=total_interest_charged,
            total_interest_paid=total_interest_paid,
            total_payments_applied=total_payments_applied,
            balance_due=p + n + ic + ia,
        )

    normalized_events: list[LedgerEvent] = []
    for ev in events:
        if ev.event_date > as_of:
            continue
        clamped_date = interest_start if ev.event_date < interest_start else ev.event_date
        normalized_events.append(
            LedgerEvent(
                event_date=clamped_date,
                amount=ev.amount,
                kind=ev.kind,
                seq=ev.seq,
            )
        )
    normalized_events.sort(
        key=lambda e: (e.event_date, _EVENT_SORT_PRIORITY[e.kind], e.seq)
    )

    ev_idx = 0
    num_events = len(normalized_events)
    k = 0

    while True:
        period_start = interest_start + relativedelta(months=k)
        if period_start > as_of:
            break

        next_start = interest_start + relativedelta(months=k + 1)
        period_end = next_start - timedelta(days=1)
        period_len = (period_end - period_start).days + 1
        is_complete = as_of >= period_end
        effective_end = period_end if is_complete else as_of
        bank_rate = rate_table.bank_rate_on(period_start)
        annual_rate = rate_table.annual_rate_on(period_start)

        cursor = period_start
        while ev_idx < num_events and normalized_events[ev_idx].event_date <= effective_end:
            ev = normalized_events[ev_idx]
            if ev.event_date > cursor:
                days = (ev.event_date - cursor).days
                stretch_base = p + ic
                stretch_end = ev.event_date - timedelta(days=1)
                stretch_int = _stretch_interest(
                    base=stretch_base,
                    annual_rate=annual_rate,
                    days=days,
                    period_len=period_len,
                    is_complete_period=is_complete,
                    partial_method=partial_method,
                )
                if stretch_int > Decimal("0"):
                    ia += stretch_int
                    total_interest_charged += stretch_int
                    _append_line(
                        stretch_end,
                        "INTEREST",
                        f"Interest accrued ({cursor} to {stretch_end})",
                        stretch_int,
                        period_start=cursor,
                        period_end=stretch_end,
                        bank_rate=bank_rate,
                        annual_rate=annual_rate,
                        interest_bearing_base=stretch_base,
                        is_partial=not (is_complete and days == period_len),
                    )
                cursor = ev.event_date
            _apply_event(ev)
            ev_idx += 1

        if cursor <= effective_end:
            days = (effective_end - cursor).days + 1
            stretch_base = p + ic
            stretch_int = _stretch_interest(
                base=stretch_base,
                annual_rate=annual_rate,
                days=days,
                period_len=period_len,
                is_complete_period=is_complete,
                partial_method=partial_method,
            )
            if stretch_int > Decimal("0"):
                ia += stretch_int
                total_interest_charged += stretch_int
                _append_line(
                    effective_end,
                    "INTEREST",
                    f"Interest accrued ({cursor} to {effective_end})",
                    stretch_int,
                    period_start=cursor,
                    period_end=effective_end,
                    bank_rate=bank_rate,
                    annual_rate=annual_rate,
                    interest_bearing_base=stretch_base,
                    is_partial=not (is_complete and days == period_len),
                )

        if is_complete:
            ic += ia
            ia = Decimal("0.00")
            k += 1
        else:
            break

    int_unpaid_total = ic + ia
    return LedgerResult(
        lines=tuple(lines),
        principal_remaining=p,
        non_interest_remaining=n,
        interest_capitalized_unpaid=ic,
        interest_accrued_unpaid=ia,
        interest_unpaid_total=int_unpaid_total,
        total_interest_charged=total_interest_charged,
        total_interest_paid=total_interest_paid,
        total_payments_applied=total_payments_applied,
        balance_due=p + n + int_unpaid_total,
    )
