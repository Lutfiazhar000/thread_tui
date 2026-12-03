from __future__ import annotations

from enum import StrEnum

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Static

from thread_tui.api.errors import AmbiguousWriteOutcomeError, ThreadsApiError
from thread_tui.api.models import ThreadsPost
from thread_tui.services.timeline import ThreadsService
from thread_tui.tui.formatting import describe_error, format_post_body


class DeleteOutcome(StrEnum):
    CANCELLED = "cancelled"
    DELETED = "deleted"
    UNKNOWN = "unknown"


class DeleteConfirmationScreen(ModalScreen[DeleteOutcome]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    CSS = """
    #delete-dialog {
        width: 76;
        max-width: 95%;
        height: auto;
        max-height: 90%;
        padding: 1 2;
        border: round $error;
        background: $surface;
    }

    #delete-title {
        text-style: bold;
        margin-bottom: 1;
    }

    #delete-preview {
        height: auto;
        max-height: 12;
        padding: 1;
        border: round $secondary;
    }

    #delete-status {
        height: auto;
        margin-top: 1;
        color: $text-muted;
    }

    #delete-actions {
        height: auto;
        margin-top: 1;
    }

    #delete-actions Button {
        margin-right: 1;
    }
    """

    def __init__(self, service: ThreadsService, post: ThreadsPost) -> None:
        super().__init__()
        self._service = service
        self._post = post
        self._submitting = False
        self._outcome = DeleteOutcome.CANCELLED

    def compose(self) -> ComposeResult:
        with Container(id="delete-dialog"):
            yield Static("Delete this post permanently?", id="delete-title")
            yield Static("Review the post before confirming this destructive action.")
            with VerticalScroll(id="delete-preview"):
                yield Static(format_post_body(self._post), id="delete-preview-body")
            yield Static("The app cannot restore a deleted post.", id="delete-warning")
            yield Static("", id="delete-status")
            with Horizontal(id="delete-actions"):
                yield Button("Cancel", id="delete-cancel-button")
                yield Button("Delete permanently", id="delete-confirm-button", variant="error")
                yield Button("Close", id="delete-close-button")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#delete-close-button", Button).display = False
        self.query_one("#delete-cancel-button", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "delete-confirm-button":
            self._confirm()
        elif event.button.id in {"delete-cancel-button", "delete-close-button"}:
            self._close()

    def action_cancel(self) -> None:
        if not self._submitting:
            self._close()

    def _confirm(self) -> None:
        if self._submitting:
            return
        self._submitting = True
        self.run_worker(
            self._delete(),
            exclusive=True,
            group="delete-post",
        )

    async def _delete(self) -> None:
        self._set_controls_disabled(True)
        self.query_one("#delete-status", Static).update(
            "Sending one delete request. Do not retry while pending."
        )
        try:
            receipt = await self._service.delete_post(self._post.post_id)
        except AmbiguousWriteOutcomeError as exc:
            self._finish(
                DeleteOutcome.UNKNOWN,
                f"{describe_error(exc)} Do not retry until you refresh My Threads.",
            )
        except ThreadsApiError as exc:
            self._submitting = False
            self._set_controls_disabled(False)
            self.query_one("#delete-status", Static).update(describe_error(exc))
        except Exception as exc:  # pragma: no cover - defensive write boundary
            self.log.error("Unexpected delete error: %s", type(exc).__name__)
            self._finish(
                DeleteOutcome.UNKNOWN,
                "The delete result could not be confirmed. Refresh My Threads before retrying.",
            )
        else:
            self._finish(
                DeleteOutcome.DELETED,
                f"Deleted successfully. Threads confirmed deleted ID: {receipt.deleted_id}.",
            )

    def _set_controls_disabled(self, disabled: bool) -> None:
        self.query_one("#delete-cancel-button", Button).disabled = disabled
        self.query_one("#delete-confirm-button", Button).disabled = disabled

    def _finish(self, outcome: DeleteOutcome, status: str) -> None:
        self._outcome = outcome
        self._submitting = False
        self._set_controls_disabled(True)
        self.query_one("#delete-cancel-button", Button).display = False
        self.query_one("#delete-confirm-button", Button).display = False
        self.query_one("#delete-close-button", Button).display = True
        self.query_one("#delete-status", Static).update(status)

    def _close(self) -> None:
        self.dismiss(self._outcome)
