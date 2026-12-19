from datetime import date
from enum import Enum

_VALID_CLASSES = {"micro", "small", "medium"}
_VALID_ACTIVITIES = {"manufacturing", "services", "trading"}


class Eligibility(str, Enum):
    ELIGIBLE = "ELIGIBLE"
    UNCERTAIN = "UNCERTAIN"
    LIKELY_NOT_ELIGIBLE = "LIKELY_NOT_ELIGIBLE"


def check_eligibility(
    enterprise_class: str,
    activity: str,
    udyam_date: date,
    supply_date: date,
    contract_date: date | None = None,
) -> tuple[Eligibility, list[str]]:
    """Determine MSMED Act claim eligibility tier for an invoice."""
    if enterprise_class not in _VALID_CLASSES:
        raise ValueError(f"Invalid enterprise_class: {enterprise_class}")
    if activity not in _VALID_ACTIVITIES:
        raise ValueError(f"Invalid activity: {activity}")

    disqualifying_reasons: list[str] = []
    if enterprise_class == "medium":
        disqualifying_reasons.append(
            "Medium enterprises are not covered under MSMED Act delayed-payment claims."
        )
    if activity == "trading":
        disqualifying_reasons.append(
            "Trading activity (NIC 45/46/47) is not eligible for MSMED Act delayed-payment claims."
        )
    if udyam_date > supply_date:
        disqualifying_reasons.append(
            f"Udyam registration date ({udyam_date}) is after the supply date ({supply_date})."
        )

    if disqualifying_reasons:
        return Eligibility.LIKELY_NOT_ELIGIBLE, disqualifying_reasons

    if contract_date is not None and udyam_date > contract_date:
        return Eligibility.UNCERTAIN, [
            f"Udyam registration date ({udyam_date}) is after the contract/PO date ({contract_date}) "
            f"but on or before the supply date ({supply_date}); legal position is unsettled."
        ]

    if contract_date is None:
        return Eligibility.ELIGIBLE, [
            f"Enterprise is {enterprise_class} ({activity}) and Udyam registration ({udyam_date}) "
            f"is on or before the supply date ({supply_date}); only the supply date was checked "
            "because no contract/PO date was provided."
        ]

    return Eligibility.ELIGIBLE, [
        f"Enterprise is {enterprise_class} ({activity}) and Udyam registration ({udyam_date}) "
        f"is on or before both the contract/PO date ({contract_date}) and supply date ({supply_date})."
    ]
