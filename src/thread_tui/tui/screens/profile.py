from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Footer, Static

from thread_tui.api.errors import ThreadsApiError
from thread_tui.services.timeline import ReadService
from thread_tui.tui.formatting import describe_error, format_profile_body, source_label, text


class ProfileScreen(Screen[None]):
    BINDINGS = [
        Binding("escape", "app.go_back", "Back"),
        Binding("r", "refresh", "Refresh"),
        Binding("p", "app.show_profile", "Profile", show=False),
        Binding("h", "app.show_home", "Home"),
        Binding("?", "app.show_help", "Help"),
    ]

    CSS = """
    #profile-view {
        height: 1fr;
        padding: 1 2;
    }

    #profile-status {
        margin-bottom: 1;
        color: $text-muted;
    }

    #profile-body {
        height: auto;
    }

    #profile-scroll {
        height: 1fr;
        border: round $primary;
        padding: 1 2;
    }
    """

    def __init__(self, service: ReadService) -> None:
        super().__init__()
        self._service = service

    def compose(self) -> ComposeResult:
        with Vertical(id="profile-view"):
            yield Static("Profile", classes="section-heading")
            yield Static("Loading profile…", id="profile-status")
            with VerticalScroll(id="profile-scroll"):
                yield Static("", id="profile-body")
        yield Footer()

    def on_mount(self) -> None:
        self.run_worker(self._load(refresh=False), exclusive=True, group="profile")

    def action_refresh(self) -> None:
        self.run_worker(self._load(refresh=True), exclusive=True, group="profile")

    async def _load(self, *, refresh: bool) -> None:
        status = self.query_one("#profile-status", Static)
        body = self.query_one("#profile-body", Static)
        status.update("Loading profile…")
        try:
            result = await self._service.get_profile(refresh=refresh)
        except ThreadsApiError as exc:
            status.update("Profile unavailable")
            body.update(text(describe_error(exc)))
            return
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.log.error("Unexpected profile error: %s", type(exc).__name__)
            status.update("Profile unavailable")
            body.update(text(describe_error(exc)))
            return
        body.update(format_profile_body(result.value))
        status.update(f"Active account • {source_label(result)}")
