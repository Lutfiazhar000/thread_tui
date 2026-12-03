from __future__ import annotations

from asyncio import Event
from collections.abc import Callable
from enum import StrEnum

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Static, TextArea

from thread_tui.api.errors import (
    AmbiguousWriteOutcomeError,
    MediaPublishCancelled,
    ThreadsApiError,
    ValidationError,
)
from thread_tui.api.models import MediaAsset, MediaKind
from thread_tui.api.validation import validate_media_assets
from thread_tui.services.timeline import ThreadsService
from thread_tui.tui.formatting import describe_error


class MediaComposerOutcome(StrEnum):
    CANCELLED = "cancelled"
    POST_PUBLISHED = "post_published"
    UNKNOWN = "unknown"


class MediaComposerScreen(ModalScreen[MediaComposerOutcome]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    CSS = """
    #media-composer-dialog {
        width: 84;
        max-width: 95%;
        height: auto;
        max-height: 95%;
        padding: 1 2;
        border: round $primary;
        background: $surface;
    }

    #media-composer-title {
        text-style: bold;
        margin-bottom: 1;
    }

    #media-caption,
    #media-urls {
        height: 7;
        border: round $secondary;
        margin-bottom: 1;
    }

    #media-preview {
        height: auto;
        max-height: 12;
        padding: 1;
        border: round $secondary;
    }

    #media-composer-status {
        height: auto;
        margin-top: 1;
        color: $text-muted;
    }

    #media-composer-actions {
        height: auto;
        margin-top: 1;
    }

    #media-composer-actions Button {
        margin-right: 1;
    }
    """

    def __init__(self, service: ThreadsService) -> None:
        super().__init__()
        self._service = service
        self._assets: tuple[MediaAsset, ...] = ()
        self._caption = ""
        self._cancel_event: Event | None = None
        self._submitting = False
        self._outcome = MediaComposerOutcome.CANCELLED

    def compose(self) -> ComposeResult:
        with Vertical(id="media-composer-dialog"):
            yield Static("New media post", id="media-composer-title")
            yield Static(
                "Enter one item per line as IMAGE <public HTTPS URL> or VIDEO <public HTTPS URL>. "
                "Use 2–20 lines for a carousel; local files cannot be uploaded by this API.",
                id="media-instructions",
            )
            yield TextArea(
                id="media-caption",
                placeholder="Optional caption (maximum 500 UTF-8 bytes)…",
                soft_wrap=True,
                tab_behavior="focus",
            )
            yield TextArea(
                id="media-urls",
                placeholder="IMAGE https://media.example/image.jpg\n"
                "VIDEO https://media.example/video.mp4",
                soft_wrap=True,
                tab_behavior="focus",
            )
            yield Static("", id="media-preview")
            yield Static(
                "Nothing is sent until you review and confirm.", id="media-composer-status"
            )
            with Horizontal(id="media-composer-actions"):
                yield Button("Preview", id="media-preview-button", variant="primary")
                yield Button("Edit", id="media-edit-button")
                yield Button("Publish", id="media-publish-button", variant="success")
                yield Button("Cancel processing", id="media-stop-button", variant="warning")
                yield Button("Cancel", id="media-cancel-button")
                yield Button("Close", id="media-close-button")
        yield Footer()

    def on_mount(self) -> None:
        for button_id in (
            "#media-edit-button",
            "#media-publish-button",
            "#media-stop-button",
            "#media-close-button",
        ):
            self.query_one(button_id, Button).display = False
        self.query_one("#media-preview", Static).display = False
        self.query_one("#media-caption", TextArea).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id == "media-preview-button":
            self._show_preview()
        elif button_id == "media-edit-button":
            self._edit_draft()
        elif button_id == "media-publish-button":
            self._submit()
        elif button_id == "media-stop-button":
            self._cancel_processing()
        elif button_id in {"media-cancel-button", "media-close-button"}:
            self._close()

    def action_cancel(self) -> None:
        if self._submitting:
            self._cancel_processing()
        else:
            self._close()

    def _parse_assets(self) -> tuple[MediaAsset, ...]:
        assets: list[MediaAsset] = []
        raw_items = self.query_one("#media-urls", TextArea).text
        for line in raw_items.splitlines():
            item = line.strip()
            if not item:
                continue
            media_type, separator, url = item.partition(" ")
            media_type = media_type.upper()
            if not separator:
                raise ValidationError("Each media line must start with IMAGE or VIDEO.")
            if media_type == "IMAGE":
                selected_type: MediaKind = "IMAGE"
            elif media_type == "VIDEO":
                selected_type = "VIDEO"
            else:
                raise ValidationError("Each media line must start with IMAGE or VIDEO.")
            assets.append(MediaAsset(media_type=selected_type, url=url.strip()))
        caption = self.query_one("#media-caption", TextArea).text
        return validate_media_assets(caption, assets)

    def _show_preview(self) -> None:
        try:
            self._assets = self._parse_assets()
        except ValidationError as exc:
            self.query_one("#media-composer-status", Static).update(str(exc))
            return
        self._caption = self.query_one("#media-caption", TextArea).text
        preview = Text(self._caption if self._caption.strip() else "(no caption)")
        for asset in self._assets:
            preview.append(f"\n{asset.media_type}: {asset.url}")
        for widget_id in ("#media-caption", "#media-urls"):
            self.query_one(widget_id, TextArea).display = False
        self.query_one("#media-preview", Static).update(preview)
        self.query_one("#media-preview", Static).display = True
        self.query_one("#media-preview-button", Button).display = False
        self.query_one("#media-edit-button", Button).display = True
        self.query_one("#media-publish-button", Button).display = True
        self.query_one("#media-composer-status", Static).update(
            "Review the caption and media URLs. Publishing requires one more confirmation."
        )

    def _edit_draft(self) -> None:
        for widget_id in ("#media-caption", "#media-urls"):
            self.query_one(widget_id, TextArea).display = True
        self.query_one("#media-preview", Static).display = False
        self.query_one("#media-preview-button", Button).display = True
        self.query_one("#media-publish-button", Button).display = False
        self.query_one("#media-edit-button", Button).display = False
        self.query_one("#media-caption", TextArea).focus()

    def _submit(self) -> None:
        if self._submitting:
            return
        self._cancel_event = Event()
        self._submitting = True
        self._set_controls_disabled(True)
        self.query_one("#media-stop-button", Button).display = True
        self.query_one("#media-composer-status", Static).update(
            "Creating media containers. Meta recommends checking processing once per minute "
            "for no more than five minutes."
        )
        self.run_worker(self._publish(), exclusive=True, group="media-publish")

    async def _publish(self) -> None:
        cancel_event = self._cancel_event
        if cancel_event is None:
            return
        try:
            receipt = await self._service.publish_media_post(
                self._caption,
                self._assets,
                cancel_event=cancel_event,
            )
        except MediaPublishCancelled as exc:
            self._finish(MediaComposerOutcome.CANCELLED, str(exc))
        except AmbiguousWriteOutcomeError as exc:
            self._finish(MediaComposerOutcome.UNKNOWN, describe_error(exc))
        except ThreadsApiError as exc:
            self._submitting = False
            self._set_controls_disabled(False)
            self.query_one("#media-stop-button", Button).display = False
            self.query_one("#media-composer-status", Static).update(describe_error(exc))
        except Exception as exc:  # pragma: no cover - defensive write boundary
            self.log.error("Unexpected media publishing error: %s", type(exc).__name__)
            self._finish(
                MediaComposerOutcome.UNKNOWN,
                "The media publishing result could not be confirmed. Check Threads before "
                "retrying.",
            )
        else:
            self._finish(
                MediaComposerOutcome.POST_PUBLISHED,
                f"Media post published successfully. Threads media ID: {receipt.media_id}",
            )

    def _cancel_processing(self) -> None:
        if self._cancel_event is None or self._cancel_event.is_set():
            return
        self._cancel_event.set()
        self.query_one("#media-stop-button", Button).disabled = True
        self.query_one("#media-composer-status", Static).update(
            "Stopping before the final publish request. If publishing has already started, "
            "the API result will determine the outcome."
        )

    def _finish(self, outcome: MediaComposerOutcome, status: str) -> None:
        self._outcome = outcome
        self._submitting = False
        self._set_controls_disabled(True)
        for button_id in (
            "#media-preview-button",
            "#media-edit-button",
            "#media-publish-button",
            "#media-cancel-button",
            "#media-stop-button",
        ):
            self.query_one(button_id, Button).display = False
        self.query_one("#media-close-button", Button).display = True
        self.query_one("#media-composer-status", Static).update(status)

    def _set_controls_disabled(self, disabled: bool) -> None:
        for button_id in (
            "#media-preview-button",
            "#media-edit-button",
            "#media-publish-button",
            "#media-cancel-button",
        ):
            self.query_one(button_id, Button).disabled = disabled
        self.query_one("#media-caption", TextArea).disabled = disabled
        self.query_one("#media-urls", TextArea).disabled = disabled

    def _close(self) -> None:
        if not self._submitting:
            self.dismiss(self._outcome)


MediaComposerResultCallback = Callable[[MediaComposerOutcome], None]
