from __future__ import annotations

from collections.abc import Mapping

import pytest

from thread_tui.api.base import CapabilitySpec
from thread_tui.api.errors import (
    AmbiguousWriteOutcomeError,
    NetworkError,
    PermissionDeniedError,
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
from thread_tui.services.timeline import TimelineService

PROFILE = ThreadsProfile(user_id="1", username="user", name="User")
POST = ThreadsPost(
    post_id="111",
    text="Hello",
    username="user",
    timestamp=None,
)
REPLY = ThreadsPost(
    post_id="222",
    text="Reply",
    username="user",
    timestamp=None,
    is_reply=True,
)


class FakeAdapter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []
        self.error: Exception | None = None
        self.closed = False

    @property
    def capabilities(self) -> Mapping[str, CapabilitySpec]:
        return {}

    async def get_current_profile(self) -> ThreadsProfile:
        self.calls.append(("profile", None))
        if self.error is not None:
            raise self.error
        return PROFILE

    async def get_own_posts(
        self,
        *,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]:
        self.calls.append(("posts", (after, limit)))
        if self.error is not None:
            raise self.error
        return Page(items=(POST,), next_cursor="NEXT")

    async def get_post(self, post_id: str) -> ThreadsPost:
        self.calls.append(("post", post_id))
        if self.error is not None:
            raise self.error
        return POST

    async def get_post_replies(
        self,
        post_id: str,
        *,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]:
        self.calls.append(("replies", (post_id, after, limit)))
        if self.error is not None:
            raise self.error
        return Page(items=(REPLY,), next_cursor=None)

    async def publish_text_post(self, text: str) -> PublishReceipt:
        self.calls.append(("publish", text))
        if self.error is not None:
            raise self.error
        return PublishReceipt(media_id="333")

    async def create_reply(self, text: str, reply_to_id: str) -> PublishReceipt:
        self.calls.append(("create_reply", (text, reply_to_id)))
        if self.error is not None:
            raise self.error
        return PublishReceipt(media_id="444")

    async def repost_post(self, post_id: str) -> RepostReceipt:
        self.calls.append(("repost", post_id))
        if self.error is not None:
            raise self.error
        return RepostReceipt(repost_id="555")

    async def delete_post(self, post_id: str) -> DeleteReceipt:
        self.calls.append(("delete", post_id))
        if self.error is not None:
            raise self.error
        return DeleteReceipt(deleted_id=post_id)

    async def aclose(self) -> None:
        self.closed = True


def test_live_read_is_cached_within_ttl() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=300), clock=lambda: 0.0)

    first = _run(service.get_posts())
    second = _run(service.get_posts())

    assert first.source == "live"
    assert second.source == "cache"
    assert second.value == first.value
    assert len(adapter.calls) == 1


def test_refresh_bypasses_fresh_cache() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=300), clock=lambda: 0.0)

    _run(service.get_posts())
    refreshed = _run(service.get_posts(refresh=True))

    assert refreshed.source == "live"
    assert len(adapter.calls) == 2


def test_stale_cache_is_used_when_a_refresh_fails() -> None:
    now = [0.0]
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=10), clock=lambda: now[0])
    _run(service.get_posts())

    now[0] = 11.0
    adapter.error = NetworkError("offline")
    stale = _run(service.get_posts())

    assert stale.source == "stale"
    assert stale.value.items[0].post_id == "111"
    assert stale.warning is not None
    assert "offline" in stale.warning


def test_permission_errors_are_not_hidden_by_stale_cache() -> None:
    now = [0.0]
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=10), clock=lambda: now[0])
    _run(service.get_replies("111"))

    now[0] = 11.0
    adapter.error = PermissionDeniedError("threads_read_replies missing")
    with pytest.raises(PermissionDeniedError):
        _run(service.get_replies("111"))


def test_server_errors_on_first_read_are_raised() -> None:
    adapter = FakeAdapter()
    adapter.error = ServerError("Threads returned a server error.")
    service = TimelineService(adapter, Settings(cache_ttl_seconds=10), clock=lambda: 0.0)

    with pytest.raises(ServerError):
        _run(service.get_profile())


