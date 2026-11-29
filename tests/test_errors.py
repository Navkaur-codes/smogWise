"""User-facing errors carry a safe message and the right HTTP status."""

from app.errors import LLMServiceError, RateLimitExceededError, SmogWiseError, UpstreamServiceError


def test_default_status_codes() -> None:
    assert SmogWiseError("x").status_code == 500
    assert UpstreamServiceError("x").status_code == 503
    assert LLMServiceError("x").status_code == 502
    assert RateLimitExceededError("x").status_code == 429


def test_status_can_be_overridden_per_instance() -> None:
    error = UpstreamServiceError("Not found", status_code=404)
    assert (error.status_code, error.message, str(error)) == (404, "Not found", "Not found")
    assert UpstreamServiceError("x").status_code == 503
