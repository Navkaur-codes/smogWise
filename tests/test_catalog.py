"""Action-catalog rules: each action appears exactly when its conditions hold."""

from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest

from app.engine import catalog as cat
from app.engine.aqi import compute_aqi
from app.schemas import Action, HourPoint, Household, PollutantReadings, Profile, Situation, TimeWindow
from tests.conftest import hour

# PM2.5 that puts the headline index in each category.
PM25_FOR = {"good": 20.0, "moderate": 75.0, "poor": 105.0, "very_poor": 200.0}
DAY = datetime(2026, 11, 29)
WINDOW = TimeWindow(start=DAY.replace(hour=14), end=DAY.replace(hour=16), mean_naqi=150)


def day(**by_hour: Callable[[int], float | None]) -> list[HourPoint]:
    """24 hours from midnight; each keyword maps a pollutant to a function of the hour."""
    return [hour(h, **{field: fn(h) for field, fn in by_hour.items()}) for h in range(24)]


def ctx(
    category: str = "poor",
    *,
    profile: Profile | None = None,
    sources: list[str] | None = None,
    forecast: list[HourPoint] | None = None,
    best_outdoor: TimeWindow | None = WINDOW,
    airing: TimeWindow | None = WINDOW,
    any_high_risk: bool = False,
) -> cat.CatalogContext:
    pm25 = PM25_FOR[category]
    return cat.CatalogContext(
        profile=profile or Profile(),
        aqi=compute_aqi(PollutantReadings(pm2_5=pm25)),
        situation=Situation(sources=sources or [], inversion=False),
        forecast=forecast if forecast is not None else day(pm2_5=lambda _h: pm25),
        best_outdoor=best_outdoor,
        airing=airing,
        any_high_risk=any_high_risk,
    )


def ids(context: cat.CatalogContext) -> set[str]:
    return {action.action_id for action in cat.build_catalog(context)}


def only(builder: Callable[[cat.CatalogContext], Action | None], **kwargs: Any) -> Action | None:
    return builder(ctx(**kwargs))


# --- context helpers -------------------------------------------------------------------------


def test_context_means_and_outdoor_hours() -> None:
    context = ctx(forecast=[], profile=Profile(commute_mode="walk", commute_km=10, exercise="morning"))
    assert context.pm25 == 0.0
    assert context.mean("no2") is None
    assert context.outdoor_hours() == pytest.approx(1 + 1 + 1)
    in_car = ctx(profile=Profile(commute_mode="car_petrol", commute_km=10))
    assert in_car.outdoor_hours() == 1


def test_clean_day_with_default_profile_suggests_little() -> None:
    assert ids(ctx("good", airing=None)) == {"kitchen_exhaust"}


# --- routine ---------------------------------------------------------------------------------


def test_n95_rules_and_hint_depends_on_ownership() -> None:
    assert only(cat.n95_outdoors, category="moderate") is None
    assert only(cat.n95_outdoors, category="moderate", any_high_risk=True) is not None
    owned = only(cat.n95_outdoors, profile=Profile(has_n95=True))
    missing = only(cat.n95_outdoors)
    assert owned and missing and owned.hint != missing.hint
    assert owned.impacts[0].value == 80


def test_shift_exercise_when_window_is_clearly_cleaner() -> None:
    morning = Profile(exercise="morning")
    cleaner_afternoon = day(pm2_5=lambda h: 50.0 if h in (14, 15) else 200.0)
    action = only(cat.shift_exercise, profile=morning, forecast=cleaner_afternoon)
    assert action is not None
    assert action.impacts[0].value == 75
    assert "14:00–16:00" in action.hint


@pytest.mark.parametrize(
    ("profile", "window", "forecast"),
    [
        (Profile(), WINDOW, None),  # does not exercise
        (Profile(exercise="evening"), None, None),  # no clean window
        (Profile(exercise="morning"), WINDOW, day(pm2_5=lambda _h: 100.0)),  # window no better
        (Profile(exercise="morning"), WINDOW, day(pm2_5=lambda _h: 0.0)),  # zero readings
    ],
)
def test_shift_exercise_skipped(profile: Profile, window: TimeWindow | None, forecast: list | None) -> None:
    assert only(cat.shift_exercise, profile=profile, best_outdoor=window, forecast=forecast) is None


def test_indoor_exercise_only_without_clean_window() -> None:
    exerciser = Profile(exercise="evening")
    assert only(cat.indoor_exercise, profile=exerciser) is None
    assert only(cat.indoor_exercise, profile=Profile(), best_outdoor=None) is None
    assert only(cat.indoor_exercise, profile=exerciser, best_outdoor=None) is not None


def test_kids_indoor_play() -> None:
    family = Profile(household=Household(children=2))
    assert only(cat.kids_indoor_play, profile=family) is not None
    assert only(cat.kids_indoor_play, category="moderate", profile=family) is None
    assert only(cat.kids_indoor_play) is None


def test_car_recirculation() -> None:
    driver = Profile(commute_mode="car_diesel", commute_km=8)
    assert only(cat.car_recirculation, profile=driver) is not None
    assert only(cat.car_recirculation, category="good", profile=driver) is None
    assert only(cat.car_recirculation) is None


