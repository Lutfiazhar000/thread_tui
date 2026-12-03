from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Static

from thread_tui.config.settings import Settings


class HelpScreen(ModalScreen[None]):
    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("q", "close", "Close"),
    ]

    CSS = """
    #help-dialog {
        width: 60;
        max-width: 90%;
        height: auto;
        max-height: 90%;
        padding: 1 2;
        border: round $primary;
        background: $surface;
    }

    #help-title {
        text-style: bold;
        margin-bottom: 1;
    }

    #close-help {
        margin-top: 1;
        width: 100%;
    }
    """

    def compose(self) -> ComposeResult:
        with Container(id="help-dialog"):
            yield Static("Keyboard help", id="help-title")
            yield Static("?: Open this help\nEscape: Close help\nq: Quit the application")
            yield Button("Close", id="close-help", variant="primary")

    def action_close(self) -> None:
        self.dismiss()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close-help":
            self.dismiss()


class ThreadTuiApp(App[None]):
    TITLE = "thread_tui"
    SUB_TITLE = "Threads terminal client"
    BINDINGS = [
        Binding("?", "show_help", "Help"),
        Binding("q", "quit", "Quit"),
    ]

    CSS = """
    #main-layout {
        height: 1fr;
    }

    #navigation {
        width: 24;
        min-width: 16;
        padding: 1;
        border-right: solid $primary;
    }

    #content {
        width: 1fr;
        padding: 1 2;
    }

    .section-heading {
        text-style: bold;
        margin-bottom: 1;
    }

    #connection-status {
        margin-top: 1;
        padding: 1;
        border: round $warning;
    }

    #phase-note {
        margin-top: 1;
    }

    @media (max-width: 60) {
        #navigation {
            width: 16;
            min-width: 12;
        }

        #content {
            padding: 1;
        }
    }
    """

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="main-layout"):
            with Vertical(id="navigation"):
                yield Static("Navigation", classes="section-heading")
                yield Static("Home\nProfile (planned)\nPosts (planned)", id="navigation-items")
            with Vertical(id="content"):
                yield Static("Welcome to thread_tui", classes="section-heading")
                yield Static(
                    "The terminal shell is ready. Authentication and Threads API features "
                    "are not part of this foundation phase.",
                    id="welcome-message",
                )
                yield Static(
                    f"Page size: {self.settings.page_size} | "
                    f"Cache TTL: {self.settings.cache_ttl_seconds}s",
                    id="settings-summary",
                )
                yield Static(
                    "Disconnected — no network requests are made.",
                    id="connection-status",
                )
                yield Static(
                    "Press ? for keyboard help. API capabilities will be added only after "
                    "verification against Meta's official documentation.",
                    id="phase-note",
                )
        yield Footer()

    def action_show_help(self) -> None:
        self.push_screen(HelpScreen())
