"""City search via the free Open-Meteo geocoding API, cached per normalised query."""

from typing import Any

import httpx

from app.config import OPEN_METEO_GEOCODE_URL, Settings
from app.data.cache import TTLCache
from app.data.http import fetch_json
from app.schemas import GeocodeResult

FAILURE_MESSAGE = "City search is temporarily unavailable. Please try again or use your location."


def parse_results(payload: dict[str, Any]) -> list[GeocodeResult]:
    """Convert the API payload into results, skipping malformed entries."""
    results: list[GeocodeResult] = []
    for item in payload.get("results") or []:
        try:
            results.append(
                GeocodeResult(
                    name=item["name"],
                    admin1=item.get("admin1"),
                    country=item.get("country"),
                    latitude=item["latitude"],
                    longitude=item["longitude"],
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return results


class Geocoder:
    """Looks up cities by name. Query length is validated by the API layer before this is called."""

    def __init__(self, client: httpx.AsyncClient, settings: Settings, cache: TTLCache[list[GeocodeResult]]) -> None:
        self._client = client
        self._settings = settings
        self._cache = cache

    async def search(self, query: str) -> list[GeocodeResult]:
        """Return up to `geocode_max_results` matches for a city name."""
        key = " ".join(query.casefold().split())
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        params: dict[str, str | int | float] = {
            "name": query,
            "count": self._settings.geocode_max_results,
            "language": "en",
            "format": "json",
        }
        payload = await fetch_json(
            self._client,
            OPEN_METEO_GEOCODE_URL,
            params,
            self._settings.http_timeout_s,
            FAILURE_MESSAGE,
            retries=self._settings.upstream_retries,
            retry_delay_s=self._settings.upstream_retry_delay_s,
        )
        results = parse_results(payload)
        self._cache.set(key, results)
        return results


def make_geocoder(settings: Settings, client: httpx.AsyncClient) -> Geocoder:
    """Build the geocoder with its own cache."""
    cache: TTLCache[list[GeocodeResult]] = TTLCache(settings.geocode_cache_ttl_s, settings.cache_max_entries)
    return Geocoder(client, settings, cache)
