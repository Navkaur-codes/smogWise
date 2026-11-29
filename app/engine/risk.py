"""Risk tier for each group in the household, from the NAQI category and the group's sensitivity."""

from app.engine.constants import GROUP_SENSITIVITY, HIGH_RISK_GROUPS, RISK_MATRIX
from app.schemas import Household, MemberRisk, NaqiCategory


def assess_risks(category: NaqiCategory, household: Household) -> list[MemberRisk]:
    """One entry per group that is present, most sensitive first."""
    present = [(group, count) for group, count in household.counts().items() if count > 0]
    present.sort(key=lambda item: GROUP_SENSITIVITY[item[0]], reverse=True)
    return [
        MemberRisk(group=group, count=count, tier=RISK_MATRIX[category][GROUP_SENSITIVITY[group]])
        for group, count in present
    ]


def needs_urgent_note(category: NaqiCategory, household: Household) -> bool:
    """Severe air plus anyone with lung or heart disease, or a pregnancy, in the home."""
    counts = household.counts()
    return category == "severe" and any(counts[group] > 0 for group in HIGH_RISK_GROUPS)
