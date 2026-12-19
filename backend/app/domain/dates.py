from datetime import date, timedelta


def acceptance_date(
    delivery_date: date,
    buyer_confirmed_on: date | None = None,
    objection_on: date | None = None,
    objection_removed_on: date | None = None,
) -> date | None:
    """Determine the statutory acceptance date for a delivery.

    # VERIFY: Buyer confirmation takes precedence; a written objection within
    15 days of delivery defers acceptance until the objection is removed, while
    objections after 15 days are ignored for deemed acceptance.
    """
    if buyer_confirmed_on is not None:
        return buyer_confirmed_on
    if objection_on is not None and 0 <= (objection_on - delivery_date).days <= 15:
        return objection_removed_on
    return delivery_date


def appointed_day(
    acceptance_dt: date,
    has_written_agreement: bool,
    agreed_days: int | None = None,
) -> date:
    """Calculate the statutory appointed day (due date) from acceptance."""
    if has_written_agreement:
        if agreed_days is None or agreed_days < 0:
            raise ValueError("agreed_days must be a non-negative integer when has_written_agreement is True")
        days = min(agreed_days, 45)
    else:
        days = 15
    return acceptance_dt + timedelta(days=days)


def interest_start(appointed_dt: date) -> date:
    """Interest starts the day after the appointed day."""
    return appointed_dt + timedelta(days=1)
