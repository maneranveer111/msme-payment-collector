import uuid
from datetime import date
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.matching import (
    PaymentCandidate,
    StatementCredit,
    suggest_matches,
)


def _cand(
    *,
    payment_id: uuid.UUID | None = None,
    buyer_name: str = "ABC Industries",
    mode: str = "upi",
    amount: Decimal = Decimal("10000.00"),
    on: date = date(2026, 12, 5),
    reference: str | None = None,
    cheque_number: str | None = None,
    is_verified: bool = False,
    state: str = "EFFECTIVE",
) -> PaymentCandidate:
    return PaymentCandidate(
        payment_id=payment_id or uuid.uuid4(),
        buyer_id=uuid.uuid4(),
        buyer_name=buyer_name,
        mode=mode,
        amount=amount,
        effective_or_received_on=on,
        reference=reference,
        cheque_number=cheque_number,
        is_verified=is_verified,
        state=state,
    )


def test_matching_exact_utr_amount_name_scores_90_plus() -> None:
    credit = StatementCredit(
        row_id=uuid.uuid4(),
        txn_date=date(2026, 12, 5),
        amount=Decimal("10000.00"),
        narration="UPI/123456789012/ABC Industries",
        refs=("123456789012",),
    )
    cand = _cand(reference="123456789012", buyer_name="ABC Industries", mode="upi")
    suggestions = suggest_matches(credit, [cand])
    assert len(suggestions) == 1
    assert suggestions[0].score >= 90
    assert suggestions[0].ambiguous is False


def test_matching_amount_and_name_only_scores_40_to_70() -> None:
    credit = StatementCredit(
        row_id=uuid.uuid4(),
        txn_date=date(2026, 12, 5),
        amount=Decimal("10000.00"),
        narration="PAYMENT FROM ABC INDUSTRIES",
        refs=(),
    )
    cand = _cand(buyer_name="ABC Industries", mode="neft_rtgs", on=date(2026, 12, 5))
    suggestions = suggest_matches(credit, [cand])
    assert len(suggestions) == 1
    assert 40 <= suggestions[0].score <= 70


def test_matching_amount_only_below_35() -> None:
    credit = StatementCredit(
        row_id=uuid.uuid4(),
        txn_date=date(2026, 12, 25),
        amount=Decimal("10000.00"),
        narration="MISC DEPOSIT",
        refs=(),
    )
    cand = _cand(buyer_name="Completely Different Corp", on=date(2026, 12, 1))
    suggestions = suggest_matches(credit, [cand])
    assert len(suggestions) == 1
    assert suggestions[0].score < 35


def test_matching_two_identical_payments_are_ambiguous() -> None:
    credit = StatementCredit(
        row_id=uuid.uuid4(),
        txn_date=date(2026, 12, 5),
        amount=Decimal("10000.00"),
        narration="ABC Industries",
        refs=(),
    )
    c1 = _cand(payment_id=uuid.UUID(int=1))
    c2 = _cand(payment_id=uuid.UUID(int=2))
    suggestions = suggest_matches(credit, [c1, c2])
    assert len(suggestions) == 2
    assert all(s.ambiguous for s in suggestions)


def test_matching_excludes_verified_bounced_reversed_and_amount_mismatch() -> None:
    credit = StatementCredit(
        row_id=uuid.uuid4(),
        txn_date=date(2026, 12, 5),
        amount=Decimal("10000.00"),
        narration="ABC Industries",
        refs=(),
    )
    cands = [
        _cand(is_verified=True),
        _cand(state="BOUNCED", mode="cheque"),
        _cand(state="REVERSED"),
        _cand(amount=Decimal("9999.00")),
    ]
    assert suggest_matches(credit, cands) == []


def test_matching_date_outside_window_gets_no_date_points() -> None:
    credit = StatementCredit(
        row_id=uuid.uuid4(),
        txn_date=date(2026, 12, 20),
        amount=Decimal("10000.00"),
        narration="MISC",
        refs=(),
    )
    cand = _cand(buyer_name="Zeta", on=date(2026, 12, 1))
    suggestions = suggest_matches(credit, [cand])
    assert suggestions[0].score == 0


@settings(max_examples=30)
@given(
    amt=st.decimals(min_value=Decimal("1.00"), max_value=Decimal("100000.00"), places=2),
    other_amt=st.decimals(min_value=Decimal("1.00"), max_value=Decimal("100000.00"), places=2),
    day_diff=st.integers(min_value=-20, max_value=20),
)
def test_matching_hypothesis_invariants(
    amt: Decimal, other_amt: Decimal, day_diff: int
) -> None:
    from datetime import timedelta

    base_dt = date(2026, 12, 10)
    credit = StatementCredit(
        row_id=uuid.uuid4(),
        txn_date=base_dt,
        amount=amt,
        narration="ABC Industries UPI/123456789012",
        refs=("123456789012",),
    )
    c_match = _cand(
        payment_id=uuid.UUID(int=10),
        amount=amt,
        on=base_dt + timedelta(days=day_diff),
        reference="123456789012",
    )
    c_other = _cand(
        payment_id=uuid.UUID(int=20),
        amount=amt,
        on=base_dt,
        buyer_name="Other Co",
    )
    cands = [c_match, c_other]
    if other_amt != amt:
        cands.append(_cand(payment_id=uuid.UUID(int=30), amount=other_amt))

    res1 = suggest_matches(credit, cands)
    res2 = suggest_matches(credit, list(reversed(cands)))

    assert res1 == res2
    for s in res1:
        assert 0 <= s.score <= 100
        assert s.payment_id != uuid.UUID(int=30)


def test_matching_cheque_whole_token_boundary() -> None:
    cand = _cand(mode="cheque", cheque_number="123456", reference=None)

    # Must NOT match inside E2E123456789012
    c_sub = StatementCredit(
        row_id=uuid.uuid4(),
        txn_date=date(2026, 12, 5),
        amount=Decimal("10000.00"),
        narration="NEFT E2E123456789012",
        refs=(),
    )
    res_sub = suggest_matches(c_sub, [cand])
    assert all("Reference/cheque number matches" not in r for r in res_sub[0].reasons)

    # Must match in "CHQ 123456" and "CHQ-123456-ABC"
    for nar in ("CHQ 123456", "CHQ-123456-ABC"):
        c_ok = StatementCredit(
            row_id=uuid.uuid4(),
            txn_date=date(2026, 12, 5),
            amount=Decimal("10000.00"),
            narration=nar,
            refs=(),
        )
        res_ok = suggest_matches(c_ok, [cand])
        assert any("Reference/cheque number matches" in r for r in res_ok[0].reasons)
