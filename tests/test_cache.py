import pytest

from thread_tui.services.cache import BoundedTTLCache


def make_cache(
    *,
    ttl: float = 10,
    max_entries: int = 10,
    max_bytes: int = 1000,
    clock,
    size_of=None,
) -> BoundedTTLCache[str, str]:
    return BoundedTTLCache(
        ttl_seconds=ttl,
        max_entries=max_entries,
        max_bytes=max_bytes,
        clock=clock,
        size_of=size_of,
    )


def test_entries_expire_but_remain_available_as_stale() -> None:
    now = [0.0]
    cache = make_cache(ttl=10, clock=lambda: now[0])

    cache.put("key", "value")
    entry = cache.get("key")
    assert entry is not None
    assert entry.value == "value"
    assert entry.is_fresh(now[0])

    now[0] = 10.0
    stale = cache.get("key")
    assert stale is not None
    assert stale.value == "value"
    assert not stale.is_fresh(now[0])


def test_entry_limit_evicts_least_recently_used() -> None:
    cache = make_cache(max_entries=2, clock=lambda: 0.0)

    cache.put("a", "A")
    cache.put("b", "B")
    assert cache.get("a") is not None
    cache.put("c", "C")

    assert cache.get("b") is None
    assert cache.get("a") is not None
    assert cache.get("c") is not None
    assert cache.entry_count == 2


def test_byte_limit_evicts_old_entries() -> None:
    cache = make_cache(
        max_entries=10,
        max_bytes=10,
        clock=lambda: 0.0,
        size_of=lambda value: len(value),
    )

    cache.put("a", "12345")
    cache.put("b", "67890")
    assert cache.byte_size == 10
    cache.put("c", "xyz")
    assert cache.get("a") is None
    assert cache.get("b") is not None
    assert cache.get("c") is not None
    assert cache.byte_size <= 10


def test_value_larger_than_byte_limit_is_not_cached() -> None:
    cache = make_cache(
        max_bytes=5,
        clock=lambda: 0.0,
        size_of=lambda value: len(value),
    )

    cache.put("big", "123456")
    assert cache.get("big") is None
    assert cache.entry_count == 0


def test_delete_and_clear_release_entries() -> None:
    cache = make_cache(clock=lambda: 0.0)
    cache.put("a", "A")
    cache.put("b", "B")

    cache.delete("a")
    assert cache.get("a") is None
    cache.clear()
    assert cache.entry_count == 0
    assert cache.byte_size == 0


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"ttl_seconds": 0, "max_entries": 1, "max_bytes": 1}, "ttl_seconds"),
        ({"ttl_seconds": 1, "max_entries": 0, "max_bytes": 1}, "max_entries"),
        ({"ttl_seconds": 1, "max_entries": 1, "max_bytes": 0}, "max_bytes"),
    ],
)
def test_invalid_bounds_are_rejected(kwargs: dict[str, int], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        BoundedTTLCache(**kwargs)
