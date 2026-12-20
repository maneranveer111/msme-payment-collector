import csv
import hashlib
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


@dataclass(frozen=True)
class ColumnMapping:
    date_col: int
    narration_col: int | None = None
    debit_col: int | None = None
    credit_col: int | None = None
    amount_col: int | None = None
    type_col: int | None = None
    balance_col: int | None = None
    reference_col: int | None = None


@dataclass(frozen=True)
class ExtractedRef:
    kind: str
    value: str


@dataclass(frozen=True)
class ParsedRow:
    row_no: int
    txn_date: date
    narration: str
    debit: Decimal
    credit: Decimal
    balance: Decimal | None
    reference: str | None
    extracted_refs: tuple[ExtractedRef, ...]
    dedupe_key: str


@dataclass(frozen=True)
class ParseResult:
    rows: list[ParsedRow]
    warnings: list[str]
    detected_mapping: ColumnMapping | None


_DATE_SYNONYMS = {
    "date",
    "txn date",
    "transaction date",
    "value date",
    "tran date",
}
_NARRATION_SYNONYMS = {
    "narration",
    "description",
    "particulars",
    "remarks",
    "transaction remarks",
}
_DEBIT_SYNONYMS = {"debit", "withdrawal", "withdrawal amt", "dr"}
_CREDIT_SYNONYMS = {"credit", "deposit", "deposit amt", "cr"}
_AMOUNT_SYNONYMS = {"amount"}
_TYPE_SYNONYMS = {"dr/cr", "type"}
_BALANCE_SYNONYMS = {"balance", "closing balance"}
_REFERENCE_SYNONYMS = {"ref no", "chq/ref no", "cheque no", "utr"}

_DATE_FORMATS = (
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d/%m/%y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%Y-%m-%d",
)

# Simple, conservative reference extractors (false negatives acceptable; false positives avoided)
# UPI: 12 digits usually after UPI/ or UPI-
_UPI_RE = re.compile(r"\bUPI[/\-](\d{12})\b", re.IGNORECASE)
# NEFT / RTGS / IMPS: 12-22 alphanumeric chars containing both letters & digits after prefix,
# or 4-letter bank code + N/R/H + 8-17 alphanumeric chars.
_TRANSFER_PREFIX_RE = re.compile(
    r"\b(NEFT|RTGS|IMPS)[/\-]([A-Z0-9]{12,22})\b", re.IGNORECASE
)
_BANK_UTR_RE = re.compile(r"\b([A-Z]{4}[NRH][A-Z0-9]{8,17})\b")
# Cheque: 6-8 digits after CHQ, CHEQUE, CLG, INW
_CHQ_RE = re.compile(r"\b(?:CHQ|CHEQUE|CLG|INW)[\s./\-#:]*(\d{6,8})\b", re.IGNORECASE)


def extract_refs(narration: str) -> list[ExtractedRef]:
    """Extract conservative payment references (UPI, NEFT/RTGS/IMPS, cheque) from narration."""
    found: list[ExtractedRef] = []
    seen: set[tuple[str, str]] = set()

    def _add(kind: str, val: str) -> None:
        v = val.upper()
        if (kind, v) not in seen:
            seen.add((kind, v))
            found.append(ExtractedRef(kind=kind, value=v))

    for m in _UPI_RE.finditer(narration):
        _add("upi", m.group(1))

    for m in _TRANSFER_PREFIX_RE.finditer(narration):
        kind = m.group(1).lower()
        val = m.group(2)
        if any(c.isalpha() for c in val) and any(c.isdigit() for c in val):
            _add(kind, val)

    for m in _BANK_UTR_RE.finditer(narration.upper()):
        val = m.group(1)
        if any(c.isdigit() for c in val):
            _add("neft", val)

    for m in _CHQ_RE.finditer(narration):
        _add("cheque", m.group(1))

    return found


def _clean_header(cell: str) -> str:
    return re.sub(r"\s+", " ", cell.replace("\ufeff", "").strip().lower())


def _sanitize_narration(raw: str) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", raw).strip()
    return cleaned[:500]


