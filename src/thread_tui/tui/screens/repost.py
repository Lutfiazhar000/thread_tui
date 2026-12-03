from __future__ import annotations

from enum import StrEnum

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Input, Static

from thread_tui.api.errors import (
    AmbiguousWriteOutcomeError,
    ThreadsApiError,
    ValidationError,
)
from thread_tui.api.validation import validate_media_id
from thread_tui.services.timeline import ThreadsService
from thread_tui.tui.formatting import describe_error, format_post_body


class RepostOutcome(StrEnum):
    CANCELLED = "cancelled"
    REPOSTED = "reposted"
    UNKNOWN = "unknown"


class RepostScreen(ModalScreen[RepostOutcome]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    CSS = """
    #repost-dialog {
        width: 76;
        max-width: 95%;
        height: auto;
        max-height: 90%;
        padding: 1 2;
        border: round $primary;
        background: $surface;
    }

    #repost-title {
        text-style: bold;
        margin-bottom: 1;
    }

    #repost-preview {
        height: auto;
        max-height: 12;
        padding: 1;
        border: round $secondary;
    }

    #repost-status,
    #repost-warning {
        height: auto;
        margin-top: 1;
        color: $text-muted;
    }

    #repost-actions {
        height: auto;
        margin-top: 1;
    }

    #repost-actions Button {
        margin-right: 1;
    }
    """

    def __init__(self, service: ThreadsService) -> None:
        super().__init__()
        self._service = service
        self._target_id: str | None = None
        self._submitting = False
        self._outcome = RepostOutcome.CANCELLED

    def compose(self) -> ComposeResult:
        with Container(id="repost-dialog"):
            yield Static("Repost a Threads post", id="repost-title")
            yield Input(
                placeholder="Numeric Threads media ID",
                id="repost-id-input",
            )
            yield Static(
                "Enter a media ID that you can access through this app. "
                "The target is loaded for review before any repost request.",
                id="repost-instructions",
            )
            with VerticalScroll(id="repost-preview"):
                yield Static("", id="repost-preview-body")
            yield Static("This app cannot undo a repost.", id="repost-warning")
            yield Static("", id="repost-status")
            with Horizontal(id="repost-actions"):
                yield Button("Preview target", id="repost-preview-button", variant="primary")
                yield Button("Edit ID", id="repost-edit-button")
                yield Button("Confirm repost", id="repost-confirm-button", variant="warning")
                yield Button("Cancel", id="repost-cancel-button")
                yield Button("Close", id="repost-close-button")
        yield Footer()

    def on_mount(self) -> None:
        for button_id in (
            "#repost-edit-button",
            "#repost-confirm-button",
            "#repost-close-button",
        ):
            self.query_one(button_id, Button).display = False
        self.query_one("#repost-preview", VerticalScroll).display = False
        self.query_one("#repost-warning", Static).display = False
        self.query_one("#repost-id-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "repost-id-input":
            self._preview_target()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id == "repost-preview-button":
            self._preview_target()
        elif button_id == "repost-edit-button":
            self._edit_target()
        elif button_id == "repost-confirm-button":
            self._submit_repost()
        elif button_id in {"repost-cancel-button", "repost-close-button"}:
            self._close()

    def action_cancel(self) -> None:
        if not self._submitting:
            self._close()

    def _preview_target(self) -> None:
        if self._submitting:
            return
        try:
            post_id = validate_media_id(self.query_one("#repost-id-input", Input).value)
        except ValidationError as exc:
            self.query_one("#repost-status", Static).update(str(exc))
            return
        self._target_id = None
        self.run_worker(
            self._load_target(post_id),
            exclusive=True,
            group="repost-preview",
        )

    async def _load_target(self, post_id: str) -> None:
        self._set_controls_disabled(True)
        self.query_one("#repost-status", Static).update("Loading the target post…")
        try:
            result = await self._service.get_post(post_id, refresh=True)
            if result.value.post_id != post_id:
                raise ValidationError("Threads returned a different post than requested.")
        except ThreadsApiError as exc:
            self._set_controls_disabled(False)
            self.query_one("#repost-status", Static).update(describe_error(exc))
            return
        except Exception as exc:  # pragma: no cover - defensive read boundary
            self.log.error("Unexpected repost target lookup error: %s", type(exc).__name__)
            self._set_controls_disabled(False)
            self.query_one("#repost-status", Static).update(describe_error(exc))
            return

        self._target_id = result.value.post_id
        self.query_one("#repost-preview-body", Static).update(format_post_body(result.value))
        self.query_one("#repost-id-input", Input).display = False
        self.query_one("#repost-instructions", Static).display = False
        self.query_one("#repost-preview", VerticalScroll).display = True
        self.query_one("#repost-warning", Static).display = True
        self.query_one("#repost-preview-button", Button).display = False
        self.query_one("#repost-edit-button", Button).display = True
        self.query_one("#repost-confirm-button", Button).display = True
        self._set_controls_disabled(False)
        self.query_one("#repost-status", Static).update(
            "Review the exact target. Confirm to send one repost request."
        )

    def _edit_target(self) -> None:
        if self._submitting:
            return
        self._target_id = None
        self.query_one("#repost-id-input", Input).display = True
        self.query_one("#repost-instructions", Static).display = True
        self.query_one("#repost-preview", VerticalScroll).display = False
        self.query_one("#repost-warning", Static).display = False
        self.query_one("#repost-preview-button", Button).display = True
        self.query_one("#repost-edit-button", Button).display = False
        self.query_one("#repost-confirm-button", Button).display = False
        self.query_one("#repost-id-input", Input).focus()
        self.query_one("#repost-status", Static).update(
            "Edit the media ID before previewing again."
        )

    def _submit_repost(self) -> None:
        if self._submitting or self._target_id is None:
            return
        self._submitting = True
        self.run_worker(
            self._send_repost(self._target_id),
            exclusive=True,
            group="repost-submit",
        )

    async def _send_repost(self, post_id: str) -> None:
        self._set_controls_disabled(True)
        self.query_one("#repost-status", Static).update(
            "Sending one repost request. Do not retry while pending."
        )
        try:
            receipt = await self._service.repost_post(post_id)
        except AmbiguousWriteOutcomeError as exc:
            self._finish(
                RepostOutcome.UNKNOWN,
                f"{describe_error(exc)} Do not retry until you check Threads.",
            )
        except ThreadsApiError as exc:
            self._submitting = False
            self._set_controls_disabled(False)
            self.query_one("#repost-status", Static).update(describe_error(exc))
        except Exception as exc:  # pragma: no cover - defensive write boundary
            self.log.error("Unexpected repost error: %s", type(exc).__name__)
            self._finish(
                RepostOutcome.UNKNOWN,
                "The repost result could not be confirmed. Check Threads before retrying.",
            )
        else:
            self._finish(
                RepostOutcome.REPOSTED,
                f"Reposted successfully. Threads repost ID: {receipt.repost_id}. "
                "This app cannot undo the repost.",
            )

    def _set_controls_disabled(self, disabled: bool) -> None:
        for button_id in (
            "#repost-preview-button",
            "#repost-edit-button",
            "#repost-confirm-button",
            "#repost-cancel-button",
        ):
            self.query_one(button_id, Button).disabled = disabled
        self.query_one("#repost-id-input", Input).disabled = disabled

    def _finish(self, outcome: RepostOutcome, status: str) -> None:
        self._outcome = outcome
        self._submitting = False
        self._set_controls_disabled(True)
        for button_id in (
            "#repost-preview-button",
            "#repost-edit-button",
            "#repost-confirm-button",
            "#repost-cancel-button",
        ):
            self.query_one(button_id, Button).display = False
        self.query_one("#repost-close-button", Button).display = True
        self.query_one("#repost-status", Static).update(status)

    def _close(self) -> None:
        self.dismiss(self._outcome)
