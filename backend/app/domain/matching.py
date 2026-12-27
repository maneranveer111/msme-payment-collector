import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from rapidfuzz import fuzz


@dataclass(frozen=True)
class StatementCredit:
    row_id: uuid.UUID
    txn_date: date
    amount: Decimal
    narration: str
    refs: tuple[str, ...]


@dataclass(frozen=True)
class PaymentCandidate:
    payment_id: uuid.UUID
    buyer_id: uuid.UUID
    buyer_name: str
    mode: str
    amount: Decimal
    effective_or_received_on: date
    reference: str | None
    cheque_number: str | None
    is_verified: bool
    state: str


@dataclass(frozen=True)
class Suggestion:
    payment_id: uuid.UUID
    score: int
    reasons: tuple[str, ...]
    ambiguous: bool


_ELIGIBLE_STATES = {"EFFECTIVE", "DEPOSITED", "RECEIVED"}


def _contains_token(narration_upper: str, token_upper: str) -> bool:
    return bool(
        re.search(rf"(?<![A-Z0-9]){re.escape(token_upper)}(?![A-Z0-9])", narration_upper)
    )


def suggest_matches(
    credit: StatementCredit, candidates: Sequence[PaymentCandidate]
) -> list[Suggestion]:
    """Score and rank unverified payment candidates against a statement credit row.

    # VERIFY: Scoring weights:
    - Reference match (UTR/cheque equals payment.reference or cheque_number, or appears in narration): +50
    - Date proximity (txn_date - payment_date in [-2, +7] days): up to +20 (20 at 0 days, scaled linearly)
    - Buyer name fuzzy match (rapidfuzz token_set_ratio >= 60): scaled to +30
    - Mode compatibility (UPI narration with upi mode, CHQ/CLG narration with cheque mode): +5
    Total capped at 100. Ambiguous if >=2 candidates tie for top score or top two differ by < 10.
    """
    scored: list[tuple[int, uuid.UUID, tuple[str, ...]]] = []
    narration_upper = credit.narration.upper()
    refs_upper = {r.upper() for r in credit.refs if r}

    for cand in candidates:
        if cand.amount != credit.amount:
            continue
        if cand.is_verified:
            continue
        if cand.state not in _ELIGIBLE_STATES:
            continue

        score = 0
        reasons: list[str] = []

        # 1. Reference match (+50)
        ref_matched = False
        for cand_ref in (cand.reference, cand.cheque_number):
            if cand_ref and cand_ref.strip():
                cr = cand_ref.strip().upper()
                if cr in refs_upper or _contains_token(narration_upper, cr):
                    ref_matched = True
                    break
        if ref_matched:
            score += 50
            reasons.append("Reference/cheque number matches statement")

        # 2. Date proximity (-2..+7 days -> up to +20)
        delta = (credit.txn_date - cand.effective_or_received_on).days
        if -2 <= delta <= 7:
            dist = abs(delta)
            date_pts = max(2, round(20 * (1 - dist / 8)))
            score += date_pts
            reasons.append(f"Date within {delta:+d} days (+{date_pts})")

        # 3. Buyer name similarity (rapidfuzz token_set_ratio >= 60 -> up to +30)
        if cand.buyer_name and credit.narration:
            ratio = fuzz.token_set_ratio(
                credit.narration.lower(), cand.buyer_name.lower()
            )
            if ratio >= 60:
                name_pts = round(30 * (ratio / 100))
                score += name_pts
                reasons.append(f"Buyer name match ({int(ratio)}%)")

        # 4. Mode compatibility (+5)
        if cand.mode == "upi" and "UPI" in narration_upper:
            score += 5
            reasons.append("Mode compatible (UPI)")
        elif cand.mode == "cheque" and any(
            k in narration_upper for k in ("CHQ", "CHEQUE", "CLG")
        ):
            score += 5
            reasons.append("Mode compatible (Cheque)")
        elif cand.mode == "neft_rtgs" and any(
            k in narration_upper for k in ("NEFT", "RTGS", "IMPS")
        ):
            score += 5
            reasons.append("Mode compatible (NEFT/RTGS)")

        score = min(100, score)
        scored.append((score, cand.payment_id, tuple(reasons)))

    scored.sort(key=lambda item: (-item[0], str(item[1])))

    is_ambiguous = False
    if len(scored) >= 2:
        top_score = scored[0][0]
        second_score = scored[1][0]
        if top_score == second_score or (top_score - second_score) < 10:
            is_ambiguous = True

    return [
        Suggestion(
            payment_id=pid,
            score=sc,
            reasons=rsns,
            ambiguous=is_ambiguous,
        )
        for sc, pid, rsns in scored
    ]
