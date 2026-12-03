from __future__ import annotations

from collections.abc import Callable

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Input, ListView, Static

from thread_tui.api.errors import ThreadsApiError
from thread_tui.api.models import Page, ThreadsPost
from thread_tui.services.timeline import ReadResult, ThreadsService
from thread_tui.tui.formatting import (
    describe_error,
    format_public_profile_body,
    source_label,
)
from thread_tui.tui.widgets import PostListItem, PostListView

PostOpener = Callable[[ThreadsPost], None]


class PublicProfileScreen(Screen[None]):
    BINDINGS = [
        Binding("escape", "app.go_back", "Back"),
        Binding("r", "lookup", "Lookup"),
        Binding("n", "load_more", "More", show=False),
        Binding("?", "app.show_help", "Help"),
    ]

    CSS = """
    #discovery-view {
        height: 1fr;
        padding: 1 2;
    }

    #discovery-form {
        height: auto;
        margin-bottom: 1;
    }

    #discovery-form Input,
    #discovery-form Button {
        margin-right: 1;
    }

    #discovery-note,
    #discovery-status {
        height: auto;
        margin-bottom: 1;
        color: $text-muted;
    }

    #public-profile {
        height: auto;
        max-height: 10;
        border: round $secondary;
        padding: 1;
        margin-bottom: 1;
    }

    #profile-posts {
        height: 1fr;
        border: round $primary;
        padding: 0 1;
    }
    """

    def __init__(self, service: ThreadsService, open_post: PostOpener) -> None:
        super().__init__()
        self._service = service
        self._open_post = open_post
        self._username: str | None = None
        self._next_cursor: str | None = None
        self._post_ids: set[str] = set()
        self._loading = False

    def compose(self) -> ComposeResult:
        with Vertical(id="discovery-view"):
            yield Static("Discover a public profile", classes="section-heading")
            with Horizontal(id="discovery-form"):
                yield Input(placeholder="Exact Threads username", id="profile-username")
                yield Button("Look up", id="profile-lookup", variant="primary")
            yield Static(
                "Exact username only. Public profiles need at least 100 followers; standard "
                "access is limited to selected Meta profiles.",
                id="discovery-note",
            )
            yield Static("", id="discovery-status")
            yield Static("", id="public-profile")
            yield PostListView(id="profile-posts")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#profile-username", Input).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "profile-lookup":
            self.action_lookup()

    def action_lookup(self) -> None:
        if self._loading:
            return
        self._username = self.query_one("#profile-username", Input).value.strip()
        self.run_worker(
            self._fetch_profile(),
            exclusive=True,
            group="public-profile",
        )

    def action_load_more(self) -> None:
        if self._username is None or self._loading or self._next_cursor is None:
            return
        self.run_worker(self._fetch_posts(reset=False), exclusive=True, group="profile-posts")

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "profile-posts" or not isinstance(event.item, PostListItem):
            return
        self._open_post(event.item.post)

    async def _fetch_profile(self) -> None:
        username = self._username
        if username is None:
            return
        self._loading = True
        self._next_cursor = None
        self._post_ids.clear()
        self.query_one("#discovery-status", Static).update("Looking up profile…")
        profile_view = self.query_one("#public-profile", Static)
        profile_view.update("")
        profile_view.display = False
        post_list = self.query_one("#profile-posts", PostListView)
        await post_list.clear()
        try:
            result = await self._service.lookup_public_profile(username, refresh=True)
        except ThreadsApiError as exc:
            self.query_one("#discovery-status", Static).update(describe_error(exc))
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.log.error("Unexpected public profile lookup error: %s", type(exc).__name__)
            self.query_one("#discovery-status", Static).update(describe_error(exc))
        else:
            profile_view.update(format_public_profile_body(result.value))
            profile_view.display = True
            await self._fetch_posts(reset=True)
        finally:
            self._loading = False

    async def _fetch_posts(self, *, reset: bool) -> None:
        username = self._username
        if username is None:
            return
        self._loading = True
        post_list = self.query_one("#profile-posts", PostListView)
        status = self.query_one("#discovery-status", Static)
        status.update("Loading public posts…" if reset else "Loading more public posts…")
        if reset:
            await post_list.clear()
            self._post_ids.clear()
            self._next_cursor = None
        try:
            result = await self._service.get_public_profile_posts(
                username,
                cursor=None if reset else self._next_cursor,
                refresh=reset,
            )
        except ThreadsApiError as exc:
            status.update(describe_error(exc))
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.log.error("Unexpected public posts error: %s", type(exc).__name__)
            status.update(describe_error(exc))
        else:
            await self._append_posts(result, post_list)
        finally:
            self._loading = False

    async def _append_posts(
        self,
        result: ReadResult[Page[ThreadsPost]],
        post_list: PostListView,
    ) -> None:
        new_posts = [post for post in result.value.items if post.post_id not in self._post_ids]
        self._post_ids.update(post.post_id for post in new_posts)
        if new_posts:
            await post_list.extend(PostListItem(post) for post in new_posts)
            if post_list.index is None:
                post_list.index = 0
        self._next_cursor = result.value.next_cursor
        if not new_posts and not self._post_ids:
            message = "No public posts were returned."
        else:
            total = len(self._post_ids)
            noun = "post" if total == 1 else "posts"
            more = " • n for more" if self._next_cursor else ""
            message = f"{total} public {noun} • {source_label(result)}{more}"
        self.query_one("#discovery-status", Static).update(message)
