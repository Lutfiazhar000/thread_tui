from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Static, TextArea

from thread_tui.api.errors import AmbiguousWriteOutcomeError, ThreadsApiError, ValidationError
from thread_tui.api.validation import (
    MAX_TEXT_POST_UTF8_BYTES,
    text_post_size,
    validate_text_post,
)
from thread_tui.services.timeline import ThreadsService
from thread_tui.tui.formatting import describe_error


class ComposerOutcome(StrEnum):
    CANCELLED = "cancelled"
    POST_PUBLISHED = "post_published"
    REPLY_PUBLISHED = "reply_published"
    UNKNOWN = "unknown"


class ComposerScreen(ModalScreen[ComposerOutcome]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    CSS = """
    #composer-dialog {
        width: 76;
        max-width: 95%;
        height: auto;
        max-height: 90%;
        padding: 1 2;
        border: round $primary;
        background: $surface;
    }

    #composer-title {
        text-style: bold;
        margin-bottom: 1;
    }

    #composer-text {
        height: 10;
        border: round $secondary;
    }

    #composer-preview {
        height: auto;
        max-height: 10;
        padding: 1;
        border: round $secondary;
    }

    #composer-count,
    #composer-status {
        height: auto;
        margin-top: 1;
        color: $text-muted;
    }

    #composer-actions {
        height: auto;
        margin-top: 1;
    }

    #composer-actions Button {
        margin-right: 1;
    }
    """

    def __init__(
        self,
        service: ThreadsService,
        *,
        reply_to_id: str | None = None,
    ) -> None:
        super().__init__()
        self._service = service
        self._reply_to_id = reply_to_id
        self._draft = ""
        self._submitting = False
        self._outcome = ComposerOutcome.CANCELLED

    def compose(self) -> ComposeResult:
        title = "Reply preview" if self._reply_to_id else "New Threads post"
        with Vertical(id="composer-dialog"):
            yield Static(title, id="composer-title")
            yield TextArea(
                id="composer-text",
                placeholder="Write up to 500 UTF-8 bytes…",
                soft_wrap=True,
                tab_behavior="focus",
            )
            yield Static("", id="composer-count")
            yield Static("", id="composer-preview")
            yield Static("Nothing is sent until you review and confirm.", id="composer-status")
            with Horizontal(id="composer-actions"):
                yield Button("Preview", id="composer-preview-button", variant="primary")
                yield Button("Edit", id="composer-edit-button")
                yield Button(
                    "Reply" if self._reply_to_id else "Publish",
                    id="composer-publish-button",
                    variant="success",
                )
                yield Button("Cancel", id="composer-cancel-button")
                yield Button("Close", id="composer-close-button")
        yield Footer()

    def on_mount(self) -> None:
        for button_id in (
            "#composer-edit-button",
            "#composer-publish-button",
            "#composer-close-button",
        ):
            self.query_one(button_id, Button).display = False
        self.query_one("#composer-preview", Static).display = False
        self.query_one("#composer-text", TextArea).focus()
        self._update_validation()

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        if event.text_area.id == "composer-text":
            self._update_validation()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id == "composer-preview-button":
            self._show_preview()
        elif button_id == "composer-edit-button":
            self._edit_draft()
        elif button_id == "composer-publish-button":
            self._submit()
        elif button_id in {"composer-cancel-button", "composer-close-button"}:
            self._close()

    def action_cancel(self) -> None:
        if not self._submitting:
            self._close()

    def _update_validation(self) -> None:
        draft = self.query_one("#composer-text", TextArea).text
        preview_button = self.query_one("#composer-preview-button", Button)
        count = self.query_one("#composer-count", Static)
        status = self.query_one("#composer-status", Static)
        try:
            size = text_post_size(draft)
        except ValidationError:
            size = None
        try:
            validate_text_post(draft)
        except ValidationError as exc:
            measured_size = str(size) if size is not None else "?"
            count.update(f"{measured_size}/{MAX_TEXT_POST_UTF8_BYTES} UTF-8 bytes")
            status.update(str(exc))
            preview_button.disabled = True
        else:
            count.update(f"{size}/{MAX_TEXT_POST_UTF8_BYTES} UTF-8 bytes")
            status.update("Nothing is sent until you review and confirm.")
            preview_button.disabled = False

    def _show_preview(self) -> None:
        self._draft = self.query_one("#composer-text", TextArea).text
        try:
            validate_text_post(self._draft)
        except ValidationError as exc:
            self.query_one("#composer-status", Static).update(str(exc))
            return

        self.query_one("#composer-text", TextArea).display = False
        self.query_one("#composer-count", Static).display = False
        self.query_one("#composer-preview", Static).update(Text(self._draft))
        self.query_one("#composer-preview", Static).display = True
        self.query_one("#composer-preview-button", Button).display = False
        self.query_one("#composer-edit-button", Button).display = True
        self.query_one("#composer-publish-button", Button).display = True
        self.query_one("#composer-status", Static).update(
            "Review the exact text. Publishing requires one more confirmation."
        )

    def _edit_draft(self) -> None:
        self.query_one("#composer-text", TextArea).display = True
        self.query_one("#composer-count", Static).display = True
        self.query_one("#composer-preview", Static).display = False
        self.query_one("#composer-preview-button", Button).display = True
        self.query_one("#composer-publish-button", Button).display = False
        self.query_one("#composer-edit-button", Button).display = False
        self._update_validation()
        self.query_one("#composer-text", TextArea).focus()

    def _submit(self) -> None:
        if self._submitting:
            return
        self._submitting = True
        self.run_worker(self._publish(), exclusive=True, group="publish")

    async def _publish(self) -> None:
        self._submitting = True
        self._set_controls_disabled(True)
        self.query_one("#composer-status", Static).update(
            "Sending to Threads. This may take about 30 seconds; do not retry while pending."
        )
        try:
            if self._reply_to_id is None:
                receipt = await self._service.publish_text_post(self._draft)
            else:
                receipt = await self._service.create_reply(self._draft, self._reply_to_id)
        except AmbiguousWriteOutcomeError as exc:
            self._finish(
                ComposerOutcome.UNKNOWN,
                f"{describe_error(exc)} Do not retry until you check Threads.",
            )
        except ThreadsApiError as exc:
            self._submitting = False
            self._set_controls_disabled(False)
            self.query_one("#composer-status", Static).update(describe_error(exc))
        except Exception as exc:  # pragma: no cover - defensive write boundary
            self.log.error("Unexpected publishing error: %s", type(exc).__name__)
            self._finish(
                ComposerOutcome.UNKNOWN,
                "The publishing result could not be confirmed. Check Threads before retrying.",
            )
        else:
            action = "Reply published" if self._reply_to_id else "Post published"
            outcome = (
                ComposerOutcome.REPLY_PUBLISHED
                if self._reply_to_id
                else ComposerOutcome.POST_PUBLISHED
            )
            self._finish(
                outcome,
                f"{action} successfully. Threads media ID: {receipt.media_id}",
            )

    def _finish(self, outcome: ComposerOutcome, status: str) -> None:
        self._outcome = outcome
        self._submitting = False
        self._set_controls_disabled(True)
        for button_id in (
            "#composer-preview-button",
            "#composer-edit-button",
            "#composer-publish-button",
            "#composer-cancel-button",
        ):
            self.query_one(button_id, Button).display = False
        self.query_one("#composer-close-button", Button).display = True
        self.query_one("#composer-status", Static).update(status)

    def _set_controls_disabled(self, disabled: bool) -> None:
        for button_id in (
            "#composer-preview-button",
            "#composer-edit-button",
            "#composer-publish-button",
            "#composer-cancel-button",
        ):
            self.query_one(button_id, Button).disabled = disabled
        self.query_one("#composer-text", TextArea).disabled = disabled

    def _close(self) -> None:
        self.dismiss(self._outcome)


ComposerResultCallback = Callable[[ComposerOutcome], None]
