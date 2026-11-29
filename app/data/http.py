"""One place that turns upstream HTTP failures into a user-safe error."""

from typing import Any

import httpx

from app.errors import UpstreamServiceError


async def fetch_json(
    client: httpx.AsyncClient, url: str, params: dict[str, str | int | float], timeout_s: float, failure_message: str
) -> dict[str, Any]:
    """GET a JSON object, raising UpstreamServiceError (with a safe message) on any network, HTTP or JSON failure."""
    try:
        response = await client.get(url, params=params, timeout=timeout_s)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise UpstreamServiceError(failure_message) from exc
    if not isinstance(payload, dict):
        raise UpstreamServiceError(failure_message)
    return payload
