from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from thread_tui.api.errors import AmbiguousWriteOutcomeError, NetworkError, PermissionDeniedError
from thread_tui.api.models import (
    DeleteReceipt,
    Page,
    PublishReceipt,
    RepostReceipt,
    ThreadsPost,
    ThreadsProfile,
)
from thread_tui.app import ThreadTuiApp
from thread_tui.config.settings import Settings
from thread_tui.services.timeline import ReadResult
from thread_tui.tui.screens.composer import ComposerScreen
from thread_tui.tui.screens.delete_confirmation import DeleteConfirmationScreen
from thread_tui.tui.screens.post_detail import PostDetailScreen
from thread_tui.tui.screens.profile import ProfileScreen
from thread_tui.tui.screens.repost import RepostScreen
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
        self.publish_error: Exception | None = None
        self.publish_calls: list[tuple[str, str | None]] = []
        self.repost_error: Exception | None = None
        self.repost_calls: list[str] = []
        self.delete_error: Exception | None = None
        self.delete_calls: list[str] = []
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
        if self.posts_page is not None:
            posts.update({post.post_id: post for post in self.posts_page.items})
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

    async def publish_text_post(self, text: str) -> PublishReceipt:
        self.publish_calls.append((text, None))
        if self.publish_error is not None:
            raise self.publish_error
        return PublishReceipt(media_id="900")

    async def create_reply(self, text: str, reply_to_id: str) -> PublishReceipt:
        self.publish_calls.append((text, reply_to_id))
        if self.publish_error is not None:
            raise self.publish_error
        return PublishReceipt(media_id="901")

    async def repost_post(self, post_id: str) -> RepostReceipt:
        self.repost_calls.append(post_id)
        if self.repost_error is not None:
            raise self.repost_error
        return RepostReceipt(repost_id="902")

    async def delete_post(self, post_id: str) -> DeleteReceipt:
        self.delete_calls.append(post_id)
        if self.delete_error is not None:
            raise self.delete_error
        if self.posts_page is not None:
            self.posts_page = Page(
                tuple(post for post in self.posts_page.items if post.post_id != post_id),
                self.posts_page.next_cursor,
            )
        return DeleteReceipt(deleted_id=post_id)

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


def test_composer_requires_preview_and_explicit_confirmation() -> None:
    service = FakeService()

    async def scenario(pilot: Any) -> None:
        await pilot.press("c")
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, ComposerScreen)
        screen.query_one("#composer-text").insert("A draft, not yet published.")
        await pilot.pause()
        await pilot.press("tab", "enter")
        await pilot.pause()

        assert "A draft, not yet published." in str(screen.query_one("#composer-preview").render())
        assert service.publish_calls == []

        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(pilot.app.screen, ComposerScreen)
        assert service.publish_calls == []

    run_app(service, scenario)


