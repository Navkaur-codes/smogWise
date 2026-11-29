"""In-memory, per-IP sliding-window rate limiting.

Per process only: counts reset on restart and are not shared between instances, which is
enough for a single free-tier instance. Memory stays bounded by purging idle clients.
"""

import ipaddress
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import Request

from app.errors import RateLimitExceededError

_MAX_TRACKED_CLIENTS = 10_000


class RateLimiter:
    """Allows `max_requests` per `window_s` seconds for each key."""

    def __init__(
        self, max_requests: int, window_s: float, message: str, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._max_requests = max_requests
        self._window_s = window_s
        self._message = message
        self._clock = clock
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        """Record a request for `key`, or raise RateLimitExceededError if its window is full."""
        now = self._clock()
        with self._lock:
            if len(self._hits) > _MAX_TRACKED_CLIENTS:
                self._purge_stale(now)
            hits = self._hits[key]
            while hits and hits[0] <= now - self._window_s:
                hits.popleft()
            if len(hits) >= self._max_requests:
                raise RateLimitExceededError(self._message)
            hits.append(now)

    def _purge_stale(self, now: float) -> None:
        """Forget clients with no requests inside the window."""
        cutoff = now - self._window_s
        for key in [key for key, hits in self._hits.items() if not hits or hits[-1] <= cutoff]:
            del self._hits[key]


def client_ip(request: Request) -> str:
    """The visitor's IP: from the trusted proxy header when configured and valid, else the TCP peer."""
    header = request.app.state.client_ip_header
    if header:
        candidate = request.headers.get(header, "").strip()
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            pass
    return request.client.host if request.client else "unknown"


def limit_plans(request: Request) -> None:
    """FastAPI dependency: per-IP limit for plan generation (protects the AI quota)."""
    request.app.state.plan_limiter.check(client_ip(request))


def limit_geocode(request: Request) -> None:
    """FastAPI dependency: per-IP limit for city search."""
    request.app.state.geocode_limiter.check(client_ip(request))
