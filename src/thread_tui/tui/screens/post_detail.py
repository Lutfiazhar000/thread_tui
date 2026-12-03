from __future__ import annotations

from collections.abc import Callable

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Footer, ListView, Static

from thread_tui.api.errors import NotFoundError, PermissionDeniedError, ThreadsApiError
from thread_tui.api.models import Page, ThreadsPost
from thread_tui.services.timeline import ReadResult, ThreadsService
from thread_tui.tui.formatting import (
    describe_error,
    describe_replies_error,
    format_post_body,
    source_label,
)
from thread_tui.tui.screens.delete_confirmation import (
    DeleteConfirmationScreen,
    DeleteOutcome,
)
from thread_tui.tui.screens.insights import InsightsScreen
from thread_tui.tui.screens.reply_management import (
    ModerationAction,
    ModerationOutcome,
    PendingRepliesScreen,
    ReplyActionConfirmationScreen,
)
from thread_tui.tui.widgets import PostListView, ReplyListItem


class PostDetailScreen(Screen[None]):
    BINDINGS = [
        Binding("escape", "app.go_back", "Back"),
        Binding("r", "refresh", "Refresh"),
        Binding("n", "load_more", "More replies", show=False),
        Binding("p", "app.show_profile", "Profile"),
        Binding("h", "app.show_home", "Home"),
        Binding("?", "app.show_help", "Help"),
        Binding("a", "reply", "Reply", show=False),
        Binding("d", "delete", "Delete", show=False),
        Binding("m", "toggle_reply_visibility", "Hide/unhide reply", show=False),
        Binding("shift+m", "pending_replies", "Pending replies", show=False),
        Binding("i", "insights", "Insights", show=False),
    ]

    CSS = """
    #detail-view {
        height: 1fr;
        padding: 1 2;
    }

    #detail-status {
        margin-bottom: 1;
        color: $text-muted;
    }

    #detail-scroll {
        height: auto;
        max-height: 12;
        border: round $primary;
        padding: 1 2;
        margin-bottom: 1;
    }

    #detail-body {
        height: auto;
    }

    #post-actions {
        height: auto;
        margin-bottom: 1;
    }

    #post-actions Button {
        margin-right: 1;
    }

    #replies-heading {
        margin-top: 1;
    }

    #replies-status {
        margin-bottom: 1;
        color: $text-muted;
    }

    #reply-list {
        height: 1fr;
        border: round $secondary;
    }
    """

    def __init__(
        self,
        service: ThreadsService,
        post: ThreadsPost,
        *,
        on_reply: Callable[[str], None] | None = None,
        can_reply: bool = False,
        on_deleted: Callable[[], None] | None = None,
        can_delete: bool = False,
        can_manage_replies: bool = False,
    ) -> None:
        super().__init__()
        self._service = service
        self._post = post
        self._on_reply = on_reply
        self._can_reply = can_reply
        self._on_deleted = on_deleted
        self._can_delete = can_delete
        self._can_manage_replies = can_manage_replies
        self._next_cursor: str | None = None
        self._reply_ids: set[str] = set()
        self._loading = False
        self._replies_unavailable = False

    def compose(self) -> ComposeResult:
        with Vertical(id="detail-view"):
            yield Static("Post", classes="section-heading")
            yield Static("Loading post…", id="detail-status")
            with VerticalScroll(id="detail-scroll"):
                yield Static(format_post_body(self._post), id="detail-body")
            if self._can_reply or self._can_delete or self._can_manage_replies:
                with Horizontal(id="post-actions"):
                    if self._can_reply:
                        yield Button("Reply to this post", id="reply-button", variant="primary")
                    if self._can_delete:
                        yield Button("Delete this post", id="delete-button", variant="error")
                    if self._can_manage_replies:
                        yield Button(
                            "Pending replies",
                            id="pending-replies-button",
                            variant="primary",
                        )
            yield Static("Replies", id="replies-heading", classes="section-heading")
            yield Static("Loading replies…", id="replies-status")
            yield PostListView(id="reply-list")
        yield Footer()

    def on_mount(self) -> None:
        self.run_worker(self._load(refresh=False), exclusive=True, group="detail")

    def action_refresh(self) -> None:
        self.run_worker(self._load(refresh=True), exclusive=True, group="detail")

    def action_reply(self) -> None:
        if self._can_reply and self._on_reply is not None:
            self._on_reply(self._post.post_id)

    def action_delete(self) -> None:
        if not self._can_delete:
            return
        delete_button = self.query_one("#delete-button", Button)
        if not delete_button.display or delete_button.disabled:
            return
        self.app.push_screen(
            DeleteConfirmationScreen(self._service, self._post),
            callback=self._delete_closed,
        )

    def action_toggle_reply_visibility(self) -> None:
        if not self._can_manage_replies:
            return
        reply = self._selected_reply()
        if reply is None:
            self.query_one("#replies-status", Static).update("Select a top-level reply first.")
            return
        if reply.hide_status in {"NOT_HUSHED", "UNHUSHED"}:
            action: ModerationAction = "hide"
        elif reply.hide_status == "HIDDEN":
            action = "unhide"
        else:
            self.query_one("#replies-status", Static).update(
                "Threads did not return a hide state this client can change."
            )
            return
        self.app.push_screen(
            ReplyActionConfirmationScreen(self._service, reply, action),
            callback=self._reply_moderation_closed,
        )

    def action_pending_replies(self) -> None:
        if self._can_manage_replies:
            self.app.push_screen(PendingRepliesScreen(self._service, self._post.post_id))

    def action_insights(self) -> None:
        self.app.push_screen(InsightsScreen(self._service, self._post.post_id))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "reply-button":
            self.action_reply()
        elif event.button.id == "delete-button":
            self.action_delete()
        elif event.button.id == "pending-replies-button":
            self.action_pending_replies()

    def _selected_reply(self) -> ThreadsPost | None:
        reply_list = self.query_one("#reply-list", PostListView)
        if reply_list.index is None or reply_list.index >= len(reply_list.children):
            return None
        item = reply_list.children[reply_list.index]
        if isinstance(item, ReplyListItem):
            return item.reply
        return None

    def _reply_moderation_closed(self, outcome: ModerationOutcome | None) -> None:
        if outcome is ModerationOutcome.CONFIRMED:
            self.action_refresh()
        elif outcome is ModerationOutcome.UNKNOWN:
            self.query_one("#replies-status", Static).update(
                "Reply moderation outcome unknown. Refresh the conversation before trying again."
            )

    def _delete_closed(self, outcome: DeleteOutcome | None) -> None:
        if outcome is DeleteOutcome.DELETED:
            if self._on_deleted is not None:
                self._on_deleted()
            else:
                self.query_one("#detail-status", Static).update("Post deleted successfully.")
        elif outcome is DeleteOutcome.UNKNOWN:
            if self._can_delete:
                self.query_one("#delete-button", Button).disabled = True
            self.query_one("#detail-status", Static).update(
                "Delete outcome unknown. Press r to check the post; do not retry before "
                "refreshing My Threads."
            )

    def action_load_more(self) -> None:
        if self._loading or self._replies_unavailable or self._next_cursor is None:
            return
        self.run_worker(self._load_more(), exclusive=True, group="replies-more")

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "reply-list":
            return
        item = event.item
        if isinstance(item, ReplyListItem):
            self.app.push_screen(
                PostDetailScreen(
                    self._service,
                    item.reply,
                    on_reply=self._on_reply,
                )
            )

    async def _load(self, *, refresh: bool) -> None:
        self._loading = True
        self._replies_unavailable = False
        status = self.query_one("#detail-status", Static)
        replies_status = self.query_one("#replies-status", Static)
        reply_list = self.query_one("#reply-list", PostListView)
        status.update("Loading post…")
        replies_status.update("Loading replies…")
        await reply_list.clear()
        self._reply_ids.clear()
        self._next_cursor = None

        post_note = "Using the post selected from the timeline"
        try:
            result = await self._service.get_post(self._post.post_id, refresh=refresh)
        except NotFoundError as exc:
            self._can_reply = False
            self._can_delete = False
            status.update(
                f"{describe_error(exc)} The post may have been deleted. "
                "Return to My Threads and refresh to verify."
            )
            self.query_one("#detail-body", Static).update("Post unavailable.")
            self.query_one("#detail-scroll", VerticalScroll).display = False
            self.query_one("#replies-heading", Static).display = False
            replies_status.update("")
            replies_status.display = False
            reply_list.display = False
            if self._can_reply:
                self.query_one("#reply-button", Button).display = False
            if self._can_delete:
                self.query_one("#delete-button", Button).display = False
            if self._can_manage_replies:
                self.query_one("#pending-replies-button", Button).display = False
            self._loading = False
            return
        except ThreadsApiError as exc:
            post_note = describe_error(exc)
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.log.error("Unexpected post detail error: %s", type(exc).__name__)
            post_note = describe_error(exc)
        else:
            self._post = result.value
            if self._can_delete and self._post.media_type == "REPOST_FACADE":
                self._can_delete = False
                self.query_one("#delete-button", Button).display = False
            post_note = source_label(result)

        self.query_one("#detail-scroll", VerticalScroll).display = True
        self.query_one("#detail-body", Static).update(format_post_body(self._post))
        if self._can_reply:
            self.query_one("#reply-button", Button).display = True
        if self._can_delete:
            delete_button = self.query_one("#delete-button", Button)
            delete_button.display = True
            delete_button.disabled = False
        if self._can_manage_replies:
            self.query_one("#pending-replies-button", Button).display = True
        status.update(f"Post • {post_note}")

        try:
            replies = await self._service.get_replies(
                self._post.post_id,
                refresh=refresh,
            )
        except PermissionDeniedError as exc:
            self._replies_unavailable = True
            replies_status.update(describe_replies_error(exc))
        except ThreadsApiError as exc:
            replies_status.update(f"Replies failed — {describe_error(exc)}")
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.log.error("Unexpected replies error: %s", type(exc).__name__)
            replies_status.update(f"Replies failed — {describe_error(exc)}")
        else:
            self._next_cursor = replies.value.next_cursor
            await self._append_replies(replies.value.items)
            replies_status.update(self._replies_status_text(replies))
        finally:
            self._loading = False

    async def _load_more(self) -> None:
        if self._next_cursor is None:
            return
        self._loading = True
        replies_status = self.query_one("#replies-status", Static)
        replies_status.update("Loading more replies…")
        try:
            result = await self._service.get_replies(
                self._post.post_id,
                cursor=self._next_cursor,
            )
        except ThreadsApiError as exc:
            replies_status.update(f"Replies failed — {describe_error(exc)}")
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.log.error("Unexpected replies pagination error: %s", type(exc).__name__)
            replies_status.update(f"Replies failed — {describe_error(exc)}")
        else:
            self._next_cursor = result.value.next_cursor
            await self._append_replies(result.value.items)
            replies_status.update(self._replies_status_text(result))
        finally:
            self._loading = False

    async def _append_replies(self, replies: tuple[ThreadsPost, ...]) -> None:
        new_replies = [reply for reply in replies if reply.post_id not in self._reply_ids]
        if not new_replies:
            return
        self._reply_ids.update(reply.post_id for reply in new_replies)
        reply_list = self.query_one("#reply-list", PostListView)
        await reply_list.extend(ReplyListItem(reply) for reply in new_replies)
        if reply_list.index is None:
            reply_list.index = 0

    def _replies_status_text(self, result: ReadResult[Page[ThreadsPost]]) -> str:
        total = len(self._reply_ids)
        if total == 0:
            return "No replies returned by the API."
        label = source_label(result)
        suffix = " • n for more" if self._next_cursor else ""
        noun = "reply" if total == 1 else "replies"
        return f"{total} {noun} • {label}{suffix}"
