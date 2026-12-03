from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Static


class HelpScreen(ModalScreen[None]):
    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("q", "close", "Close"),
    ]

    CSS = """
    #help-dialog {
        width: 72;
        max-width: 95%;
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

    #help-body {
        height: auto;
        max-height: 1fr;
    }

    #close-help {
        margin-top: 1;
        width: 100%;
    }
    """

    def compose(self) -> ComposeResult:
        with Container(id="help-dialog"):
            yield Static("Keyboard help", id="help-title")
            with VerticalScroll(id="help-body"):
                yield Static(
                    "Navigation\n"
                    "  j / Down      Move selection down\n"
                    "  k / Up        Move selection up\n"
                    "  Enter         Open selected post or reply\n"
                    "  Esc           Back / close this help\n"
                    "  Tab           Move focus between navigation and content\n"
                    "\n"
                    "Actions\n"
                    "  r             Refresh the current view\n"
                    "  n             Load the next page of posts or replies\n"
                    "  c             Compose a text post\n"
                    "  a             Reply to your own top-level post\n"
                    "  d             Delete a post from your own timeline\n"
                    "  Shift+R       Repost by numeric media ID after preview\n"
                    "  p             Open your profile\n"
                    "  h             Return to My Threads\n"
                    "  ?             Open this help\n"
                    "  q             Quit from the main view\n"
                    "\n"
                    "Not available\n"
                    "  Media posts, replies to arbitrary public posts, search,\n"
                    "  and other unsupported write actions are not implemented."
                )
            yield Button("Close", id="close-help", variant="primary")

    def action_close(self) -> None:
        self.dismiss()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close-help":
            self.dismiss()
