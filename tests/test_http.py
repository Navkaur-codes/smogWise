"""Upstream calls: one retry for transient failures, a logged cause, and a user-safe error."""

import asyncio
import logging

import httpx
import pytest

from app.data.http import fetch_json
from app.errors import UpstreamServiceError

URL = "https://air-quality-api.open-meteo.com/v1/air-quality"


def _fetch(responses: list[httpx.Response | Exception], retries: int = 1) -> tuple[dict, list[httpx.Request]]:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        reply = responses.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    payload = asyncio.run(fetch_json(client, URL, {}, 5, "safe message", retries=retries, retry_delay_s=0))
    return payload, calls


def test_success_needs_one_call() -> None:
    payload, calls = _fetch([httpx.Response(200, json={"ok": True})])
    assert payload == {"ok": True}
    assert len(calls) == 1


@pytest.mark.parametrize(
    "first",
    [httpx.Response(429, json={"reason": "Too many requests"}), httpx.Response(503), httpx.ConnectTimeout("slow")],
)
def test_transient_failure_is_retried_once(first: httpx.Response | Exception) -> None:
    payload, calls = _fetch([first, httpx.Response(200, json={"ok": True})])
    assert payload == {"ok": True}
    assert len(calls) == 2


def test_persistent_rate_limit_logs_open_meteo_reason(caplog: pytest.LogCaptureFixture) -> None:
    limited = httpx.Response(429, json={"error": True, "reason": "Daily API request limit exceeded"})
    with caplog.at_level(logging.WARNING), pytest.raises(UpstreamServiceError, match="safe message"):
        _fetch([limited, limited])
    assert "air-quality-api.open-meteo.com returned 429: Daily API request limit exceeded" in caplog.text


def test_client_errors_are_not_retried(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING), pytest.raises(UpstreamServiceError):
        _fetch([httpx.Response(400, text="plain text")])
    assert "returned 400: Bad Request" in caplog.text


def test_network_failure_after_retry(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING), pytest.raises(UpstreamServiceError):
        _fetch([httpx.ConnectError("down"), httpx.ConnectError("down")])
    assert "ConnectError" in caplog.text


@pytest.mark.parametrize(
    ("response", "logged"),
    [
        (httpx.Response(200, text="not json"), "invalid JSON"),
        (httpx.Response(200, json=[1, 2]), "non-object"),
        (httpx.Response(500, json=["no reason"]), "returned 500: Internal Server Error"),
    ],
)
def test_unusable_payloads(caplog: pytest.LogCaptureFixture, response: httpx.Response, logged: str) -> None:
    with caplog.at_level(logging.WARNING), pytest.raises(UpstreamServiceError):
        _fetch([response], retries=0)
    assert logged in caplog.text
