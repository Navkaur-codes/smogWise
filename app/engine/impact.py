"""Impact formulas: pure functions that turn a choice into a number a family can understand.

All inputs are concentrations in µg/m³, distances in km and durations in hours. Every factor
comes from `constants.py`, where its source is documented.
"""

from app.engine.constants import (
    AVERAGE_COMMUTE_KMH,
    CEILING_HEIGHT_M,
    CIGARETTE_PM25_UGM3,
    COMMUTE_CO2_KG_PER_KM,
    COMMUTE_DAYS_PER_WEEK,
    HOURS_INDOORS_PER_DAY,
    INFILTRATION_ACH,
    PM25_DEPOSITION_PER_H,
    PURIFIER_CADR_M3H,
)
from app.schemas import CommuteMode, Impact

HOURS_PER_DAY = 24.0


def inhaled_ug(concentration: float, breathing_m3h: float, hours: float) -> float:
    """Mass of pollutant breathed in: concentration × breathing rate × time."""
    return concentration * breathing_m3h * hours


def cigarettes_per_day(pm25: float, hours: float = HOURS_PER_DAY) -> float:
    """Cigarette-equivalent of breathing `pm25` for `hours` (Berkeley Earth equivalence)."""
    return pm25 * (hours / HOURS_PER_DAY) / CIGARETTE_PM25_UGM3


def purifier_reduction(room_m2: float, cadr_m3h: float = PURIFIER_CADR_M3H) -> float:
    """Steady-state fraction of indoor PM2.5 removed by a purifier in a closed room (0-1)."""
    purifier_ach = cadr_m3h / (room_m2 * CEILING_HEIGHT_M)
    return purifier_ach / (purifier_ach + INFILTRATION_ACH + PM25_DEPOSITION_PER_H)


def commute_hours_per_day(one_way_km: float) -> float:
    """Door-to-door time for a return commute at typical urban speed."""
    return 2 * one_way_km / AVERAGE_COMMUTE_KMH


def commute_co2_kg(mode: CommuteMode, one_way_km: float, days: float = COMMUTE_DAYS_PER_WEEK) -> float:
    """kg CO2 for a return commute over `days` days."""
    return COMMUTE_CO2_KG_PER_KM[mode] * 2 * one_way_km * days


# --- Impact builders (one place for metric names, units and labels) --------------------------
# Values are always positive amounts of improvement; the label says what improves. The frontend
# localises by `metric`, falling back to `label`.


def percent_less(metric: str, fraction: float, label: str) -> Impact:
    """A relative reduction, e.g. 80 % less PM2.5 inhaled."""
    return Impact(metric=metric, value=round(fraction * 100), unit="%", label=label)


def dose_avoided(ug_per_day: float) -> Impact:
    """Micrograms of PM2.5 not breathed in per day."""
    return Impact(metric="pm25_ug_avoided", value=round(ug_per_day), unit="µg/day", label="less PM2.5 inhaled")


def cigarettes_avoided(pm25_avoided: float, hours: float = HOURS_INDOORS_PER_DAY) -> Impact:
    """Cigarette-equivalents of exposure avoided per day."""
    value = round(cigarettes_per_day(pm25_avoided, hours), 1)
    return Impact(metric="cigarettes_avoided", value=value, unit="cig/day", label="cigarette-equivalents avoided")


def co2_saved(kg_per_week: float) -> Impact:
    """kg CO2 not emitted per week."""
    return Impact(metric="co2_saved", value=round(kg_per_week, 1), unit="kg CO₂/week", label="emissions avoided")


def exposure_now(pm25: float) -> Impact:
    """What today's outdoor air already equals, in cigarettes per day."""
    value = round(cigarettes_per_day(pm25), 1)
    return Impact(metric="cigarettes_outdoor", value=value, unit="cig/day", label="today's outdoor air equals")


def level(metric: str, value: float, unit: str, label: str) -> Impact:
    """A plain measured or forecast level (e.g. the AQI inside a recommended window)."""
    return Impact(metric=metric, value=round(value), unit=unit, label=label)
