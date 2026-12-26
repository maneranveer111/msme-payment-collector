from datetime import date

import pytest

from app.domain.dates import acceptance_date, appointed_day, interest_start


def test_appointed_day_written_45_days() -> None:
    acc = date(2026, 8, 1)
    due = appointed_day(acc, has_written_agreement=True, agreed_days=45)
    assert due == date(2026, 9, 15)
    assert interest_start(due) == date(2026, 9, 16)


def test_appointed_day_no_agreement_defaults_to_15_days() -> None:
    acc = date(2026, 3, 1)
    due = appointed_day(acc, has_written_agreement=False, agreed_days=60)
    assert due == date(2026, 3, 16)
    assert interest_start(due) == date(2026, 3, 17)


def test_appointed_day_caps_agreed_days_at_45() -> None:
    acc = date(2026, 8, 1)
    assert appointed_day(acc, has_written_agreement=True, agreed_days=60) == date(2026, 9, 15)


def test_appointed_day_shorter_agreed_days_kept() -> None:
    acc = date(2026, 8, 1)
    assert appointed_day(acc, has_written_agreement=True, agreed_days=30) == date(2026, 8, 31)


def test_appointed_day_written_agreement_requires_valid_agreed_days() -> None:
    acc = date(2026, 8, 1)
    with pytest.raises(ValueError):
        appointed_day(acc, has_written_agreement=True, agreed_days=None)
    with pytest.raises(ValueError):
        appointed_day(acc, has_written_agreement=True, agreed_days=-1)


def test_acceptance_no_objection_returns_delivery_date() -> None:
    delivery = date(2026, 8, 1)
    assert acceptance_date(delivery) == delivery


def test_acceptance_objection_within_15_days_removed_returns_removal_date() -> None:
    delivery = date(2026, 8, 1)
    objection = date(2026, 8, 11)  # day 10
    removed = date(2026, 8, 21)  # day 20
    assert (
        acceptance_date(
            delivery,
            objection_on=objection,
            objection_removed_on=removed,
        )
        == removed
    )


def test_acceptance_unremoved_objection_within_15_days_returns_none() -> None:
    delivery = date(2026, 8, 1)
    objection = date(2026, 8, 16)  # day 15 inclusive
    assert acceptance_date(delivery, objection_on=objection) is None


def test_acceptance_objection_after_15_days_is_ignored() -> None:
    delivery = date(2026, 8, 1)
    objection = date(2026, 8, 21)  # day 20
    assert acceptance_date(delivery, objection_on=objection) == delivery


def test_acceptance_late_buyer_confirmation_does_not_move_delivery_date() -> None:
    delivery = date(2026, 10, 20)
    confirmed = date(2026, 12, 26)
    assert acceptance_date(delivery, buyer_confirmed_on=confirmed) == delivery


def test_acceptance_objection_ended_by_buyer_confirmation() -> None:
    delivery = date(2026, 8, 1)
    objection = date(2026, 8, 11)  # day 10
    confirmed = date(2026, 8, 19)  # day 18
    assert (
        acceptance_date(
            delivery,
            buyer_confirmed_on=confirmed,
            objection_on=objection,
        )
        == confirmed
    )


def test_acceptance_objection_takes_earliest_of_removal_and_confirmation() -> None:
    delivery = date(2026, 8, 1)
    objection = date(2026, 8, 11)  # day 10
    removed = date(2026, 8, 21)  # day 20
    confirmed = date(2026, 8, 26)  # day 25
    assert (
        acceptance_date(
            delivery,
            buyer_confirmed_on=confirmed,
            objection_on=objection,
            objection_removed_on=removed,
        )
        == removed
    )


def test_acceptance_unremoved_objection_returns_none_explicit() -> None:
    delivery = date(2026, 8, 1)
    objection = date(2026, 8, 11)  # day 10
    assert acceptance_date(delivery, objection_on=objection) is None


def test_acceptance_objection_after_15_days_plus_confirmation_returns_delivery() -> None:
    delivery = date(2026, 8, 1)
    objection = date(2026, 8, 21)  # day 20 (outside 15 days)
    confirmed = date(2026, 8, 25)
    assert (
        acceptance_date(
            delivery,
            buyer_confirmed_on=confirmed,
            objection_on=objection,
        )
        == delivery
    )


def test_acceptance_confirmation_before_objection_does_not_remove_later_objection() -> None:
    delivery = date(2026, 8, 1)
    confirmed = date(2026, 8, 3)  # day 2
    objection = date(2026, 8, 11)  # day 10
    assert (
        acceptance_date(
            delivery,
            buyer_confirmed_on=confirmed,
            objection_on=objection,
        )
        is None
    )
