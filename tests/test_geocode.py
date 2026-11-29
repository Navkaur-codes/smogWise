"""City search: parsing, caching by normalised query, and safe failures."""

import asyncio

import httpx
import pytest

from app.config import Settings
from app.data.geocode import Geocoder, make_geocoder, parse_results
from app.errors import UpstreamServiceError

DELHI = {"name": "New Delhi", "admin1": "Delhi", "country": "India", "latitude": 28.61, "longitude": 77.21}


def test_parse_skips_malformed_entries() -> None:
    results = parse_results({"results": [DELHI, {"name": "No coordinates"}, {"name": "Bad", "latitude": "x"}]})
    assert [r.name for r in results] == ["New Delhi"]


def test_parse_handles_no_results() -> None:
    assert parse_results({}) == []
    assert parse_results({"results": None}) == []


def test_search_sends_limits_and_caches_normalised_query(settings: Settings) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"results": [DELHI]})

    geocoder = make_geocoder(settings, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert isinstance(geocoder, Geocoder)
    first = asyncio.run(geocoder.search("New Delhi"))
    second = asyncio.run(geocoder.search("  new   DELHI "))
    assert first == second
    assert len(calls) == 1
    assert calls[0].url.params["count"] == str(settings.geocode_max_results)


def test_search_failure_is_user_safe(settings: Settings) -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: httpx.Response(503)))
    with pytest.raises(UpstreamServiceError, match="City search"):
        asyncio.run(make_geocoder(settings, client).search("Delhi"))
