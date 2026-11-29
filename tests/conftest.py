"""Shared test factories. Nothing here touches the network."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.data.air_quality import load_fixture_snapshot
from app.main import create_app
from app.schemas import AirSnapshot, HourPoint, PollutantReadings

START = datetime(2026, 11, 29, 0, 0)


def hour(
    offset: int = 0,
    *,
    start: datetime = START,
    wind: float | None = 10.0,
    blh: float | None = 1000.0,
    **readings: float | None,
) -> HourPoint:
    """One forecast hour `offset` hours after `start`, with the given pollutant readings."""
    return HourPoint(
        time=start + timedelta(hours=offset),
        readings=PollutantReadings(**readings),
        wind_kmh=wind,
        boundary_layer_m=blh,
    )


def series(values: list[float], field: str = "pm2_5", *, start: datetime = START, **extra: Any) -> list[HourPoint]:
    """Consecutive hours with one pollutant following `values`."""
    return [hour(i, start=start, **{field: value}, **extra) for i, value in enumerate(values)]


@pytest.fixture
def settings() -> Settings:
    """Isolated settings: mock AI, fixture air data, no .env file."""
    return Settings(_env_file=None, llm_mode="mock", aq_mode="fixture", upstream_retry_delay_s=0)


@pytest.fixture
def delhi() -> AirSnapshot:
    """The recorded Delhi winter snapshot."""
    return load_fixture_snapshot()


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """App with fixture air data and the mock AI; the lifespan (shared HTTP client) runs."""
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as test_client:
        yield test_client


PLAN_BODY: dict[str, Any] = {
    "location": {"latitude": 28.6139, "longitude": 77.209, "name": "New Delhi"},
    "profile": {
        "household": {"adults": 2, "children": 1, "respiratory": 1},
        "commute_mode": "two_wheeler",
        "commute_km": 6,
        "exercise": "morning",
        "cooking_fuel": "lpg_png",
        "heating": "none",
        "indoor_smoke": False,
        "has_purifier": True,
        "room_m2": 14,
        "has_n95": True,
    },
    "language": "en",
}
