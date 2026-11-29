"""Air-quality and weather data for a location, from Open-Meteo (live) or a recorded fixture.

Both Open-Meteo services are free and need no API key. Air (CAMS model) and weather requests
run concurrently, and results are cached per rounded location for the configured TTL.
"""

import asyncio
import json
import logging
from datetime import datetime
from functools import lru_cache
from typing import Any, Protocol

import httpx

from app.config import AIR_FIXTURE_PATH, OPEN_METEO_AIR_URL, OPEN_METEO_WEATHER_URL, Settings
from app.data.cache import TTLCache
from app.data.http import fetch_json
from app.errors import UpstreamServiceError
from app.schemas import AirSnapshot, HourPoint, Location, PollutantReadings

# Our pollutant names -> Open-Meteo hourly variable names.
AIR_VARIABLES = {
    "pm2_5": "pm2_5",
    "pm10": "pm10",
    "no2": "nitrogen_dioxide",
    "o3": "ozone",
    "so2": "sulphur_dioxide",
    "co": "carbon_monoxide",
}
AIR_HOURLY = ",".join([*AIR_VARIABLES.values(), "us_aqi"])
WEATHER_HOURLY = "wind_speed_10m,boundary_layer_height,temperature_2m"
FAILURE_MESSAGE = "Live air-quality data is temporarily unavailable for this place. Please try again shortly."

logger = logging.getLogger(__name__)


class AirProvider(Protocol):
    """Anything that can return an AirSnapshot for a location."""

    async def fetch(self, location: Location) -> AirSnapshot:
        """Return current conditions and the hourly forecast."""
        ...


def _column(hourly: dict[str, Any], name: str, index: int) -> Any:
    values = hourly.get(name)
    return values[index] if isinstance(values, list) and index < len(values) else None


def parse_snapshot(air: dict[str, Any], weather: dict[str, Any], past_hours: int) -> AirSnapshot:
    """Merge Open-Meteo air and weather responses; the first `past_hours` points are history."""
    try:
        air_hourly, weather_hourly = air["hourly"], weather.get("hourly", {})
        weather_index = {stamp: i for i, stamp in enumerate(weather_hourly.get("time", []))}
        points: list[HourPoint] = []
        for i, stamp in enumerate(air_hourly["time"]):
            w = weather_index.get(stamp)
            readings = {ours: _column(air_hourly, theirs, i) for ours, theirs in AIR_VARIABLES.items()}
            points.append(
                HourPoint(
                    time=datetime.fromisoformat(stamp),
                    readings=PollutantReadings(**readings),
                    us_aqi=_column(air_hourly, "us_aqi", i),
                    wind_kmh=None if w is None else _column(weather_hourly, "wind_speed_10m", w),
                    boundary_layer_m=None if w is None else _column(weather_hourly, "boundary_layer_height", w),
                    temperature_c=None if w is None else _column(weather_hourly, "temperature_2m", w),
                )
            )
        if len(points) <= past_hours:
            raise UpstreamServiceError(FAILURE_MESSAGE)
        return AirSnapshot(
            latitude=air["latitude"],
            longitude=air["longitude"],
            timezone=air.get("timezone", "UTC"),
            history=points[:past_hours],
            current=points[past_hours],
            hourly=points[past_hours:],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise UpstreamServiceError(FAILURE_MESSAGE) from exc


class LiveAirProvider:
    """Fetches from Open-Meteo, with a bounded TTL cache keyed by rounded coordinates."""

    def __init__(self, client: httpx.AsyncClient, settings: Settings, cache: TTLCache[AirSnapshot]) -> None:
        self._client = client
        self._settings = settings
        self._cache = cache

    async def fetch(self, location: Location) -> AirSnapshot:
        """Return the cached snapshot or fetch air and weather concurrently."""
        key = f"{location.latitude:.2f},{location.longitude:.2f}"
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        params: dict[str, str | int | float] = {
            "latitude": location.latitude,
            "longitude": location.longitude,
            "timezone": "auto",
            "forecast_hours": self._settings.forecast_hours,
            "past_hours": self._settings.history_hours,
        }
        air, weather = await asyncio.gather(
            self._get(OPEN_METEO_AIR_URL, {**params, "hourly": AIR_HOURLY}),
            self._get(OPEN_METEO_WEATHER_URL, {**params, "hourly": WEATHER_HOURLY}),
            return_exceptions=True,
        )
        if isinstance(air, BaseException):
            raise air
        if isinstance(weather, BaseException):
            # Weather only refines inversion detection; a plan from air data alone is still useful.
            logger.warning("weather unavailable; continuing without wind and mixing-height data")
            weather = {}
        snapshot = parse_snapshot(air, weather, self._settings.history_hours)
        self._cache.set(key, snapshot)
        return snapshot

    async def _get(self, url: str, params: dict[str, str | int | float]) -> dict[str, Any]:
        settings = self._settings
        return await fetch_json(
            self._client,
            url,
            params,
            settings.http_timeout_s,
            FAILURE_MESSAGE,
            retries=settings.upstream_retries,
            retry_delay_s=settings.upstream_retry_delay_s,
        )


@lru_cache(maxsize=1)
def load_fixture_snapshot() -> AirSnapshot:
    """Parse the recorded Delhi fixture once."""
    recorded = json.loads(AIR_FIXTURE_PATH.read_text(encoding="utf-8"))
    return parse_snapshot(recorded["air"], recorded["weather"], recorded["past_hours"])


class FixtureAirProvider:
    """Serves the recorded Delhi data for any location: no network (tests, CI, offline demo)."""

    async def fetch(self, location: Location) -> AirSnapshot:
        """Return the recorded snapshot; `location` is accepted to match the AirProvider protocol."""
        return load_fixture_snapshot()


def make_air_provider(settings: Settings, client: httpx.AsyncClient) -> AirProvider:
    """Choose the provider for the configured AQ_MODE."""
    if settings.aq_mode == "fixture":
        return FixtureAirProvider()
    cache: TTLCache[AirSnapshot] = TTLCache(settings.air_cache_ttl_s, settings.cache_max_entries)
    return LiveAirProvider(client, settings, cache)
