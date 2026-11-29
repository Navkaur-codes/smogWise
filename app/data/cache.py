"""A small, bounded, time-based cache for upstream API results.

Open-Meteo updates hourly, so repeat requests for the same rounded location within the TTL
are served from memory. Size is capped (oldest entries evicted first) so memory stays bounded.
"""

import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Generic, TypeVar

ValueT = TypeVar("ValueT")


class TTLCache(Generic[ValueT]):
    """Least-recently-inserted eviction with per-entry expiry. Not thread-safe; used from one event loop."""

    def __init__(self, ttl_s: float, max_entries: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl_s = ttl_s
        self._max_entries = max_entries
        self._clock = clock
        self._entries: OrderedDict[str, tuple[float, ValueT]] = OrderedDict()

    def get(self, key: str) -> ValueT | None:
        """Return the cached value, or None if missing or expired."""
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if self._clock() >= expires_at:
            del self._entries[key]
            return None
        return value

    def set(self, key: str, value: ValueT) -> None:
        """Store a value, evicting the oldest entries once the size cap is reached."""
        self._entries.pop(key, None)
        while len(self._entries) >= self._max_entries:
            self._entries.popitem(last=False)
        self._entries[key] = (self._clock() + self._ttl_s, value)

    def __len__(self) -> int:
        return len(self._entries)
