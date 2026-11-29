"""Entry point of the rules engine: air snapshot + household profile -> Analysis (no AI, no I/O)."""

from app.engine.actions.context import CatalogContext
from app.engine.aqi import compute_aqi, cpcb_average
from app.engine.catalog import build_catalog, has_high_risk
from app.engine.constants import (
    AIRING_WINDOW_HOURS,
    FORECAST_STRIP_HOURS,
    MAX_AIRING_NAQI,
    MAX_OUTDOOR_NAQI,
    OUTDOOR_WINDOW_HOURS,
)
from app.engine.risk import assess_risks
from app.engine.sources import detect_situation
from app.engine.windows import best_window, forecast_strip
from app.schemas import AirSnapshot, Analysis, Profile


def analyse(snapshot: AirSnapshot, profile: Profile) -> Analysis:
    """Compute AQI, pollution sources, member risks, clean windows and the applicable action catalog."""
    next_day = snapshot.hourly[:FORECAST_STRIP_HOURS]
    aqi = compute_aqi(cpcb_average([*snapshot.history, snapshot.current]), snapshot.current.us_aqi)
    situation = detect_situation(aqi, snapshot.current, next_day, profile)
    risks = assess_risks(aqi.category, profile.household)
    strip = forecast_strip(next_day)
    best_outdoor = best_window(strip, OUTDOOR_WINDOW_HOURS, MAX_OUTDOOR_NAQI)
    airing = best_window(strip, AIRING_WINDOW_HOURS, MAX_AIRING_NAQI)
    ctx = CatalogContext(
        profile=profile,
        aqi=aqi,
        situation=situation,
        forecast=next_day,
        best_outdoor=best_outdoor,
        airing=airing,
        any_high_risk=has_high_risk(risk.tier for risk in risks),
    )
    return Analysis(
        aqi=aqi,
        situation=situation,
        risks=risks,
        forecast=strip,
        best_outdoor=best_outdoor,
        airing=airing,
        catalog=build_catalog(ctx),
    )
