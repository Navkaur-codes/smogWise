"""One place that calls upstream JSON APIs: one retry for transient failures, a logged cause, a user-safe error."""

import asyncio
import logging
from typing import Any

import httpx

from app.errors import UpstreamServiceError

logger = logging.getLogger(__name__)

# Rate limiting (shared cloud IPs often hit it) and server-side errors are worth one more try.
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_REASON_CHARS = 200


def _reason(response: httpx.Response) -> str:
    """Open-Meteo explains errors as {"error": true, "reason": "..."}; fall back to the status phrase."""
    try:
        payload = response.json()
    except ValueError:
        return response.reason_phrase
    reason = payload.get("reason") if isinstance(payload, dict) else None
    return str(reason or response.reason_phrase)[:MAX_REASON_CHARS]


async def _get_once(
    client: httpx.AsyncClient, url: str, params: dict[str, str | int | float], timeout_s: float
) -> httpx.Response | None:
    """One GET. Returns None after logging a network error or timeout."""
    try:
        return await client.get(url, params=params, timeout=timeout_s)
    except httpx.HTTPError as exc:
        logger.warning("upstream %s failed: %s", httpx.URL(url).host, type(exc).__name__)
        return None


def _payload(host: str, response: httpx.Response | None, failure_message: str) -> dict[str, Any]:
    """The JSON object from a final response, or UpstreamServiceError with the cause logged."""
    if response is None:
        raise UpstreamServiceError(failure_message)
    if response.is_error:
        logger.warning("upstream %s returned %d: %s", host, response.status_code, _reason(response))
        raise UpstreamServiceError(failure_message)
    try:
        payload = response.json()
    except ValueError as exc:
        logger.warning("upstream %s returned invalid JSON", host)
        raise UpstreamServiceError(failure_message) from exc
    if not isinstance(payload, dict):
        logger.warning("upstream %s returned a non-object JSON payload", host)
        raise UpstreamServiceError(failure_message)
    return payload


async def fetch_json(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, str | int | float],
    timeout_s: float,
    failure_message: str,
    *,
    retries: int = 1,
    retry_delay_s: float = 1.0,
) -> dict[str, Any]:
    """GET a JSON object. Retries transient failures, logs the cause, raises UpstreamServiceError on failure."""
    attempt = 0
    while True:
        response = await _get_once(client, url, params, timeout_s)
        transient = response is None or response.status_code in RETRY_STATUSES
        if not transient or attempt >= retries:
            return _payload(httpx.URL(url).host, response, failure_message)
        attempt += 1
        await asyncio.sleep(retry_delay_s)
