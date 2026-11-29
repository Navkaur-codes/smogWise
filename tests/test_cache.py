"""The TTL cache expires entries and never grows past its cap."""

from app.data.cache import TTLCache


class FakeClock:
    """Manually advanced monotonic clock."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_get_returns_value_until_expiry() -> None:
    clock = FakeClock()
    cache: TTLCache[int] = TTLCache(ttl_s=10, max_entries=4, clock=clock)
    cache.set("a", 1)
    clock.now = 9.9
    assert cache.get("a") == 1
    clock.now = 10.0
    assert cache.get("a") is None
    assert len(cache) == 0


def test_missing_key_returns_none() -> None:
    assert TTLCache[int](ttl_s=1, max_entries=1).get("nope") is None


def test_oldest_entry_is_evicted_at_capacity() -> None:
    cache: TTLCache[int] = TTLCache(ttl_s=60, max_entries=2)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("c", 3)
    assert cache.get("a") is None
    assert (cache.get("b"), cache.get("c")) == (2, 3)


def test_overwriting_a_key_refreshes_it_without_growing() -> None:
    cache: TTLCache[int] = TTLCache(ttl_s=60, max_entries=2)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("a", 10)
    assert len(cache) == 2
    cache.set("c", 3)
    assert cache.get("b") is None
    assert cache.get("a") == 10
