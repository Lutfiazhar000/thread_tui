from __future__ import annotations

from collections.abc import Callable

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Input, ListView, Select, Static

from thread_tui.api.errors import ThreadsApiError
from thread_tui.api.models import Page, ThreadsPost
from thread_tui.services.timeline import ReadResult, ThreadsService
from thread_tui.tui.formatting import describe_error, source_label
from thread_tui.tui.widgets import PostListItem, PostListView

PostOpener = Callable[[ThreadsPost], None]


class SearchScreen(Screen[None]):
    BINDINGS = [
        Binding("escape", "app.go_back", "Back"),
        Binding("r", "search", "Search"),
        Binding("n", "load_more", "More", show=False),
        Binding("?", "app.show_help", "Help"),
    ]

    CSS = """
    #search-view {
        height: 1fr;
        padding: 1 2;
    }

    #search-form {
        height: auto;
        margin-bottom: 1;
    }

    #search-form Input,
    #search-form Select,
    #search-form Button {
        margin-right: 1;
    }

    #search-status {
        height: auto;
        margin-bottom: 1;
        color: $text-muted;
    }

    #search-results {
        height: 1fr;
        border: round $primary;
        padding: 0 1;
    }
    """

    def __init__(self, service: ThreadsService, open_post: PostOpener) -> None:
        super().__init__()
        self._service = service
        self._open_post = open_post
        self._posts: list[ThreadsPost] = []
        self._post_ids: set[str] = set()
        self._next_cursor: str | None = None
        self._query: str | None = None
        self._search_type = "TOP"
        self._search_mode = "KEYWORD"
        self._media_type: str | None = None
        self._loading = False

    def compose(self) -> ComposeResult:
        with Vertical(id="search-view"):
            yield Static("Search public Threads posts", classes="section-heading")
            with Horizontal(id="search-form"):
                yield Input(placeholder="Keyword or topic tag", id="search-query")
                yield Select[str](
                    [("Top", "TOP"), ("Recent", "RECENT")],
                    value="TOP",
                    allow_blank=False,
                    id="search-type",
                )
                yield Select[str](
                    [("Keyword", "KEYWORD"), ("Topic tag", "TAG")],
                    value="KEYWORD",
                    allow_blank=False,
                    id="search-mode",
                )
                yield Select[str](
                    [
                        ("All media", "ALL"),
                        ("Text", "TEXT"),
                        ("Image", "IMAGE"),
                        ("Video", "VIDEO"),
                    ],
                    value="ALL",
                    allow_blank=False,
                    id="search-media-type",
                )
                yield Button("Search", id="search-submit", variant="primary")
            yield Static(
                "Public results require threads_keyword_search approval; standard access may "
                "only return your own posts.",
                id="search-status",
            )
            yield PostListView(id="search-results")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#search-query", Input).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "search-submit":
            self.action_search()

    def action_search(self) -> None:
        if self._loading:
            return
        query = self.query_one("#search-query", Input).value
        search_type = self._selected_value("#search-type")
        search_mode = self._selected_value("#search-mode")
        media_type = self._selected_value("#search-media-type")
        if search_type is None or search_mode is None or media_type is None:
            self.query_one("#search-status", Static).update("Select valid search options.")
            return
        self._query = query.strip()
        self._search_type = search_type
        self._search_mode = search_mode
        self._media_type = None if media_type == "ALL" else media_type
        self._load(reset=True)

    def action_load_more(self) -> None:
        if not self._loading and self._next_cursor is not None:
            self._load(reset=False)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "search-results" or not isinstance(event.item, PostListItem):
            return
        self._open_post(event.item.post)

    def _selected_value(self, selector_id: str) -> str | None:
        value = self.query_one(selector_id, Select).value
        return value if isinstance(value, str) else None

    def _load(self, *, reset: bool) -> None:
        self.run_worker(
            self._fetch(reset=reset),
            exclusive=True,
            group="search",
        )

    async def _fetch(self, *, reset: bool) -> None:
        query = self._query
        if query is None:
            return
        self._loading = True
        status = self.query_one("#search-status", Static)
        post_list = self.query_one("#search-results", PostListView)
        status.update("Searching Threads…" if reset else "Loading more results…")
        if reset:
            await post_list.clear()
            self._posts.clear()
            self._post_ids.clear()
            self._next_cursor = None
        try:
            result = await self._service.search_posts(
                query,
                search_type=self._search_type,
                search_mode=self._search_mode,
                media_type=self._media_type,
                cursor=None if reset else self._next_cursor,
                refresh=reset,
            )
        except ThreadsApiError as exc:
            status.update(describe_error(exc))
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.log.error("Unexpected search error: %s", type(exc).__name__)
            status.update(describe_error(exc))
        else:
            await self._append_results(result, post_list)
        finally:
            self._loading = False

    async def _append_results(
        self,
        result: ReadResult[Page[ThreadsPost]],
        post_list: PostListView,
    ) -> None:
        page = result.value
        new_posts = [post for post in page.items if post.post_id not in self._post_ids]
        self._post_ids.update(post.post_id for post in new_posts)
        self._posts.extend(new_posts)
        if new_posts:
            await post_list.extend(PostListItem(post) for post in new_posts)
            if post_list.index is None:
                post_list.index = 0
        self._next_cursor = page.next_cursor
        if not self._posts:
            status_text = "No matching posts were returned."
        else:
            noun = "result" if len(self._posts) == 1 else "results"
            more = " • n for more" if self._next_cursor else ""
            status_text = f"{len(self._posts)} {noun} • {source_label(result)}{more}"
        self.query_one("#search-status", Static).update(status_text)
