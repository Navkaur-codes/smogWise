"""Open-Meteo parsing, the live provider (against a mock transport) and the fixture provider."""

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from app.config import AIR_FIXTURE_PATH, Settings
from app.data.air_quality import (
    FixtureAirProvider,
    LiveAirProvider,
    current_hour_index,
    load_fixture_snapshot,
    make_air_provider,
    parse_snapshot,
    utc_now,
)
from app.data.cache import TTLCache
from app.errors import UpstreamServiceError
from app.schemas import AirSnapshot, ClientWeather, Location

RECORDED = json.loads(AIR_FIXTURE_PATH.read_text(encoding="utf-8"))
DELHI = Location(latitude=28.61, longitude=77.21)
# The fixture was recorded at 14:30 Delhi time; it keeps no UTC offset, so its local times read as UTC here.
RECORDED_NOW = datetime(2026, 11, 29, 14, 30, tzinfo=UTC)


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
    return LiveAirProvider(client, settings, TTLCache(ttl_s=60, max_entries=8), clock=lambda: RECORDED_NOW)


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
    assert first == second  # served from the cache: no extra network calls (checked below)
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


# --- browser-supplied weather ----------------------------------------------------------------

CLIENT_WEATHER = ClientWeather(
    time=RECORDED["weather"]["hourly"]["time"],
    wind_speed_10m=[1.0] * len(RECORDED["weather"]["hourly"]["time"]),
    boundary_layer_height=[42.0] * len(RECORDED["weather"]["hourly"]["time"]),
    temperature_2m=[15.0] * len(RECORDED["weather"]["hourly"]["time"]),
)


def _counting(settings: Settings, weather_status: int = 200) -> tuple[LiveAirProvider, list[str]]:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if "air-quality" in request.url.host:
            return httpx.Response(200, json=RECORDED["air"])
        return httpx.Response(weather_status, json=RECORDED["weather"])

    return _live(handler, settings), hosts


def test_browser_weather_skips_the_server_weather_call(settings: Settings) -> None:
    provider, hosts = _counting(settings)
    snapshot = asyncio.run(provider.fetch(DELHI, CLIENT_WEATHER))
    assert hosts == ["air-quality-api.open-meteo.com"]
    assert snapshot.current.boundary_layer_m == 42.0


def test_browser_weather_is_never_cached_for_other_visitors(settings: Settings) -> None:
    provider, hosts = _counting(settings)
    asyncio.run(provider.fetch(DELHI, CLIENT_WEATHER))
    snapshot = asyncio.run(provider.fetch(DELHI))  # next visitor sends no weather
    assert hosts.count("api.open-meteo.com") == 1  # the server fetched its own weather
    assert snapshot.current.boundary_layer_m != 42.0


def test_trusted_server_weather_wins_over_browser_weather(settings: Settings) -> None:
    provider, _ = _counting(settings)
    asyncio.run(provider.fetch(DELHI))  # caches server weather
    snapshot = asyncio.run(provider.fetch(DELHI, CLIENT_WEATHER))
    assert snapshot.current.boundary_layer_m != 42.0


def test_failed_server_weather_is_not_cached(settings: Settings) -> None:
    provider, hosts = _counting(settings, weather_status=429)
    asyncio.run(provider.fetch(DELHI))
    asyncio.run(provider.fetch(DELHI))
    assert hosts.count("api.open-meteo.com") == 4  # each request retried once; nothing cached
    assert hosts.count("air-quality-api.open-meteo.com") == 1  # air data stays cached


# --- choosing "now" from the clock -----------------------------------------------------------

HOURS = {"utc_offset_seconds": 19_800, "hourly": {"time": ["2026-11-29T20:00", "2026-11-29T21:00", "2026-11-29T22:00"]}}


@pytest.mark.parametrize(
    ("now_utc", "expected"),
    [
        (datetime(2026, 11, 29, 16, 41, tzinfo=UTC), 2),  # 22:11 in Delhi -> the 22:00 hour
        (datetime(2026, 11, 29, 15, 30, tzinfo=UTC), 1),  # exactly 21:00 local
        (datetime(2026, 11, 29, 10, 0, tzinfo=UTC), 0),  # clock before the data starts
        (datetime(2026, 11, 30, 10, 0, tzinfo=UTC), 2),  # data older than now: newest hour
    ],
)
def test_current_hour_follows_the_local_clock(now_utc: datetime, expected: int) -> None:
    assert current_hour_index(HOURS, now_utc) == expected


def test_current_hour_rejects_malformed_times() -> None:
    with pytest.raises(UpstreamServiceError):
        current_hour_index({"hourly": {"time": ["soon"]}}, utc_now())


def test_live_snapshot_starts_at_the_current_local_hour(settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = RECORDED["air"] if "air-quality" in request.url.host else RECORDED["weather"]
        return httpx.Response(200, json=body)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    an_hour_later = LiveAirProvider(
        client, settings, TTLCache(60, 8), clock=lambda: datetime(2026, 11, 29, 15, 5, tzinfo=UTC)
    )
    snapshot = asyncio.run(an_hour_later.fetch(DELHI))
    assert snapshot.current.time == datetime(2026, 11, 29, 15, 0)
    assert len(snapshot.history) == RECORDED["past_hours"] + 1
