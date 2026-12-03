from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from thread_tui.api.errors import NetworkError, PermissionDeniedError
from thread_tui.api.models import Page, ThreadsPost, ThreadsProfile
from thread_tui.app import ThreadTuiApp
from thread_tui.config.settings import Settings
from thread_tui.services.timeline import ReadResult
from thread_tui.tui.screens.post_detail import PostDetailScreen
from thread_tui.tui.screens.profile import ProfileScreen
from thread_tui.tui.widgets import PostListView


def make_post(post_id: str, text: str) -> ThreadsPost:
    return ThreadsPost(post_id=post_id, text=text, username="user", timestamp=None)


POST_ONE = make_post("111", "First post")
POST_TWO = make_post("222", "Second post")
POST_THREE = make_post("333", "Third post")
REPLY_ONE = make_post("444", "First reply")
REPLY_TWO = make_post("555", "Second reply")
PROFILE = ThreadsProfile(user_id="1", username="user", name="Test User", biography="Bio")


class FakeService:
    def __init__(self) -> None:
        self.posts_error: Exception | None = None
        self.replies_error: Exception | None = None
        self.posts_source = "live"
        self.posts_page: Page[ThreadsPost] | None = None
        self.post_calls: list[tuple[str | None, bool]] = []
        self.reply_calls: list[tuple[str | None, bool]] = []
        self.closed = False

    async def get_profile(self, *, refresh: bool = False) -> ReadResult[ThreadsProfile]:
        return ReadResult(PROFILE, "live")

    async def get_posts(
        self,
        *,
        cursor: str | None = None,
        refresh: bool = False,
    ) -> ReadResult[Page[ThreadsPost]]:
        self.post_calls.append((cursor, refresh))
        if self.posts_error is not None:
            raise self.posts_error
        if self.posts_page is not None:
            return ReadResult(self.posts_page, self.posts_source)
        if cursor is None:
            return ReadResult(Page((POST_ONE, POST_TWO), "NEXT"), self.posts_source)
        return ReadResult(Page((POST_THREE,), None), self.posts_source)

    async def get_post(
        self,
        post_id: str,
        *,
        refresh: bool = False,
    ) -> ReadResult[ThreadsPost]:
        posts = {post.post_id: post for post in (POST_ONE, POST_TWO, REPLY_ONE)}
        return ReadResult(posts.get(post_id, POST_ONE), "live")

    async def get_replies(
        self,
        post_id: str,
        *,
        cursor: str | None = None,
        refresh: bool = False,
    ) -> ReadResult[Page[ThreadsPost]]:
        self.reply_calls.append((cursor, refresh))
        if self.replies_error is not None:
            raise self.replies_error
        return ReadResult(Page((REPLY_ONE, REPLY_TWO), None), "live")

    def clear_cache(self) -> None:
        return None

    async def aclose(self) -> None:
        self.closed = True


def run_app(
    service: FakeService,
    scenario: Callable[[Any], Awaitable[None]],
    *,
    size: tuple[int, int] = (80, 24),
) -> None:
    async def runner() -> None:
        app = ThreadTuiApp(Settings(), service=service)
        async with app.run_test(size=size) as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause()
            await scenario(pilot)

    asyncio.run(runner())


def test_posts_are_rendered_after_loading() -> None:
    service = FakeService()

    async def scenario(pilot: Any) -> None:
        post_list = pilot.app.query_one("#post-list", PostListView)
        status = pilot.app.query_one("#status-line")
        assert len(post_list.children) == 2
        assert "2 posts" in str(status.render())
        assert "live" in str(status.render())

    run_app(service, scenario)


def test_empty_posts_show_an_empty_state() -> None:
    service = FakeService()
    service.posts_page = Page((), None)

    async def scenario(pilot: Any) -> None:
        state = pilot.app.query_one("#posts-state")
        assert "No posts returned" in str(state.render())

    run_app(service, scenario)


def test_post_load_failure_shows_a_distinct_error_state() -> None:
    service = FakeService()
    service.posts_error = NetworkError("The Threads request failed due to a network error.")

    async def scenario(pilot: Any) -> None:
        state = pilot.app.query_one("#posts-state")
        status = pilot.app.query_one("#status-line")
        assert "Could not load posts" in str(state.render())
        assert "network error" in str(state.render())
        assert "Posts unavailable" in str(status.render())

    run_app(service, scenario)


def test_opening_a_post_loads_replies_and_escape_returns_home() -> None:
    service = FakeService()

    async def scenario(pilot: Any) -> None:
        await pilot.press("enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()

        screen = pilot.app.screen
        assert isinstance(screen, PostDetailScreen)
        reply_list = screen.query_one("#reply-list", PostListView)
        assert len(reply_list.children) == 2
        assert "2 replies" in str(screen.query_one("#replies-status").render())

        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(pilot.app.screen, PostDetailScreen)

    run_app(service, scenario)


def test_permission_denied_is_reported_for_replies() -> None:
    service = FakeService()
    service.replies_error = PermissionDeniedError(
        "The account has not granted the required permission(s): "
        "threads_basic, threads_read_replies."
    )

    async def scenario(pilot: Any) -> None:
        await pilot.press("enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, PostDetailScreen)
        status = str(screen.query_one("#replies-status").render())
        assert "threads_read_replies" in status
        assert "unavailable" in status.lower()
        assert len(screen.query_one("#reply-list", PostListView).children) == 0

    run_app(service, scenario)


def test_profile_screen_displays_supported_fields() -> None:
    service = FakeService()

    async def scenario(pilot: Any) -> None:
        await pilot.press("p")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, ProfileScreen)
        body = str(screen.query_one("#profile-body").render())
        assert "@user" in body
        assert "Test User" in body
        assert "Bio" in body

        await pilot.press("h")
        await pilot.pause()
        assert not isinstance(pilot.app.screen, ProfileScreen)

    run_app(service, scenario)


def test_refresh_and_pagination_are_manual() -> None:
    service = FakeService()

    async def scenario(pilot: Any) -> None:
        await pilot.press("r")
        await pilot.app.workers.wait_for_complete()
        assert service.post_calls[-1] == (None, True)

        await pilot.press("n")
        await pilot.app.workers.wait_for_complete()
        assert service.post_calls[-1] == ("NEXT", False)
        post_list = pilot.app.query_one("#post-list", PostListView)
        assert len(post_list.children) == 3

    run_app(service, scenario)


def test_cached_and_stale_sources_are_labelled() -> None:
    service = FakeService()
    service.posts_source = "stale"

    async def scenario(pilot: Any) -> None:
        status = str(pilot.app.query_one("#status-line").render())
        assert "stale cache" in status

    run_app(service, scenario)


def test_service_is_closed_when_the_app_exits() -> None:
    service = FakeService()

    async def runner() -> None:
        app = ThreadTuiApp(Settings(), service=service)
        async with app.run_test(size=(80, 24)):
            await app.workers.wait_for_complete()

    asyncio.run(runner())
    assert service.closed


def test_authenticated_layout_and_detail_handle_a_narrow_terminal() -> None:
    service = FakeService()

    async def scenario(pilot: Any) -> None:
        assert len(pilot.app.query_one("#post-list", PostListView).children) == 2
        await pilot.press("enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        assert isinstance(pilot.app.screen, PostDetailScreen)
        assert len(pilot.app.screen.query_one("#reply-list", PostListView).children) == 2

    run_app(service, scenario, size=(30, 10))
