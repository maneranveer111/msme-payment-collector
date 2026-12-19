from datetime import date
from decimal import Decimal

import pytest

from app.domain.rates import RateEntry, RateTable


def test_rate_table_lookup_and_annual_rate() -> None:
    table = RateTable(
        [
            RateEntry(date(2026, 12, 4), Decimal("6.25")),
            RateEntry(date(2025, 12, 5), Decimal("5.50")),
            RateEntry(date(2026, 10, 7), Decimal("5.75")),
        ]
    )

    assert table.bank_rate_on(date(2025, 12, 5)) == Decimal("5.50")
    assert table.bank_rate_on(date(2026, 10, 6)) == Decimal("5.50")
    assert table.bank_rate_on(date(2026, 10, 7)) == Decimal("5.75")
    assert table.bank_rate_on(date(2026, 12, 4)) == Decimal("6.25")
    assert table.annual_rate_on(date(2026, 12, 4)) == Decimal("18.75")


def test_rate_table_rejects_duplicate_dates() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        RateTable(
            [
                RateEntry(date(2026, 12, 4), Decimal("6.25")),
                RateEntry(date(2026, 12, 4), Decimal("6.00")),
            ]
        )


def test_rate_table_raises_when_no_rate_effective() -> None:
    table = RateTable([RateEntry(date(2026, 12, 4), Decimal("6.25"))])
    with pytest.raises(ValueError):
        table.bank_rate_on(date(2026, 12, 3))
