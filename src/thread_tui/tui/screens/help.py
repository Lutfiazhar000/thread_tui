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
                    "  m             Compose an image, video, or carousel post\n"
                    "  s             Search public Threads posts\n"
                    "  u             Look up a public profile by exact username\n"
                    "  i             Show account insights\n"
                    "  a             Reply to your own top-level post\n"
                    "  d             Delete a post from your own timeline\n"
                    "  Shift+R       Repost by numeric media ID after preview\n"
                    "  Shift+M       View pending replies on your own post\n"
                    "  m (reply list) Hide/unhide the selected top-level reply\n"
                    "  i (post view) Show post insights\n"
                    "  p             Open your profile\n"
                    "  h             Return to My Threads\n"
                    "  ?             Open this help\n"
                    "  q             Quit from the main view\n"
                    "\n"
                    "Limitations\n"
                    "  Media must be hosted at public HTTPS URLs; local file upload\n"
                    "  is not supported. Search/discovery/insights/moderation need\n"
                    "  their respective Meta permissions and app access."
                )
            yield Button("Close", id="close-help", variant="primary")

    def action_close(self) -> None:
        self.dismiss()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close-help":
            self.dismiss()
