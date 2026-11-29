"""NAQI maths against CPCB band edges, averaging periods and dominant-pollutant selection."""

import pytest

from app.engine.aqi import category_for, category_rank, compute_aqi, cpcb_average, naqi_or_none, sub_index
from app.errors import UpstreamServiceError
from app.schemas import PollutantReadings
from tests.conftest import hour


@pytest.mark.parametrize(
    ("pollutant", "concentration", "expected"),
    [
        ("pm2_5", 0, 0),
        ("pm2_5", 30, 50),
        ("pm2_5", 60, 100),
        ("pm2_5", 90, 200),
        ("pm2_5", 120, 300),
        ("pm2_5", 250, 400),
        ("pm2_5", 380, 500),
        ("pm2_5", 900, 500),  # beyond the scale: capped
        ("pm2_5", 30.5, 51),  # in the gap between bands: lower edge of the next band
        ("pm10", 100, 100),
        ("pm10", 430, 400),
        ("no2", 80, 100),
        ("o3", 168, 200),
        ("so2", 380, 200),
        ("co", 2000, 100),  # µg/m³ from Open-Meteo -> 2 mg/m³
        ("co", 10_000, 200),
    ],
)
def test_sub_index_band_edges(pollutant: str, concentration: float, expected: int) -> None:
    assert sub_index(pollutant, concentration) == expected


@pytest.mark.parametrize("concentration", [None, -1])
def test_sub_index_ignores_missing_or_invalid(concentration: float | None) -> None:
    assert sub_index("pm2_5", concentration) is None


@pytest.mark.parametrize(
    ("index", "category"),
    [(0, "good"), (50, "good"), (51, "satisfactory"), (200, "moderate"), (301, "very_poor"), (500, "severe")],
)
def test_category_for(index: int, category: str) -> None:
    assert category_for(index) == category


def test_category_for_above_scale_is_severe() -> None:
    assert category_for(999) == "severe"


def test_category_rank_orders_categories() -> None:
    assert category_rank("good") < category_rank("poor") < category_rank("severe")


def test_compute_aqi_picks_dominant_pollutant() -> None:
    reading = compute_aqi(PollutantReadings(pm2_5=100, pm10=80, no2=20), us_aqi=180)
    assert reading.dominant == "pm2_5"
    assert reading.naqi == reading.sub_indices["pm2_5"]
    assert reading.category == "poor"
    assert reading.us_aqi == 180
    assert "o3" not in reading.sub_indices


def test_compute_aqi_without_readings_fails_safely() -> None:
    with pytest.raises(UpstreamServiceError):
        compute_aqi(PollutantReadings())


def test_cpcb_average_uses_24h_for_pm_and_8h_for_ozone() -> None:
    points = [hour(i, pm2_5=10.0 if i < 16 else 100.0, o3=50.0 if i < 16 else 150.0) for i in range(24)]
    averaged = cpcb_average(points)
    assert averaged.pm2_5 == pytest.approx((16 * 10 + 8 * 100) / 24)
    assert averaged.o3 == pytest.approx(150.0)
    assert averaged.no2 is None


def test_naqi_or_none() -> None:
    assert naqi_or_none(PollutantReadings()) is None
    assert naqi_or_none(PollutantReadings(pm2_5=60, pm10=50)) == 100
