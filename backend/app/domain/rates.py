from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class RateEntry:
    effective_from: date
    bank_rate: Decimal


class RateTable:
    """Dated table of RBI Bank Rates (percentage values as Decimal)."""

    def __init__(self, entries: Sequence[RateEntry]) -> None:
        sorted_entries = sorted(entries, key=lambda e: e.effective_from)
        seen_dates: set[date] = set()
        for entry in sorted_entries:
            if entry.effective_from in seen_dates:
                raise ValueError(f"Duplicate effective_from date: {entry.effective_from}")
            seen_dates.add(entry.effective_from)

        self._entries: tuple[RateEntry, ...] = tuple(sorted_entries)
        self._dates: tuple[date, ...] = tuple(e.effective_from for e in sorted_entries)

    def bank_rate_on(self, d: date) -> Decimal:
        """Return the RBI Bank Rate in force on date d."""
        idx = bisect_right(self._dates, d) - 1
        if idx < 0:
            raise ValueError(f"No bank rate effective on or before {d}")
        return self._entries[idx].bank_rate

    def annual_rate_on(self, d: date) -> Decimal:
        """Return the statutory annual rate (3x RBI Bank Rate) as a percentage Decimal."""
        return Decimal("3") * self.bank_rate_on(d)
