from datetime import date
from decimal import Decimal
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.statement_parser import extract_refs, parse_statement

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "statements"


def test_parse_style_a_junk_header_footer_indian_grouping_dates_formula_and_dupes() -> None:
    text = (_FIXTURES / "style_a_debit_credit.csv").read_text(encoding="utf-8")
    res = parse_statement(text)

    assert res.detected_mapping is not None
    # Valid rows: 05/12, 10-12, 15 Dec, 20/12 formula, 20/12 dupe 1, 20/12 dupe 2 = 6 rows
    # (Both-nonzero row and Closing Balance Total footer are skipped)
    assert len(res.rows) == 6
    assert any("both debit and credit" in w.lower() for w in res.warnings)

    r0 = res.rows[0]
    assert r0.txn_date == date(2026, 12, 5)
    assert r0.credit == Decimal("100000.00")
    assert r0.debit == Decimal("0.00")
    assert r0.balance == Decimal("250000.00")
    assert r0.reference == "UTR111"
    assert ("upi", "123456789012") in [(e.kind, e.value) for e in r0.extracted_refs]

    r1 = res.rows[1]
    assert r1.txn_date == date(2026, 12, 10)
    assert r1.debit == Decimal("25000.50")
    assert ("neft", "HDFCN0001234567890") in [(e.kind, e.value) for e in r1.extracted_refs]

    r2 = res.rows[2]
    assert r2.txn_date == date(2026, 12, 15)
    assert ("cheque", "654321") in [(e.kind, e.value) for e in r2.extracted_refs]

    r3 = res.rows[3]
    assert r3.txn_date == date(2026, 12, 20)
    assert r3.narration.startswith("=SUM(A1:A2)")

    # Duplicate identical rows get distinct dedupe_keys via occurrence index
    assert res.rows[4].dedupe_key != res.rows[5].dedupe_key


def test_parse_style_b_amount_plus_drcr_and_cell_suffix() -> None:
    text = (_FIXTURES / "style_b_amount_drcr.csv").read_text(encoding="utf-8")
    res = parse_statement(text)

    assert len(res.rows) == 3
    assert res.rows[0].credit == Decimal("20000.00")
    assert res.rows[0].debit == Decimal("0.00")
    assert ("imps", "9876543210AB") in [(e.kind, e.value) for e in res.rows[0].extracted_refs]

    assert res.rows[1].debit == Decimal("500.00")
    assert res.rows[1].credit == Decimal("0.00")

    assert res.rows[2].credit == Decimal("2500.00")
    assert ("rtgs", "ICICR202612120001") in [(e.kind, e.value) for e in res.rows[2].extracted_refs]


def test_parse_style_c_signed_and_warnings() -> None:
    text = (_FIXTURES / "style_c_signed.csv").read_text(encoding="utf-8")
    res = parse_statement(text)

    assert len(res.rows) == 2
    assert res.rows[0].credit == Decimal("10000.00")
    assert res.rows[1].debit == Decimal("2500.00")
    assert any("decimal" in w.lower() for w in res.warnings)


def test_parse_bom_latin1_empty_and_no_header() -> None:
    bom_csv = "\ufeffDate,Narration,Credit,Debit\n01/12/2026,ABC,100.00,\n"
    r_bom = parse_statement(bom_csv)
    assert len(r_bom.rows) == 1

    latin1_bytes = "Date,Narration,Credit,Debit\n01/12/2026,Café Corp,100.00,\n".encode("latin-1")
    r_lat = parse_statement(latin1_bytes.decode("latin-1"))
    assert len(r_lat.rows) == 1
    assert "Café" in r_lat.rows[0].narration

    r_empty = parse_statement("")
    assert r_empty.rows == []
    assert r_empty.warnings

    r_no_hdr = parse_statement("hello,world\n1,2\n")
    assert r_no_hdr.rows == []
    assert r_no_hdr.warnings


def test_extract_refs_patterns() -> None:
    refs = extract_refs("UPI/123456789012/Payment and CHQ 123456 and NEFT-SBIN000123456789")
    pairs = {(r.kind, r.value) for r in refs}
    assert ("upi", "123456789012") in pairs
    assert ("cheque", "123456") in pairs
    assert ("neft", "SBIN000123456789") in pairs


@settings(max_examples=40)
@given(raw_text=st.text(max_size=300))
def test_parse_statement_fuzz_never_crashes(raw_text: str) -> None:
    res = parse_statement(raw_text)
    assert isinstance(res.rows, list)
    assert isinstance(res.warnings, list)
