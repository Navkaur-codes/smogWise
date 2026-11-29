"""Contract tests: request validation rules the rest of the app relies on."""

import pytest
from pydantic import ValidationError

from app.engine import constants as c
from app.schemas import MAX_WEATHER_HOURS, ClientWeather, Household, LLMPlan, Location, PlanRequest, Profile


def test_location_is_rounded_for_privacy() -> None:
    location = Location(latitude=28.613939, longitude=77.209023)
    assert (location.latitude, location.longitude) == (28.61, 77.21)


@pytest.mark.parametrize(("lat", "lon"), [(91, 0), (-91, 0), (0, 181), (0, -181)])
def test_location_rejects_out_of_range(lat: float, lon: float) -> None:
    with pytest.raises(ValidationError):
        Location(latitude=lat, longitude=lon)


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        PlanRequest.model_validate({"location": {"latitude": 1, "longitude": 1}, "admin": True})


def test_empty_household_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least one person"):
        Household(adults=0)


def test_household_counts_and_total() -> None:
    household = Household(adults=2, children=1, respiratory=1)
    assert household.total() == 4
    assert list(household.counts()) == ["adults", "children", "elderly", "respiratory", "cardiac", "pregnant"]


@pytest.mark.parametrize("field", ["commute_mode", "cooking_fuel", "heating", "exercise"])
def test_profile_rejects_unknown_enum(field: str) -> None:
    with pytest.raises(ValidationError):
        Profile.model_validate({field: "rocket"})


def test_plan_request_defaults() -> None:
    request = PlanRequest.model_validate({"location": {"latitude": 28.6, "longitude": 77.2}})
    assert request.language == "en"
    assert request.profile.household.adults == 1


def test_llm_plan_caps_list_lengths() -> None:
    item = {"action_id": "n95_outdoors", "title": "Wear an N95", "why": "Filters fine particles."}
    with pytest.raises(ValidationError):
        LLMPlan.model_validate({"summary": "s", "swaps": [item] * 6})


def test_naqi_breakpoints_cover_every_band() -> None:
    for pollutant, bands in c.NAQI_BREAKPOINTS.items():
        assert len(bands) == len(c.NAQI_INDEX_BANDS), pollutant
        assert all(lo < hi for lo, hi in bands), pollutant
        assert all(prev[1] < nxt[0] for prev, nxt in zip(bands, bands[1:], strict=False)), pollutant


def test_mode_tables_cover_every_commute_mode() -> None:
    assert set(c.COMMUTE_CO2_KG_PER_KM) == set(c.COMMUTE_EXPOSURE_FACTOR)


WEATHER = {
    "time": ["2026-11-29T10:00", "2026-11-29T11:00"],
    "wind_speed_10m": [3.5, None],
    "boundary_layer_height": [40.0, 55.0],
    "temperature_2m": [14.0, 15.5],
}


def test_plan_request_accepts_browser_weather() -> None:
    request = PlanRequest.model_validate({"location": {"latitude": 1, "longitude": 1}, "weather": WEATHER})
    assert request.weather is not None
    assert request.weather.boundary_layer_height == [40.0, 55.0]


@pytest.mark.parametrize(
    "change",
    [
        {"wind_speed_10m": [3.5]},  # columns do not line up
        {"boundary_layer_height": [40.0, 99_999.0]},  # impossible mixing height
        {"wind_speed_10m": [-1.0, 2.0]},  # negative wind
        {"temperature_2m": [14.0, 500.0]},  # impossible temperature
        {"time": ["yesterday", "2026-11-29T11:00"]},  # not an hour stamp
        {"extra": [1, 2]},  # unknown column
    ],
)
def test_browser_weather_is_strictly_validated(change: dict) -> None:
    with pytest.raises(ValidationError):
        ClientWeather.model_validate({**WEATHER, **change})


def test_browser_weather_length_is_capped() -> None:
    hours = MAX_WEATHER_HOURS + 1
    too_long = {
        "time": ["2026-11-29T10:00"] * hours,
        "wind_speed_10m": [1.0] * hours,
        "boundary_layer_height": [1.0] * hours,
        "temperature_2m": [1.0] * hours,
    }
    with pytest.raises(ValidationError):
        ClientWeather.model_validate(too_long)
