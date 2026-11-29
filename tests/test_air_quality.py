"""Open-Meteo parsing, the live provider (against a mock transport) and the fixture provider."""

import asyncio
import json
from typing import Any

import httpx
import pytest

from app.config import AIR_FIXTURE_PATH, Settings
from app.data.air_quality import (
    FixtureAirProvider,
    LiveAirProvider,
    load_fixture_snapshot,
    make_air_provider,
    parse_snapshot,
)
from app.data.cache import TTLCache
from app.errors import UpstreamServiceError
from app.schemas import AirSnapshot, Location

RECORDED = json.loads(AIR_FIXTURE_PATH.read_text(encoding="utf-8"))
DELHI = Location(latitude=28.61, longitude=77.21)


def _air(times: list[str], **columns: list[Any]) -> dict[str, Any]:
    return {"latitude": 1.0, "longitude": 2.0, "timezone": "Asia/Kolkata", "hourly": {"time": times, **columns}}


def test_fixture_splits_history_current_and_forecast() -> None:
    snapshot = load_fixture_snapshot()
    assert len(snapshot.history) == RECORDED["past_hours"]
    assert snapshot.hourly[0] == snapshot.current
    assert snapshot.history[-1].time < snapshot.current.time
    assert snapshot.current.readings.pm2_5 is not None
    assert snapshot.current.boundary_layer_m is not None


def test_parse_handles_missing_weather_and_short_columns() -> None:
    air = _air(["2026-11-29T10:00", "2026-11-29T11:00"], pm2_5=[50.0])
    snapshot = parse_snapshot(air, {}, past_hours=0)
    assert snapshot.current.readings.pm2_5 == 50.0
    assert snapshot.hourly[1].readings.pm2_5 is None
    assert snapshot.current.wind_kmh is None


def test_parse_matches_weather_by_timestamp() -> None:
    air = _air(["2026-11-29T10:00"], pm2_5=[50.0])
    weather = {"hourly": {"time": ["2026-11-29T09:00", "2026-11-29T10:00"], "wind_speed_10m": [1.0, 4.0]}}
    assert parse_snapshot(air, weather, past_hours=0).current.wind_kmh == 4.0


@pytest.mark.parametrize(
    "air",
    [
        {"hourly": {"time": []}},  # missing coordinates
        _air([], pm2_5=[]),  # no hours at all
        _air(["2026-11-29T10:00"]),  # only history, no current hour (past_hours=1)
        _air(["not-a-date"]),  # unparsable timestamp
    ],
)
def test_parse_rejects_unusable_payloads(air: dict[str, Any]) -> None:
    with pytest.raises(UpstreamServiceError):
        parse_snapshot(air, {}, past_hours=1)


def _live(handler: Any, settings: Settings) -> LiveAirProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return LiveAirProvider(client, settings, TTLCache(ttl_s=60, max_entries=8))


def test_live_provider_fetches_both_services_once_then_caches(settings: Settings) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        body = RECORDED["air"] if "air-quality" in request.url.host else RECORDED["weather"]
        return httpx.Response(200, json=body)

    provider = _live(handler, settings)
    first = asyncio.run(provider.fetch(DELHI))
    second = asyncio.run(provider.fetch(DELHI))
    assert isinstance(first, AirSnapshot)
    assert first is second
    assert len(calls) == 2
    params = calls[0].url.params
    assert params["past_hours"] == str(settings.history_hours)
    assert params["latitude"] == "28.61"


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(200, text="not json"), httpx.Response(200, json=[1, 2])],
)
def test_live_provider_maps_failures_to_safe_error(settings: Settings, response: httpx.Response) -> None:
    provider = _live(lambda _request: response, settings)
    with pytest.raises(UpstreamServiceError, match="temporarily unavailable"):
        asyncio.run(provider.fetch(DELHI))


def test_live_provider_continues_without_weather(settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "air-quality" in request.url.host:
            return httpx.Response(200, json=RECORDED["air"])
        return httpx.Response(503)

    snapshot = asyncio.run(_live(handler, settings).fetch(DELHI))
    assert snapshot.current.readings.pm2_5 is not None
    assert snapshot.current.boundary_layer_m is None


def test_live_provider_maps_network_errors(settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    with pytest.raises(UpstreamServiceError):
        asyncio.run(_live(handler, settings).fetch(DELHI))


def test_fixture_provider_ignores_location() -> None:
    elsewhere = Location(latitude=19.07, longitude=72.88)
    assert asyncio.run(FixtureAirProvider().fetch(elsewhere)) is load_fixture_snapshot()


def test_make_air_provider_follows_mode(settings: Settings) -> None:
    client = httpx.AsyncClient()
    assert isinstance(make_air_provider(settings, client), FixtureAirProvider)
    live = settings.model_copy(update={"aq_mode": "live"})
    assert isinstance(make_air_provider(live, client), LiveAirProvider)