def test_avoid_rush_hour() -> None:
    commuter = Profile(commute_mode="bus_metro", commute_km=8)
    rushy = day(no2=lambda h: 160.0 if h in cat.RUSH_HOURS else 40.0)
    action = only(cat.avoid_rush_hour, profile=commuter, sources=["traffic"], forecast=rushy)
    assert action is not None and action.impacts[0].value == 75
    assert only(cat.avoid_rush_hour, profile=commuter, sources=[], forecast=rushy) is None
    assert only(cat.avoid_rush_hour, sources=["traffic"], forecast=rushy) is None  # works from home
    flat = day(no2=lambda _h: 80.0)
    assert only(cat.avoid_rush_hour, profile=commuter, sources=["traffic"], forecast=flat) is None
    assert only(cat.avoid_rush_hour, profile=commuter, sources=["traffic"]) is None  # no NO2 data


def test_ozone_morning() -> None:
    sunny = day(o3=lambda h: 200.0 if 12 <= h <= 16 else 40.0)
    action = only(cat.ozone_morning, sources=["ozone"], forecast=sunny)
    assert action is not None and action.impacts[0].value == 80
    assert only(cat.ozone_morning, sources=[], forecast=sunny) is None
    assert only(cat.ozone_morning, sources=["ozone"], forecast=day(o3=lambda _h: 120.0)) is None
    assert only(cat.ozone_morning, sources=["ozone"]) is None  # no ozone data


def test_plan_around_spike_reports_peak_time() -> None:
    fireworks = day(pm2_5=lambda h: 400.0 if h == 22 else 100.0)
    action = only(cat.plan_around_spike, sources=["episodic_spike"], forecast=fireworks)
    assert action is not None
    assert "22:00" in action.hint and action.impacts[0].value == 400
    assert only(cat.plan_around_spike, sources=[]) is None
    assert only(cat.plan_around_spike, sources=["episodic_spike"], forecast=[]) is None


# --- indoor ----------------------------------------------------------------------------------


def test_close_windows_and_air_out() -> None:
    assert only(cat.close_windows) is not None
    assert only(cat.close_windows, category="good") is None
    assert only(cat.air_out_window, airing=None) is None
    airing = only(cat.air_out_window)
    assert airing is not None and airing.impacts[0].value == 150


def test_purifier_run_or_get() -> None:
    assert only(cat.purifier, category="good") is None
    assert only(cat.purifier, profile=Profile(has_purifier=True)).action_id == "run_purifier"
    assert only(cat.purifier).action_id == "get_purifier"


def test_indoor_source_actions() -> None:
    assert only(cat.kitchen_exhaust, profile=Profile(cooking_fuel="induction")) is None
    assert only(cat.stop_indoor_smoke) is None
    assert only(cat.stop_indoor_smoke, profile=Profile(indoor_smoke=True)) is not None


def test_damp_cleaning_on_dust_days() -> None:
    dusty = day(pm10=lambda _h: 300.0)
    assert only(cat.damp_cleaning, sources=["dust"], forecast=dusty).impacts[0].value == 300
    assert only(cat.damp_cleaning, sources=[], forecast=dusty) is None
    assert only(cat.damp_cleaning, sources=["dust"]) is None  # no PM10 data


# --- swaps -----------------------------------------------------------------------------------


def test_fuel_and_heating_swaps() -> None:
    assert only(cat.clean_cooking_fuel) is None
    assert only(cat.clean_cooking_fuel, profile=Profile(cooking_fuel="kerosene")) is not None
    assert only(cat.clean_heating) is None
    assert only(cat.clean_heating, profile=Profile(heating="wood_coal")) is not None


def test_commute_swaps_for_a_short_car_commute() -> None:
    driver = Profile(commute_mode="car_petrol", commute_km=4)
    assert {"public_transport", "walk_or_cycle", "work_from_home_day", "carpool"} <= ids(
        ctx("moderate", profile=driver)
    )
    co2 = only(cat.public_transport, profile=driver).impacts[0].value
    assert co2 == pytest.approx(round((0.13 - 0.03) * 8 * 5, 1))


def test_no_walking_advice_in_poor_air_or_for_long_trips() -> None:
    assert only(cat.walk_or_cycle, profile=Profile(commute_mode="car_petrol", commute_km=4)) is None
    assert only(cat.walk_or_cycle, category="moderate", profile=Profile(commute_mode="bus_metro", commute_km=9)) is None


@pytest.mark.parametrize("builder", [cat.public_transport, cat.walk_or_cycle, cat.work_from_home_day, cat.carpool])
def test_commute_swaps_skip_non_commuters(builder: Callable[[cat.CatalogContext], Action | None]) -> None:
    assert builder(ctx("moderate", profile=Profile(commute_mode="cycle", commute_km=3))) is None
    assert builder(ctx("moderate", profile=Profile(commute_mode="car_cng", commute_km=0))) is None


def test_bus_commuter_gets_wfh_but_not_carpool() -> None:
    rider = Profile(commute_mode="bus_metro", commute_km=10)
    assert only(cat.work_from_home_day, profile=rider) is not None
    assert only(cat.carpool, profile=rider) is None
    assert only(cat.public_transport, profile=rider) is None


def test_report_burning_on_smog_days() -> None:
    assert only(cat.report_burning) is None
    assert only(cat.report_burning, sources=["winter_smog"]) is not None


def test_has_high_risk() -> None:
    assert cat.has_high_risk(["low", "high"])
    assert not cat.has_high_risk(["low", "moderate"])