def _detect_mapping(row: list[str]) -> ColumnMapping | None:
    cleaned = [_clean_header(c) for c in row]
    date_col: int | None = None
    narration_col: int | None = None
    debit_col: int | None = None
    credit_col: int | None = None
    amount_col: int | None = None
    type_col: int | None = None
    balance_col: int | None = None
    reference_col: int | None = None

    for idx, h in enumerate(cleaned):
        if date_col is None and h in _DATE_SYNONYMS:
            date_col = idx
        elif narration_col is None and h in _NARRATION_SYNONYMS:
            narration_col = idx
        elif debit_col is None and h in _DEBIT_SYNONYMS:
            debit_col = idx
        elif credit_col is None and h in _CREDIT_SYNONYMS:
            credit_col = idx
        elif amount_col is None and h in _AMOUNT_SYNONYMS:
            amount_col = idx
        elif type_col is None and h in _TYPE_SYNONYMS:
            type_col = idx
        elif balance_col is None and h in _BALANCE_SYNONYMS:
            balance_col = idx
        elif reference_col is None and h in _REFERENCE_SYNONYMS:
            reference_col = idx

    has_amount_like = (debit_col is not None or credit_col is not None) or (
        amount_col is not None
    )
    if date_col is None or not has_amount_like:
        return None
    return ColumnMapping(
        date_col=date_col,
        narration_col=narration_col,
        debit_col=debit_col,
        credit_col=credit_col,
        amount_col=amount_col,
        type_col=type_col,
        balance_col=balance_col,
        reference_col=reference_col,
    )


def _parse_date(raw: str) -> date | None:
    s = raw.strip()
    if not s:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _parse_amount_cell(raw: str) -> tuple[Decimal | None, str | None, str | None]:
    """Parse an amount cell, returning (signed_decimal, inline_drcr, error)."""
    s = raw.strip()
    if not s:
        return Decimal("0.00"), None, None

    inline_drcr: str | None = None
    upper = s.upper()
    if upper.endswith(" CR"):
        inline_drcr = "CR"
        s = s[:-3].strip()
    elif upper.endswith(" DR"):
        inline_drcr = "DR"
        s = s[:-3].strip()

    # Strip common currency symbols/prefixes and grouping commas
    s = re.sub(r"[₹$€£,\s]", "", s)
    s = re.sub(r"^(?:INR|RS\.?)", "", s, flags=re.IGNORECASE).strip()
    if not s:
        return Decimal("0.00"), inline_drcr, None

    try:
        val = Decimal(s)
    except InvalidOperation:
        return None, inline_drcr, f"Invalid amount '{raw.strip()}'"

    if not val.is_finite():
        return None, inline_drcr, f"Non-finite amount '{raw.strip()}'"

    exp = val.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        return None, inline_drcr, f"Amount '{raw.strip()}' has more than 2 decimal places"

    return val.quantize(Decimal("0.01")), inline_drcr, None


