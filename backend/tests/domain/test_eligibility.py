from datetime import date

from app.domain.eligibility import Eligibility, check_eligibility


def test_eligibility_medium_enterprise_not_eligible() -> None:
    status, reasons = check_eligibility(
        enterprise_class="medium",
        activity="manufacturing",
        udyam_date=date(2024, 1, 1),
        supply_date=date(2026, 8, 1),
        contract_date=date(2026, 7, 15),
    )
    assert status == Eligibility.LIKELY_NOT_ELIGIBLE
    assert reasons


def test_eligibility_trading_activity_not_eligible() -> None:
    status, reasons = check_eligibility(
        enterprise_class="micro",
        activity="trading",
        udyam_date=date(2024, 1, 1),
        supply_date=date(2026, 8, 1),
        contract_date=date(2026, 7, 15),
    )
    assert status == Eligibility.LIKELY_NOT_ELIGIBLE
    assert reasons


def test_eligibility_udyam_after_supply_not_eligible() -> None:
    status, reasons = check_eligibility(
        enterprise_class="small",
        activity="services",
        udyam_date=date(2026, 8, 2),
        supply_date=date(2026, 8, 1),
        contract_date=date(2026, 7, 15),
    )
    assert status == Eligibility.LIKELY_NOT_ELIGIBLE
    assert reasons


def test_eligibility_udyam_between_contract_and_supply_is_uncertain() -> None:
    status, reasons = check_eligibility(
        enterprise_class="micro",
        activity="manufacturing",
        udyam_date=date(2026, 7, 20),
        supply_date=date(2026, 8, 1),
        contract_date=date(2026, 7, 15),
    )
    assert status == Eligibility.UNCERTAIN
    assert reasons


def test_eligibility_udyam_before_contract_and_supply_is_eligible() -> None:
    status, reasons = check_eligibility(
        enterprise_class="micro",
        activity="manufacturing",
        udyam_date=date(2026, 7, 1),
        supply_date=date(2026, 8, 1),
        contract_date=date(2026, 7, 15),
    )
    assert status == Eligibility.ELIGIBLE
    assert reasons


def test_eligibility_without_contract_date_notes_supply_only_check() -> None:
    status, reasons = check_eligibility(
        enterprise_class="small",
        activity="services",
        udyam_date=date(2026, 7, 1),
        supply_date=date(2026, 8, 1),
        contract_date=None,
    )
    assert status == Eligibility.ELIGIBLE
    assert any("supply date" in r.lower() for r in reasons)
