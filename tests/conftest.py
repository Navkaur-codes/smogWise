"""Shared test factories. Nothing here touches the network."""

from datetime import datetime, timedelta
from typing import Any

import pytest

from app.config import Settings
from app.data.air_quality import load_fixture_snapshot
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
    return Settings(_env_file=None, llm_mode="mock", aq_mode="fixture")


@pytest.fixture
def delhi() -> AirSnapshot:
    """The recorded Delhi winter snapshot."""
    return load_fixture_snapshot()
