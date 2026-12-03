from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Generic, Literal, Protocol, TypeVar, cast

from thread_tui.api.base import ThreadsApiAdapter
from thread_tui.api.errors import (
    AmbiguousWriteOutcomeError,
    NetworkError,
    RateLimitedError,
    ServerError,
)
from thread_tui.api.models import (
    DeleteReceipt,
    Page,
    PublishReceipt,
    RepostReceipt,
    ThreadsPost,
    ThreadsProfile,
)
from thread_tui.config.settings import Settings
from thread_tui.services.cache import BoundedTTLCache, CacheEntry

ValueT = TypeVar("ValueT")
ResultSource = Literal["live", "cache", "stale"]
CacheKey = tuple[str, ...]

CACHE_MAX_ENTRIES = 128
CACHE_MAX_BYTES = 1_000_000


@dataclass(frozen=True, slots=True)
class ReadResult(Generic[ValueT]):
    value: ValueT
    source: ResultSource
    warning: str | None = None


class ReadService(Protocol):
    async def get_profile(self, *, refresh: bool = False) -> ReadResult[ThreadsProfile]: ...

    async def get_posts(
        self,
        *,
        cursor: str | None = None,
        refresh: bool = False,
    ) -> ReadResult[Page[ThreadsPost]]: ...

    async def get_post(self, post_id: str, *, refresh: bool = False) -> ReadResult[ThreadsPost]: ...

    async def get_replies(
        self,
        post_id: str,
        *,
        cursor: str | None = None,
        refresh: bool = False,
    ) -> ReadResult[Page[ThreadsPost]]: ...

    def clear_cache(self) -> None: ...

    async def aclose(self) -> None: ...


class ThreadsService(ReadService, Protocol):
    async def publish_text_post(self, text: str) -> PublishReceipt: ...

    async def create_reply(self, text: str, reply_to_id: str) -> PublishReceipt: ...

    async def repost_post(self, post_id: str) -> RepostReceipt: ...

    async def delete_post(self, post_id: str) -> DeleteReceipt: ...


class TimelineService:
    """Coordinates read use cases, bounded caching, and stale-data fallback."""

    def __init__(
        self,
        adapter: ThreadsApiAdapter,
        settings: Settings,
        *,
        cache: BoundedTTLCache[CacheKey, object] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._adapter = adapter
        self._settings = settings
        self._clock = clock
        if cache is not None:
            self._cache: BoundedTTLCache[CacheKey, object] | None = cache
        elif settings.cache_ttl_seconds > 0:
            self._cache = BoundedTTLCache(
                ttl_seconds=settings.cache_ttl_seconds,
                max_entries=CACHE_MAX_ENTRIES,
                max_bytes=CACHE_MAX_BYTES,
                clock=clock,
            )
        else:
            self._cache = None

    async def get_profile(self, *, refresh: bool = False) -> ReadResult[ThreadsProfile]:
        return await self._read(
            ("profile",),
            self._adapter.get_current_profile,
            refresh=refresh,
        )

    async def get_posts(
        self,
        *,
        cursor: str | None = None,
        refresh: bool = False,
    ) -> ReadResult[Page[ThreadsPost]]:
        async def fetch() -> Page[ThreadsPost]:
            return await self._adapter.get_own_posts(
                after=cursor,
                limit=self._settings.page_size,
            )

        return await self._read(
            ("posts", cursor or ""),
            fetch,
            refresh=refresh,
        )

    async def get_post(self, post_id: str, *, refresh: bool = False) -> ReadResult[ThreadsPost]:
        async def fetch() -> ThreadsPost:
            return await self._adapter.get_post(post_id)

        return await self._read(("post", post_id), fetch, refresh=refresh)

    async def get_replies(
        self,
        post_id: str,
        *,
        cursor: str | None = None,
        refresh: bool = False,
    ) -> ReadResult[Page[ThreadsPost]]:
        async def fetch() -> Page[ThreadsPost]:
            return await self._adapter.get_post_replies(
                post_id,
                after=cursor,
                limit=self._settings.page_size,
            )

        return await self._read(
            ("replies", post_id, cursor or ""),
            fetch,
            refresh=refresh,
        )

    async def publish_text_post(self, text: str) -> PublishReceipt:
        try:
            receipt = await self._adapter.publish_text_post(text)
        except AmbiguousWriteOutcomeError:
            self.clear_cache()
            raise
        self.clear_cache()
        return receipt

    async def create_reply(self, text: str, reply_to_id: str) -> PublishReceipt:
        try:
            receipt = await self._adapter.create_reply(text, reply_to_id)
        except AmbiguousWriteOutcomeError:
            self.clear_cache()
            raise
        self.clear_cache()
        return receipt

    async def repost_post(self, post_id: str) -> RepostReceipt:
        try:
            receipt = await self._adapter.repost_post(post_id)
        except AmbiguousWriteOutcomeError:
            self.clear_cache()
            raise
        self.clear_cache()
        return receipt

    async def delete_post(self, post_id: str) -> DeleteReceipt:
        try:
            receipt = await self._adapter.delete_post(post_id)
        except AmbiguousWriteOutcomeError:
            self.clear_cache()
            raise
        self.clear_cache()
        return receipt

    def clear_cache(self) -> None:
        if self._cache is not None:
            self._cache.clear()

    async def aclose(self) -> None:
        await self._adapter.aclose()

    async def _read(
        self,
        key: CacheKey,
        fetch: Callable[[], Awaitable[ValueT]],
        *,
        refresh: bool,
    ) -> ReadResult[ValueT]:
        entry: CacheEntry[object] | None = None
        if self._cache is not None and not refresh:
            entry = self._cache.get(key)
            if entry is not None and entry.is_fresh(self._clock()):
                return ReadResult(cast(ValueT, entry.value), "cache")

        try:
            value = await fetch()
        except (NetworkError, RateLimitedError, ServerError) as exc:
            if entry is not None:
                return ReadResult(
                    cast(ValueT, entry.value),
                    "stale",
                    warning=f"Showing stale cached data: {exc}",
                )
            raise

        if self._cache is not None:
            self._cache.put(key, value)
        return ReadResult(value, "live")