def test_post_publishes_only_after_preview_and_confirmation() -> None:
    service = FakeService()

    async def scenario(pilot: Any) -> None:
        await pilot.press("c")
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, ComposerScreen)
        screen.query_one("#composer-text").insert("Confirmed post.")
        await pilot.pause()
        await pilot.press("tab", "enter")
        await pilot.pause()
        await pilot.press("tab", "enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()

        assert service.publish_calls == [("Confirmed post.", None)]
        assert "published successfully" in str(screen.query_one("#composer-status").render())
        assert screen.query_one("#composer-publish-button").display is False

    run_app(service, scenario)


def test_reply_composer_targets_only_a_own_top_level_post() -> None:
    service = FakeService()
    own_root = ThreadsPost(
        post_id="777",
        text="My own post",
        username="user",
        timestamp=None,
        media_type="TEXT_POST",
    )
    service.posts_page = Page((own_root,), None)

    async def scenario(pilot: Any) -> None:
        await pilot.press("enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        detail = pilot.app.screen
        assert isinstance(detail, PostDetailScreen)
        await pilot.press("a")
        await pilot.pause()
        composer = pilot.app.screen
        assert isinstance(composer, ComposerScreen)
        composer.query_one("#composer-text").insert("A reply.")
        await pilot.pause()
        await pilot.press("tab", "enter")
        await pilot.pause()
        await pilot.press("tab", "enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()

        assert service.publish_calls == [("A reply.", "777")]
        assert "Reply published successfully" in str(
            composer.query_one("#composer-status").render()
        )

    run_app(service, scenario)


def test_ambiguous_publish_outcome_blocks_retry_and_is_not_success() -> None:
    service = FakeService()
    service.publish_error = AmbiguousWriteOutcomeError("check Threads before retrying")

    async def scenario(pilot: Any) -> None:
        await pilot.press("c")
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, ComposerScreen)
        screen.query_one("#composer-text").insert("Maybe published.")
        await pilot.pause()
        await pilot.press("tab", "enter")
        await pilot.pause()
        await pilot.press("tab", "enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()

        assert service.publish_calls == [("Maybe published.", None)]
        status = str(screen.query_one("#composer-status").render())
        assert "Do not retry" in status
        assert "published successfully" not in status
        assert screen.query_one("#composer-publish-button").display is False

    run_app(service, scenario)


def test_repost_requires_target_preview_and_explicit_confirmation() -> None:
    service = FakeService()

    async def scenario(pilot: Any) -> None:
        await pilot.press("shift+r")
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, RepostScreen)
        screen.query_one("#repost-id-input").value = "111"
        screen.query_one("#repost-preview-button").press()
        await pilot.pause()
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()

        assert "First post" in str(screen.query_one("#repost-preview-body").render())
        assert service.repost_calls == []

        screen.query_one("#repost-confirm-button").press()
        await pilot.pause()
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()

        assert service.repost_calls == ["111"]
        assert "Reposted successfully" in str(screen.query_one("#repost-status").render())
        assert "cannot undo" in str(screen.query_one("#repost-status").render())
        assert screen.query_one("#repost-confirm-button").display is False
        screen.query_one("#repost-close-button").press()
        await pilot.pause()
        assert "Reposted successfully" in str(pilot.app.query_one("#status-line").render())

    run_app(service, scenario)


def test_repost_invalid_media_id_is_rejected_before_preview_lookup() -> None:
    service = FakeService()

    async def scenario(pilot: Any) -> None:
        await pilot.press("shift+r")
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, RepostScreen)
        screen.query_one("#repost-id-input").value = "../me"
        await pilot.press("tab", "enter")
        await pilot.pause()

        assert "media ID is invalid" in str(screen.query_one("#repost-status").render())
        assert service.repost_calls == []

    run_app(service, scenario)


def test_ambiguous_repost_outcome_blocks_retry() -> None:
    service = FakeService()
    service.repost_error = AmbiguousWriteOutcomeError(
        "Check your Threads profile's Reposts tab before retrying."
    )

    async def scenario(pilot: Any) -> None:
        await pilot.press("enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        assert isinstance(pilot.app.screen, PostDetailScreen)
        await pilot.press("shift+r")
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, RepostScreen)
        screen.query_one("#repost-id-input").value = "111"
        screen.query_one("#repost-preview-button").press()
        await pilot.pause()
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        screen.query_one("#repost-confirm-button").press()
        await pilot.pause()
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()

        status = str(screen.query_one("#repost-status").render())
        assert service.repost_calls == ["111"]
        assert "Do not retry" in status
        assert "Reposted successfully" not in status
        assert screen.query_one("#repost-confirm-button").display is False
        screen.query_one("#repost-close-button").press()
        await pilot.pause()
        assert isinstance(pilot.app.screen, PostDetailScreen)
        assert (
            "outcome unknown" in str(pilot.app.screen.query_one("#detail-status").render()).lower()
        )

    run_app(service, scenario)


def test_delete_cancel_shows_post_identifying_confirmation_without_request() -> None:
    service = FakeService()
    own_post = ThreadsPost(
        post_id="777",
        text="My own post",
        username="user",
        timestamp=None,
        media_type="TEXT_POST",
    )
    service.posts_page = Page((own_post,), None)

    async def scenario(pilot: Any) -> None:
        await pilot.press("enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        detail = pilot.app.screen
        assert isinstance(detail, PostDetailScreen)
        assert detail.query_one("#delete-button").display

        await pilot.press("d")
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, DeleteConfirmationScreen)
        preview = str(screen.query_one("#delete-preview-body").render())
        assert "My own post" in preview
        assert "Post ID: 777" in preview

        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(pilot.app.screen, PostDetailScreen)
        assert service.delete_calls == []

    run_app(service, scenario)


def test_repost_facade_does_not_offer_delete_action() -> None:
    service = FakeService()
    repost_facade = ThreadsPost(
        post_id="778",
        text="A repost facade",
        username="user",
        timestamp=None,
        media_type="REPOST_FACADE",
    )
    service.posts_page = Page((repost_facade,), None)

    async def scenario(pilot: Any) -> None:
        await pilot.press("enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        detail = pilot.app.screen
        assert isinstance(detail, PostDetailScreen)
        assert len(detail.query("#delete-button")) == 0

        await pilot.press("d")
        await pilot.pause()
        assert not isinstance(pilot.app.screen, DeleteConfirmationScreen)
        assert service.delete_calls == []

    run_app(service, scenario)


def test_delete_success_returns_home_and_refreshes_posts() -> None:
    service = FakeService()
    own_post = ThreadsPost(
        post_id="777",
        text="Post to delete",
        username="user",
        timestamp=None,
        media_type="TEXT_POST",
    )
    service.posts_page = Page((own_post,), None)

    async def scenario(pilot: Any) -> None:
        await pilot.press("enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("d")
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, DeleteConfirmationScreen)

        screen.query_one("#delete-confirm-button").press()
        await pilot.pause()
        await pilot.app.workers.wait_for_complete()
        assert service.delete_calls == ["777"]
        assert "Deleted successfully" in str(screen.query_one("#delete-status").render())

        screen.query_one("#delete-close-button").press()
        await pilot.pause()
        await pilot.app.workers.wait_for_complete()
        assert not isinstance(pilot.app.screen, DeleteConfirmationScreen)
        assert service.post_calls[-1] == (None, True)
        assert "No posts returned" in str(pilot.app.query_one("#posts-state").render())

    run_app(service, scenario)


def test_delete_permission_error_is_shown_without_false_success() -> None:
    service = FakeService()
    service.delete_error = PermissionDeniedError("threads_delete")
    own_post = ThreadsPost(
        post_id="777",
        text="Post to delete",
        username="user",
        timestamp=None,
        media_type="TEXT_POST",
    )
    service.posts_page = Page((own_post,), None)

    async def scenario(pilot: Any) -> None:
        await pilot.press("enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("d")
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, DeleteConfirmationScreen)
        screen.query_one("#delete-confirm-button").press()
        await pilot.pause()
        await pilot.app.workers.wait_for_complete()

        assert "threads_delete" in str(screen.query_one("#delete-status").render())
        assert "Deleted successfully" not in str(screen.query_one("#delete-status").render())
        assert screen.query_one("#delete-confirm-button").display

    run_app(service, scenario)


def test_ambiguous_delete_locks_action_until_post_is_refreshed() -> None:
    service = FakeService()
    service.delete_error = AmbiguousWriteOutcomeError("refresh My Threads")
    own_post = ThreadsPost(
        post_id="777",
        text="Possibly deleted",
        username="user",
        timestamp=None,
        media_type="TEXT_POST",
    )
    service.posts_page = Page((own_post,), None)

    async def scenario(pilot: Any) -> None:
        await pilot.press("enter")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("d")
        await pilot.pause()
        screen = pilot.app.screen
        assert isinstance(screen, DeleteConfirmationScreen)
        screen.query_one("#delete-confirm-button").press()
        await pilot.pause()
        await pilot.app.workers.wait_for_complete()
        assert "Do not retry" in str(screen.query_one("#delete-status").render())

        screen.query_one("#delete-close-button").press()
        await pilot.pause()
        detail = pilot.app.screen
        assert isinstance(detail, PostDetailScreen)
        assert detail.query_one("#delete-button").disabled
        assert service.delete_calls == ["777"]

        await pilot.press("d")
        await pilot.pause()
        assert isinstance(pilot.app.screen, PostDetailScreen)
        assert service.delete_calls == ["777"]

        await pilot.press("r")
        await pilot.app.workers.wait_for_complete()
        assert not detail.query_one("#delete-button").disabled
        assert service.delete_calls == ["777"]

    run_app(service, scenario)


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
