from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Footer, Static

from thread_tui.api.errors import ThreadsApiError
from thread_tui.services.timeline import ThreadsService
from thread_tui.tui.formatting import describe_error, format_insights_body, source_label


class InsightsScreen(Screen[None]):
    BINDINGS = [
        Binding("escape", "app.go_back", "Back"),
        Binding("r", "refresh", "Refresh"),
        Binding("?", "app.show_help", "Help"),
    ]

    CSS = """
    #insights-view {
        height: 1fr;
        padding: 1 2;
    }

    #insights-status {
        height: auto;
        margin-bottom: 1;
        color: $text-muted;
    }

    #insights-body {
        height: 1fr;
        border: round $primary;
        padding: 1 2;
    }
    """

    def __init__(self, service: ThreadsService, post_id: str | None = None) -> None:
        super().__init__()
        self._service = service
        self._post_id = post_id

    def compose(self) -> ComposeResult:
        title = "Post insights" if self._post_id else "Account insights"
        with Vertical(id="insights-view"):
            yield Static(title, classes="section-heading")
            yield Static("Loading insights…", id="insights-status")
            yield Static("", id="insights-body")
        yield Footer()

    def on_mount(self) -> None:
        self.run_worker(self._load(refresh=False), exclusive=True, group="insights")

    def action_refresh(self) -> None:
        self.run_worker(self._load(refresh=True), exclusive=True, group="insights")

    async def _load(self, *, refresh: bool) -> None:
        status = self.query_one("#insights-status", Static)
        body = self.query_one("#insights-body", Static)
        status.update("Loading insights…")
        try:
            if self._post_id is None:
                result = await self._service.get_account_insights(refresh=refresh)
            else:
                result = await self._service.get_media_insights(
                    self._post_id,
                    refresh=refresh,
                )
        except ThreadsApiError as exc:
            status.update(describe_error(exc))
            body.update("")
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.log.error("Unexpected insights error: %s", type(exc).__name__)
            status.update(describe_error(exc))
            body.update("")
        else:
            body.update(format_insights_body(result.value))
            status.update(f"{source_label(result)} • values returned by Threads")
