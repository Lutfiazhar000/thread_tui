from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Generic, TypeVar

KeyT = TypeVar("KeyT")
ValueT = TypeVar("ValueT")


@dataclass(frozen=True, slots=True)
class CacheEntry(Generic[ValueT]):
    value: ValueT
    expires_at: float
    size_bytes: int

    def is_fresh(self, now: float) -> bool:
        return now < self.expires_at


class BoundedTTLCache(Generic[KeyT, ValueT]):
    """Small LRU cache with a TTL, entry limit, and approximate byte limit.

    Expired entries remain readable so services can fall back to stale data when a
    refresh fails. They are evicted by the same entry and byte bounds as fresh entries.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float,
        max_entries: int,
        max_bytes: int,
        clock: Callable[[], float] = time.monotonic,
        size_of: Callable[[ValueT], int] | None = None,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive.")
        if max_entries < 1:
            raise ValueError("max_entries must be positive.")
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive.")
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._clock = clock
        self._size_of = size_of or _approximate_size
        self._entries: OrderedDict[KeyT, CacheEntry[ValueT]] = OrderedDict()
        self._byte_size = 0

    @property
    def entry_count(self) -> int:
        return len(self._entries)

    @property
    def byte_size(self) -> int:
        return self._byte_size

    def get(self, key: KeyT) -> CacheEntry[ValueT] | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        self._entries.move_to_end(key)
        return entry

    def put(self, key: KeyT, value: ValueT) -> None:
        size = max(1, self._size_of(value))
        if size > self._max_bytes:
            return
        previous = self._entries.pop(key, None)
        if previous is not None:
            self._byte_size -= previous.size_bytes
        while self._entries and (
            len(self._entries) >= self._max_entries or self._byte_size + size > self._max_bytes
        ):
            _, removed = self._entries.popitem(last=False)
            self._byte_size -= removed.size_bytes
        self._entries[key] = CacheEntry(
            value=value,
            expires_at=self._clock() + self._ttl_seconds,
            size_bytes=size,
        )
        self._byte_size += size

    def delete(self, key: KeyT) -> None:
        removed = self._entries.pop(key, None)
        if removed is not None:
            self._byte_size -= removed.size_bytes

    def clear(self) -> None:
        self._entries.clear()
        self._byte_size = 0


def _approximate_size(value: object) -> int:
    return len(repr(value).encode("utf-8", errors="replace"))
