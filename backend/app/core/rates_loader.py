from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.rates import RateEntry, RateTable
from app.models.interest_rate import InterestRate


def load_rate_table(session: Session) -> RateTable:
    """Load the dated RBI Bank Rate table from Postgres into a domain RateTable."""
    rows = (
        session.execute(
            select(InterestRate).order_by(InterestRate.effective_from.asc())
        )
        .scalars()
        .all()
    )
    return RateTable(
        [RateEntry(effective_from=r.effective_from, bank_rate=r.bank_rate) for r in rows]
    )
