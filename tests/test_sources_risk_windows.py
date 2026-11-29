"""Pollution-source detection, household risk tiers and clean-window search."""

from datetime import datetime

import pytest

from app.engine.aqi import compute_aqi
from app.engine.risk import assess_risks, needs_urgent_note
from app.engine.sources import detect_situation, is_inversion, pm_ratio
from app.engine.windows import best_window, forecast_strip
from app.schemas import ForecastPoint, Household, PollutantReadings, Profile
from tests.conftest import hour, series

SUMMER = datetime(2026, 5, 10, 0, 0)


def _situation(readings: dict[str, float], forecast=None, profile: Profile | None = None, **current_kw):
    current = hour(**readings, **current_kw)
    aqi = compute_aqi(PollutantReadings(**readings))
    return detect_situation(aqi, current, forecast or [current], profile or Profile())


# --- sources ---------------------------------------------------------------------------------


def test_winter_smog_needs_fine_smoke_and_season() -> None:
    assert "winter_smog" in _situation({"pm2_5": 150, "pm10": 180}).sources
    summer = _situation({"pm2_5": 150, "pm10": 180}, start=SUMMER)
    assert "winter_smog" not in summer.sources


def test_inversion_flags_smog_even_outside_winter() -> None:
    trapped = series([150] * 8, start=SUMMER, wind=2.0, blh=100.0, pm10=170.0)
    situation = _situation({"pm2_5": 150, "pm10": 170}, forecast=trapped, start=SUMMER)
    assert situation.inversion
    assert situation.inversion_hours == 8
    assert "winter_smog" in situation.sources


@pytest.mark.parametrize(
    ("wind", "blh", "expected"), [(2, 100, True), (12, 100, False), (2, 800, False), (None, 50, False)]
)
def test_is_inversion(wind: float | None, blh: float, expected: bool) -> None:
    assert is_inversion(hour(wind=wind, blh=blh)) is expected


def test_dust_detected_from_coarse_ratio() -> None:
    situation = _situation({"pm2_5": 60, "pm10": 300})
    assert situation.pm_ratio == 0.2
    assert situation.sources == ["dust"]


def test_traffic_ozone_and_industrial() -> None:
    assert _situation({"no2": 200}).sources == ["traffic"]
    assert _situation({"co": 12_000}).sources == ["traffic"]
    assert _situation({"o3": 190}).sources == ["ozone"]
    assert _situation({"so2": 500}).sources == ["industrial"]


def test_episodic_spike_from_forecast() -> None:
    spiky = series([40, 40, 40, 40, 200])
    assert "episodic_spike" in _situation({"pm2_5": 40}, forecast=spiky).sources
    flat = series([40, 41, 39, 40])
    assert "episodic_spike" not in _situation({"pm2_5": 40}, forecast=flat).sources
    assert "episodic_spike" not in _situation({"no2": 10}, forecast=series([10], field="no2")).sources


@pytest.mark.parametrize(
    "profile",
    [Profile(indoor_smoke=True), Profile(cooking_fuel="biomass"), Profile(heating="wood_coal")],
)
def test_indoor_sources_from_profile(profile: Profile) -> None:
    assert "indoor" in _situation({"pm2_5": 20}, profile=profile).sources


def test_clean_air_has_no_sources() -> None:
    assert _situation({"pm2_5": 20, "pm10": 40}).sources == []


def test_pm_ratio_needs_both_values() -> None:
    assert pm_ratio(hour(pm2_5=50)) is None
    assert pm_ratio(hour(pm2_5=50, pm10=0)) is None
    assert pm_ratio(hour(pm2_5=60, pm10=50)) == 1.0  # model quirks capped at 1


# --- risk ------------------------------------------------------------------------------------


def test_risks_listed_most_sensitive_first_and_only_present_groups() -> None:
    risks = assess_risks("poor", Household(adults=2, children=1, cardiac=1))
    assert [(r.group, r.tier) for r in risks] == [("cardiac", "high"), ("children", "high"), ("adults", "moderate")]


def test_good_air_is_low_risk_for_everyone() -> None:
    household = Household(adults=1, elderly=1, respiratory=1)
    assert {r.tier for r in assess_risks("good", household)} == {"low"}


def test_urgent_note_only_for_severe_air_and_high_risk_member() -> None:
    assert needs_urgent_note("severe", Household(pregnant=1, adults=0))
    assert not needs_urgent_note("severe", Household(adults=2, children=2))
    assert not needs_urgent_note("very_poor", Household(respiratory=1))


# --- windows ---------------------------------------------------------------------------------


def _points(values: list[int], start_hour: int = 6) -> list[ForecastPoint]:
    start = datetime(2026, 11, 29, start_hour)
    return [
        ForecastPoint(time=start.replace(hour=start_hour + i), naqi=v, category="poor") for i, v in enumerate(values)
    ]


def test_best_window_prefers_cleanest_daylight_run() -> None:
    # 06:00 is before daylight, so its low value must be ignored.
    window = best_window(_points([10, 300, 250, 120, 110, 300]), hours=2, max_naqi=300)
    assert window is not None
    assert (window.start.hour, window.end.hour, window.mean_naqi) == (9, 11, 115)


def test_best_window_none_when_too_polluted() -> None:
    assert best_window(_points([350, 360, 370], start_hour=9), hours=2, max_naqi=300) is None


def test_best_window_requires_consecutive_hours() -> None:
    gap = [*_points([100], start_hour=9), *_points([100], start_hour=11)]
    assert best_window(gap, hours=2, max_naqi=300) is None


def test_forecast_strip_skips_hours_without_data() -> None:
    hours = [hour(0, pm2_5=60), hour(1), hour(2, pm2_5=30)]
    strip = forecast_strip(hours)
    assert [(p.naqi, p.category) for p in strip] == [(100, "satisfactory"), (50, "good")]
