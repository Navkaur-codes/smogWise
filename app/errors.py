"""User-facing errors. Each carries a message that is safe to show and the HTTP status it maps to."""


class SmogWiseError(Exception):
    """Base error whose message is safe to show to the user."""

    status_code = 500

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code


class InvalidRequestError(SmogWiseError):
    """The request is well-formed JSON but asks for something outside the allowed limits."""

    status_code = 400


class UpstreamServiceError(SmogWiseError):
    """An external data service (air quality, weather, geocoding) failed or returned unusable data."""

    status_code = 503


class LLMServiceError(SmogWiseError):
    """The AI service failed, was busy, or returned an unusable response."""

    status_code = 502


class LLMNotConfiguredError(SmogWiseError):
    """Live AI mode is selected but no API key is configured."""

    status_code = 503


class RateLimitExceededError(SmogWiseError):
    """Too many requests from one client."""

    status_code = 429


class SampleUnavailableError(SmogWiseError):
    """The bundled sample plan is missing or invalid."""

    status_code = 503
