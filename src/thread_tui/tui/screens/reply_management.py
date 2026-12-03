from __future__ import annotations

from enum import StrEnum
from typing import Literal

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Footer, Static

from thread_tui.api.errors import AmbiguousWriteOutcomeError, ThreadsApiError
from thread_tui.api.models import Page, ThreadsPost
from thread_tui.services.timeline import ReadResult, ThreadsService
from thread_tui.tui.formatting import describe_error, format_reply_summary, source_label
from thread_tui.tui.widgets import PostListView, ReplyListItem

ModerationAction = Literal["hide", "unhide", "approve", "ignore"]


class ModerationOutcome(StrEnum):
    CANCELLED = "cancelled"
    CONFIRMED = "confirmed"
    UNKNOWN = "unknown"


class ReplyActionConfirmationScreen(ModalScreen[ModerationOutcome]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    CSS = """
    #reply-moderation-dialog {
        width: 72;
        max-width: 95%;
        height: auto;
        max-height: 90%;
        padding: 1 2;
        border: round $error;
        background: $surface;
    }

    #moderation-preview,
    #moderation-status {
        height: auto;
        margin-top: 1;
    }

    #moderation-actions {
        height: auto;
        margin-top: 1;
    }

    #moderation-actions Button {
        margin-right: 1;
    }
    """

    def __init__(
        self,
        service: ThreadsService,
        reply: ThreadsPost,
        action: ModerationAction,
    ) -> None:
        super().__init__()
        self._service = service
        self._reply = reply
        self._action = action
        self._busy = False
        self._outcome = ModerationOutcome.CANCELLED

    def compose(self) -> ComposeResult:
        descriptions = {
            "hide": "Hide this top-level reply and its nested replies?",
            "unhide": "Unhide this top-level reply and its nested replies?",
            "approve": "Approve and publish this pending reply?",
            "ignore": "Ignore this pending reply?",
        }
        with Vertical(id="reply-moderation-dialog"):
            yield Static("Confirm reply moderation", classes="section-heading")
            yield Static(descriptions[self._action])
            yield Static(format_reply_summary(self._reply), id="moderation-preview")
            yield Static("No action is sent until you confirm.", id="moderation-status")
            with Vertical(id="moderation-actions"):
                yield Button("Confirm", id="moderation-confirm", variant="error")
                yield Button("Cancel", id="moderation-cancel")
                yield Button("Close", id="moderation-close")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#moderation-close", Button).display = False

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "moderation-confirm":
            self._submit()
        elif event.button.id in {"moderation-cancel", "moderation-close"}:
            if not self._busy:
                self.dismiss(self._outcome)

    def action_cancel(self) -> None:
        if not self._busy:
            self.dismiss(self._outcome)

    def _submit(self) -> None:
        if self._busy:
            return
        self._busy = True
        self.query_one("#moderation-confirm", Button).disabled = True
        self.query_one("#moderation-cancel", Button).disabled = True
        self.query_one("#moderation-status", Static).update("Sending moderation action…")
        self.run_worker(self._moderate(), exclusive=True, group="reply-moderation")

    async def _moderate(self) -> None:
        try:
            if self._action in {"hide", "unhide"}:
                receipt = await self._service.set_reply_hidden(
                    self._reply.post_id,
                    hidden=self._action == "hide",
                )
            else:
                receipt = await self._service.moderate_pending_reply(
                    self._reply.post_id,
                    approve=self._action == "approve",
                )
        except AmbiguousWriteOutcomeError as exc:
            self._finish(ModerationOutcome.UNKNOWN, describe_error(exc))
        except ThreadsApiError as exc:
            self._busy = False
            self.query_one("#moderation-confirm", Button).disabled = False
            self.query_one("#moderation-cancel", Button).disabled = False
            self.query_one("#moderation-status", Static).update(describe_error(exc))
        except Exception as exc:  # pragma: no cover - defensive write boundary
            self.log.error("Unexpected reply moderation error: %s", type(exc).__name__)
            self._finish(
                ModerationOutcome.UNKNOWN,
                "The moderation result could not be confirmed. Refresh Threads before retrying.",
            )
        else:
            if receipt.success:
                self._finish(
                    ModerationOutcome.CONFIRMED,
                    f"{self._action.capitalize()} action confirmed by Threads.",
                )

    def _finish(self, outcome: ModerationOutcome, message: str) -> None:
        self._outcome = outcome
        self._busy = False
        self.query_one("#moderation-confirm", Button).display = False
        self.query_one("#moderation-cancel", Button).display = False
        self.query_one("#moderation-close", Button).display = True
        self.query_one("#moderation-status", Static).update(message)


class PendingRepliesScreen(Screen[None]):
    BINDINGS = [
        Binding("escape", "app.go_back", "Back"),
        Binding("r", "refresh", "Refresh"),
        Binding("n", "load_more", "More", show=False),
        Binding("a", "approve", "Approve"),
        Binding("x", "ignore", "Ignore"),
        Binding("?", "app.show_help", "Help"),
    ]

    CSS = """
    #pending-view {
        height: 1fr;
        padding: 1 2;
    }

    #pending-status {
        height: auto;
        margin-bottom: 1;
        color: $text-muted;
    }

    #pending-replies {
        height: 1fr;
        border: round $primary;
        padding: 0 1;
    }
    """

    def __init__(self, service: ThreadsService, post_id: str) -> None:
        super().__init__()
        self._service = service
        self._post_id = post_id
        self._cursor: str | None = None
        self._replies: dict[str, ThreadsPost] = {}
        self._loading = False

    def compose(self) -> ComposeResult:
        with Vertical(id="pending-view"):
            yield Static("Pending replies", classes="section-heading")
            yield Static(
                "Select a reply, then press a to approve or x to ignore. "
                "Ignored replies may still be approved.",
                id="pending-status",
            )
            yield PostListView(id="pending-replies")
        yield Footer()

    def on_mount(self) -> None:
        self.run_worker(self._load(reset=True), exclusive=True, group="pending-replies")

    def action_refresh(self) -> None:
        self.run_worker(self._load(reset=True), exclusive=True, group="pending-replies")

    def action_load_more(self) -> None:
        if not self._loading and self._cursor is not None:
            self.run_worker(self._load(reset=False), exclusive=True, group="pending-more")

    def action_approve(self) -> None:
        reply = self._selected_reply()
        if reply is None:
            return
        if reply.reply_approval_status not in {"pending", "ignored"}:
            self.query_one("#pending-status", Static).update(
                "Only pending or ignored replies can be approved."
            )
            return
        self._confirm(reply, "approve")

    def action_ignore(self) -> None:
        reply = self._selected_reply()
        if reply is None:
            return
        if reply.reply_approval_status != "pending":
            self.query_one("#pending-status", Static).update("Only pending replies can be ignored.")
            return
        self._confirm(reply, "ignore")

    async def _load(self, *, reset: bool) -> None:
        self._loading = True
        status = self.query_one("#pending-status", Static)
        reply_list = self.query_one("#pending-replies", PostListView)
        status.update("Loading pending replies…")
        if reset:
            self._cursor = None
            self._replies.clear()
            await reply_list.clear()
        try:
            result = await self._service.get_pending_replies(
                self._post_id,
                cursor=None if reset else self._cursor,
                refresh=reset,
            )
        except ThreadsApiError as exc:
            status.update(describe_error(exc))
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.log.error("Unexpected pending replies error: %s", type(exc).__name__)
            status.update(describe_error(exc))
        else:
            await self._append(result, reply_list)
        finally:
            self._loading = False

    async def _append(
        self,
        result: ReadResult[Page[ThreadsPost]],
        reply_list: PostListView,
    ) -> None:
        new_replies = [reply for reply in result.value.items if reply.post_id not in self._replies]
        self._replies.update({reply.post_id: reply for reply in new_replies})
        if new_replies:
            await reply_list.extend(ReplyListItem(reply) for reply in new_replies)
            if reply_list.index is None:
                reply_list.index = 0
        self._cursor = result.value.next_cursor
        if not self._replies:
            message = "No pending or ignored replies were returned."
        else:
            count = len(self._replies)
            noun = "reply" if count == 1 else "replies"
            more = " • n for more" if self._cursor else ""
            message = f"{count} {noun} • {source_label(result)}{more}"
        self.query_one("#pending-status", Static).update(message)

    def _selected_reply(self) -> ThreadsPost | None:
        reply_list = self.query_one("#pending-replies", PostListView)
        if reply_list.index is None or reply_list.index >= len(reply_list.children):
            self.query_one("#pending-status", Static).update("Select a pending reply first.")
            return None
        item = reply_list.children[reply_list.index]
        if isinstance(item, ReplyListItem):
            return item.reply
        return None

    def _confirm(self, reply: ThreadsPost, action: ModerationAction) -> None:
        self.app.push_screen(
            ReplyActionConfirmationScreen(self._service, reply, action),
            callback=self._action_closed,
        )

    def _action_closed(self, outcome: ModerationOutcome | None) -> None:
        if outcome is ModerationOutcome.CONFIRMED:
            self.run_worker(self._load(reset=True), exclusive=True, group="pending-replies")