def _compute_dedupe_key(
    txn_date: date,
    credit: Decimal,
    debit: Decimal,
    narration: str,
    balance: Decimal | None,
    occurrence_idx: int,
) -> str:
    """Compute SHA-256 dedupe key for a statement row.

    # VERIFY: Key combines txn_date, credit, debit, normalized narration, optional balance,
    and 0-based occurrence index among identical rows in the same file.
    """
    norm_narr = re.sub(r"\s+", " ", narration.strip().lower())
    bal_str = str(balance) if balance is not None else ""
    raw = f"{txn_date.isoformat()}|{credit}|{debit}|{norm_narr}|{bal_str}|{occurrence_idx}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def parse_statement(
    text: str, mapping: ColumnMapping | None = None
) -> ParseResult:
    """Parse decoded bank statement CSV text into structured rows and warnings."""
    warnings: list[str] = []
    if not text or not text.strip():
        return ParseResult(rows=[], warnings=["Empty statement input"], detected_mapping=mapping)

    cleaned_text = text.lstrip("\ufeff")
    try:
        all_rows = list(csv.reader(io.StringIO(cleaned_text)))
    except csv.Error as exc:
        return ParseResult(
            rows=[],
            warnings=[f"CSV parse warning: {exc}"],
            detected_mapping=mapping,
        )

    header_idx: int | None = None
    active_mapping = mapping

    if active_mapping is None:
        for idx, row in enumerate(all_rows):
            if not any(c.strip() for c in row):
                continue
            detected = _detect_mapping(row)
            if detected is not None:
                active_mapping = detected
                header_idx = idx
                break
        if active_mapping is None or header_idx is None:
            return ParseResult(
                rows=[],
                warnings=["Could not detect statement header columns"],
                detected_mapping=None,
            )
    else:
        header_idx = 0

    parsed_rows: list[ParsedRow] = []
    occurrence_counts: dict[tuple[date, Decimal, Decimal, str, Decimal | None], int] = defaultdict(int)

    for line_no, raw_row in enumerate(all_rows[header_idx + 1 :], start=header_idx + 2):
        if not any(c.strip() for c in raw_row):
            continue

        def _cell(col_idx: int | None) -> str:
            if col_idx is None or col_idx >= len(raw_row):
                return ""
            return raw_row[col_idx]

        raw_date = _cell(active_mapping.date_col)
        if not raw_date.strip():
            # Footer / summary row with blank date
            continue
        txn_date = _parse_date(raw_date)
        if txn_date is None:
            warnings.append(f"Row {line_no}: skipped (unrecognized date '{raw_date.strip()}')")
            continue

        narration = _sanitize_narration(_cell(active_mapping.narration_col))
        reference = _sanitize_narration(_cell(active_mapping.reference_col)) or None

        balance: Decimal | None = None
        raw_bal = _cell(active_mapping.balance_col)
        if raw_bal.strip():
            bal_val, _, bal_err = _parse_amount_cell(raw_bal)
            if bal_err is not None:
                warnings.append(f"Row {line_no}: invalid balance ignored ({bal_err})")
            else:
                balance = bal_val

        debit = Decimal("0.00")
        credit = Decimal("0.00")

        if active_mapping.debit_col is not None or active_mapping.credit_col is not None:
            d_val, _, d_err = _parse_amount_cell(_cell(active_mapping.debit_col))
            c_val, _, c_err = _parse_amount_cell(_cell(active_mapping.credit_col))
            if d_err or c_err:
                warnings.append(f"Row {line_no}: skipped ({d_err or c_err})")
                continue
            assert d_val is not None and c_val is not None
            debit = abs(d_val)
            credit = abs(c_val)
            if debit > Decimal("0.00") and credit > Decimal("0.00"):
                warnings.append(
                    f"Row {line_no}: skipped because both debit and credit are non-zero"
                )
                continue
        elif active_mapping.amount_col is not None:
            a_val, inline_drcr, a_err = _parse_amount_cell(_cell(active_mapping.amount_col))
            if a_err:
                warnings.append(f"Row {line_no}: skipped ({a_err})")
                continue
            assert a_val is not None
            type_cell = _cell(active_mapping.type_col).strip().upper()
            indicator = inline_drcr or (
                "DR"
                if type_cell in {"DR", "DEBIT", "D"}
                else "CR"
                if type_cell in {"CR", "CREDIT", "C"}
                else None
            )
            if indicator == "DR":
                debit = abs(a_val)
            elif indicator == "CR":
                credit = abs(a_val)
            elif a_val < Decimal("0.00"):
                debit = abs(a_val)
            else:
                credit = a_val

        base_sig = (txn_date, credit, debit, re.sub(r"\s+", " ", narration.strip().lower()), balance)
        occ_idx = occurrence_counts[base_sig]
        occurrence_counts[base_sig] += 1

        dedupe_key = _compute_dedupe_key(
            txn_date=txn_date,
            credit=credit,
            debit=debit,
            narration=narration,
            balance=balance,
            occurrence_idx=occ_idx,
        )
        extracted = tuple(extract_refs(narration))
        parsed_rows.append(
            ParsedRow(
                row_no=line_no,
                txn_date=txn_date,
                narration=narration,
                debit=debit,
                credit=credit,
                balance=balance,
                reference=reference,
                extracted_refs=extracted,
                dedupe_key=dedupe_key,
            )
        )

    return ParseResult(
        rows=parsed_rows,
        warnings=warnings,
        detected_mapping=active_mapping,
    )