def test_zero_ttl_disables_caching() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=0), clock=lambda: 0.0)

    first = _run(service.get_profile())
    second = _run(service.get_profile())

    assert first.source == "live"
    assert second.source == "live"
    assert len(adapter.calls) == 2


def test_clear_cache_forces_a_live_read() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=300), clock=lambda: 0.0)
    _run(service.get_profile())

    service.clear_cache()
    result = _run(service.get_profile())

    assert result.source == "live"
    assert len(adapter.calls) == 2


def test_confirmed_publish_invalidates_read_cache() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=300), clock=lambda: 0.0)
    _run(service.get_posts())

    receipt = _run(service.publish_text_post("Published"))
    refreshed = _run(service.get_posts())

    assert receipt == PublishReceipt(media_id="333")
    assert refreshed.source == "live"
    assert len([call for call in adapter.calls if call[0] == "posts"]) == 2


def test_ambiguous_publish_invalidates_read_cache_without_success_result() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=300), clock=lambda: 0.0)
    _run(service.get_posts())
    adapter.error = AmbiguousWriteOutcomeError("check Threads")

    with pytest.raises(AmbiguousWriteOutcomeError):
        _run(service.publish_text_post("Maybe published"))

    adapter.error = None
    refreshed = _run(service.get_posts())

    assert refreshed.source == "live"
    assert len([call for call in adapter.calls if call[0] == "posts"]) == 2


def test_confirmed_repost_invalidates_read_cache() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=300), clock=lambda: 0.0)
    _run(service.get_posts())

    receipt = _run(service.repost_post("123"))
    refreshed = _run(service.get_posts())

    assert receipt == RepostReceipt(repost_id="555")
    assert refreshed.source == "live"
    assert len([call for call in adapter.calls if call[0] == "posts"]) == 2


def test_ambiguous_repost_invalidates_cache_without_success_result() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=300), clock=lambda: 0.0)
    _run(service.get_posts())
    adapter.error = AmbiguousWriteOutcomeError("check Reposts tab")

    with pytest.raises(AmbiguousWriteOutcomeError):
        _run(service.repost_post("123"))

    adapter.error = None
    refreshed = _run(service.get_posts())

    assert refreshed.source == "live"
    assert len([call for call in adapter.calls if call[0] == "posts"]) == 2


def test_confirmed_delete_invalidates_read_cache() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=300), clock=lambda: 0.0)
    _run(service.get_posts())

    receipt = _run(service.delete_post("111"))
    refreshed = _run(service.get_posts())

    assert receipt == DeleteReceipt(deleted_id="111")
    assert refreshed.source == "live"
    assert len([call for call in adapter.calls if call[0] == "posts"]) == 2


def test_ambiguous_delete_invalidates_cache_without_success_result() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=300), clock=lambda: 0.0)
    _run(service.get_posts())
    adapter.error = AmbiguousWriteOutcomeError("refresh My Threads")

    with pytest.raises(AmbiguousWriteOutcomeError):
        _run(service.delete_post("111"))

    adapter.error = None
    refreshed = _run(service.get_posts())

    assert refreshed.source == "live"
    assert len([call for call in adapter.calls if call[0] == "posts"]) == 2


def test_configured_page_size_and_cursor_are_passed_to_adapter() -> None:
    adapter = FakeAdapter()
    service = TimelineService(
        adapter,
        Settings(page_size=7, cache_ttl_seconds=0),
        clock=lambda: 0.0,
    )

    _run(service.get_posts(cursor="CURSOR"))

    assert adapter.calls[0] == ("posts", ("CURSOR", 7))


def test_profile_posts_and_replies_are_cached_under_separate_keys() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(cache_ttl_seconds=300), clock=lambda: 0.0)

    _run(service.get_profile())
    _run(service.get_profile())
    _run(service.get_posts())
    _run(service.get_posts())
    _run(service.get_post("111"))
    _run(service.get_post("111"))
    _run(service.get_replies("111"))
    _run(service.get_replies("111"))

    assert len(adapter.calls) == 4


def test_close_is_delegated_to_adapter() -> None:
    adapter = FakeAdapter()
    service = TimelineService(adapter, Settings(), clock=lambda: 0.0)

    _run(service.aclose())

    assert adapter.closed


def _run(awaitable):
    import asyncio

    return asyncio.run(awaitable)
