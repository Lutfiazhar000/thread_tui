from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header, Label, ListItem, ListView, Static

from thread_tui.api.errors import ThreadsApiError
from thread_tui.api.models import ThreadsPost
from thread_tui.config.settings import Settings
from thread_tui.services.timeline import ThreadsService
from thread_tui.tui.formatting import describe_error, source_label
from thread_tui.tui.screens.composer import ComposerOutcome, ComposerScreen
from thread_tui.tui.screens.discovery import PublicProfileScreen
from thread_tui.tui.screens.help import HelpScreen
from thread_tui.tui.screens.insights import InsightsScreen
from thread_tui.tui.screens.media_composer import (
    MediaComposerOutcome,
    MediaComposerScreen,
)
from thread_tui.tui.screens.post_detail import PostDetailScreen
from thread_tui.tui.screens.profile import ProfileScreen
from thread_tui.tui.screens.repost import RepostOutcome, RepostScreen
from thread_tui.tui.screens.search import SearchScreen
from thread_tui.tui.widgets import NavigationListView, PostListItem, PostListView


class ThreadTuiApp(App[None]):
    TITLE = "thread_tui"
    SUB_TITLE = "Threads terminal client"
    BINDINGS = [
        Binding("ctrl+c", "interrupt", "Quit", priority=True),
        Binding("?", "show_help", "Help"),
        Binding("q", "request_quit", "Quit"),
        Binding("escape", "go_back", "Back", show=False),
        Binding("p", "show_profile", "Profile"),
        Binding("h", "show_home", "Home"),
        Binding("r", "refresh_home", "Refresh"),
        Binding("n", "load_more", "More", show=False),
        Binding("c", "compose", "Compose"),
        Binding("m", "media_compose", "Media"),
        Binding("s", "search", "Search"),
        Binding("u", "discover", "Discover"),
        Binding("i", "insights", "Insights"),
        Binding("shift+r", "repost", "Repost"),
    ]

    CSS = """
    #main-layout {
        height: 1fr;
    }

    #navigation {
        width: 24;
        min-width: 12;
        max-width: 26;
        padding: 1;
        border-right: solid $primary;
    }

    #brand {
        text-style: bold;
        margin-bottom: 1;
    }

    #navigation-items {
        height: auto;
        max-height: 10;
        background: $surface;
    }

    #account-note {
        margin-top: 1;
        color: $text-muted;
    }

    #content {
        width: 1fr;
        padding: 1 2;
    }

    .section-heading {
        text-style: bold;
        margin-bottom: 1;
    }

    #status-line {
        color: $text-muted;
        margin-bottom: 1;
    }

    #posts-state {
        height: auto;
        margin-bottom: 1;
        color: $text-muted;
    }

    #post-list {
        height: 1fr;
        border: round $primary;
        padding: 0 1;
    }
    """

    def __init__(
        self,
        settings: Settings,
        service: ThreadsService | None = None,
        connection_note: str | None = None,
    ) -> None:
        super().__init__()
        self.settings = settings
        self.service = service
        self.connection_note = connection_note
        self._posts: list[ThreadsPost] = []
        self._post_ids: set[str] = set()
        self._next_cursor: str | None = None
        self._loading = False

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="main-layout"):
            with Vertical(id="navigation"):
                yield Static("thread_tui", id="brand")
                yield NavigationListView(
                    ListItem(Label("My Threads"), id="nav-home"),
                    ListItem(Label("Profile"), id="nav-profile"),
                    ListItem(Label("Search"), id="nav-search"),
                    ListItem(Label("Discover"), id="nav-discover"),
                    ListItem(Label("Insights"), id="nav-insights"),
                    id="navigation-items",
                )
                yield Static("", id="account-note")
            with Vertical(id="content"):
                yield Static("My Threads", id="view-title", classes="section-heading")
                yield Static("", id="status-line")
                yield Static("", id="posts-state")
                yield PostListView(id="post-list")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#navigation-items", NavigationListView).focus()
        if self.service is None:
            self.query_one("#account-note", Static).update("Not authenticated")
            self.query_one("#posts-state", Static).update(self._unauthenticated_message())
            self.query_one("#status-line", Static).update(
                "Unauthenticated: no network requests are made without an account."
            )
            self.query_one("#post-list", PostListView).display = False
            return

        self.query_one("#account-note", Static).update("Connected")
        self._load_posts(reset=True, refresh=False)

    def _unauthenticated_message(self) -> str:
        lines = ["Not authenticated.", "Run `thread-tui login`, then start the app again."]
        if self.connection_note:
            lines.append(self.connection_note)
        return "\n".join(lines)

    def _load_posts(self, *, reset: bool, refresh: bool) -> None:
        if self.service is None:
            return
        self.run_worker(
            self._fetch_posts(reset=reset, refresh=refresh),
            exclusive=True,
            group="posts",
        )

    async def _fetch_posts(self, *, reset: bool, refresh: bool) -> None:
        service = self.service
        if service is None:
            return
        self._loading = True
        status = self.query_one("#status-line", Static)
        state = self.query_one("#posts-state", Static)
        post_list = self.query_one("#post-list", PostListView)
        status.update("Loading posts…" if reset else "Loading more posts…")

        try:
            result = await service.get_posts(
                cursor=None if reset else self._next_cursor,
                refresh=refresh,
            )
        except ThreadsApiError as exc:
            self._show_posts_error(describe_error(exc), reset=reset)
            return
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.log.error("Unexpected posts error: %s", type(exc).__name__)
            self._show_posts_error(describe_error(exc), reset=reset)
            return
        finally:
            self._loading = False

        page = result.value
        if reset:
            await post_list.clear()
            self._posts = []
            self._post_ids.clear()
        new_posts = [post for post in page.items if post.post_id not in self._post_ids]
        self._post_ids.update(post.post_id for post in new_posts)
        self._posts.extend(new_posts)
        if new_posts:
            await post_list.extend(PostListItem(post) for post in new_posts)
            if post_list.index is None:
                post_list.index = 0
        self._next_cursor = page.next_cursor

        if not self._posts:
            post_list.display = False
            state.update("No posts returned by the API.")
            status.update(f"0 posts • {source_label(result)}")
        else:
            post_list.display = True
            state.update("")
            suffix = " • n for more" if self._next_cursor else ""
            noun = "post" if len(self._posts) == 1 else "posts"
            status.update(f"{len(self._posts)} {noun} • {source_label(result)}{suffix}")
            if reset:
                post_list.focus()

    def _show_posts_error(self, message: str, *, reset: bool) -> None:
        status = self.query_one("#status-line", Static)
        state = self.query_one("#posts-state", Static)
        post_list = self.query_one("#post-list", PostListView)
        if reset and not self._posts:
            post_list.display = False
            state.update(f"Could not load posts.\n{message}")
            status.update("Posts unavailable")
            return
        status.update(f"Could not refresh posts — {message}")

    def action_refresh_home(self) -> None:
        if self.service is None:
            self.query_one("#status-line", Static).update(
                "Not authenticated. Run `thread-tui login` first."
            )
            return
        self._load_posts(reset=True, refresh=True)

    def action_compose(self) -> None:
        if self.service is None:
            self.query_one("#status-line", Static).update(
                "Posting needs authentication. Run `thread-tui login` first."
            )
            return
        self.push_screen(
            ComposerScreen(self.service),
            callback=self._composer_closed,
        )

    def action_media_compose(self) -> None:
        if self.service is None:
            self.query_one("#status-line", Static).update(
                "Media publishing needs authentication. Run `thread-tui login` first."
            )
            return
        self.push_screen(
            MediaComposerScreen(self.service),
            callback=self._media_composer_closed,
        )

    def action_search(self) -> None:
        if self.service is None:
            self.query_one("#status-line", Static).update(
                "Search needs authentication. Run `thread-tui login` first."
            )
            return
        self.push_screen(SearchScreen(self.service, self._open_discovered_post))

    def action_discover(self) -> None:
        if self.service is None:
            self.query_one("#status-line", Static).update(
                "Profile discovery needs authentication. Run `thread-tui login` first."
            )
            return
        self.push_screen(PublicProfileScreen(self.service, self._open_discovered_post))

    def action_insights(self) -> None:
        if self.service is None:
            self.query_one("#status-line", Static).update(
                "Insights need authentication. Run `thread-tui login` first."
            )
            return
        self.push_screen(InsightsScreen(self.service))

    def _open_discovered_post(self, post: ThreadsPost) -> None:
        if self.service is not None:
            self.push_screen(PostDetailScreen(self.service, post))

    def _media_composer_closed(self, outcome: MediaComposerOutcome | None) -> None:
        if outcome is MediaComposerOutcome.POST_PUBLISHED:
            self._load_posts(reset=True, refresh=True)
        elif outcome is MediaComposerOutcome.UNKNOWN:
            self.query_one("#status-line", Static).update(
                "Media publish outcome unknown. Check Threads before retrying."
            )

    def open_reply_composer(self, reply_to_id: str) -> None:
        if self.service is None:
            self.query_one("#status-line", Static).update(
                "Replying needs authentication. Run `thread-tui login` first."
            )
            return
        self.push_screen(
            ComposerScreen(self.service, reply_to_id=reply_to_id),
            callback=self._composer_closed,
        )

    def action_repost(self) -> None:
        if self.service is None:
            self.query_one("#status-line", Static).update(
                "Reposting needs authentication. Run `thread-tui login` first."
            )
            return
        self.push_screen(
            RepostScreen(self.service),
            callback=self._repost_closed,
        )

    def _repost_closed(self, outcome: RepostOutcome | None) -> None:
        if outcome is RepostOutcome.REPOSTED:
            message = "Reposted successfully. This app cannot undo the repost."
        elif outcome is RepostOutcome.UNKNOWN:
            message = (
                "Repost outcome unknown. Check your Threads profile's Reposts tab before retrying."
            )
        else:
            return

        if isinstance(self.screen, PostDetailScreen):
            self.screen.query_one("#detail-status", Static).update(message)
        elif isinstance(self.screen, ProfileScreen):
            self.screen.query_one("#profile-status", Static).update(message)
        else:
            self.query_one("#status-line", Static).update(message)

    def _post_deleted(self) -> None:
        self.run_worker(
            self._return_home_after_delete(),
            exclusive=True,
            group="delete-post",
        )

    async def _return_home_after_delete(self) -> None:
        await self.action_show_home()
        self.action_refresh_home()

    def _composer_closed(self, outcome: ComposerOutcome | None) -> None:
        if outcome is None:
            return
        if outcome is ComposerOutcome.POST_PUBLISHED:
            self._load_posts(reset=True, refresh=True)
        elif outcome is ComposerOutcome.REPLY_PUBLISHED:
            if isinstance(self.screen, PostDetailScreen):
                self.screen.action_refresh()
            else:
                self._load_posts(reset=True, refresh=True)
        elif outcome is ComposerOutcome.UNKNOWN:
            message = "Publish outcome unknown. Press r to check Threads before retrying."
            if isinstance(self.screen, PostDetailScreen):
                self.screen.query_one("#replies-status", Static).update(message)
            else:
                self.query_one("#status-line", Static).update(message)

    def action_load_more(self) -> None:
        if self.service is None or self._loading:
            return
        if self._next_cursor is None:
            self.query_one("#status-line", Static).update("No more posts to load.")
            return
        self._load_posts(reset=False, refresh=False)

    def action_show_profile(self) -> None:
        if self.service is None:
            self.query_one("#status-line", Static).update(
                "Profile needs authentication. Run `thread-tui login` first."
            )
            return
        if isinstance(self.screen, ProfileScreen):
            return
        self.push_screen(ProfileScreen(self.service))

    async def action_show_home(self) -> None:
        while len(self.screen_stack) > 1:
            await self.pop_screen()
        if self.service is not None:
            self.query_one("#post-list", PostListView).focus()

    async def action_go_back(self) -> None:
        if len(self.screen_stack) > 1:
            await self.pop_screen()

    async def action_request_quit(self) -> None:
        if len(self.screen_stack) == 1:
            self.exit()

    def action_interrupt(self) -> None:
        self.exit()

    def action_show_help(self) -> None:
        self.push_screen(HelpScreen())

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id == "navigation-items":
            if event.item.id == "nav-profile":
                self.action_show_profile()
            elif event.item.id == "nav-home" and self.service is not None:
                self.query_one("#post-list", PostListView).focus()
            elif event.item.id == "nav-search":
                self.action_search()
            elif event.item.id == "nav-discover":
                self.action_discover()
            elif event.item.id == "nav-insights":
                self.action_insights()
            return
        if event.list_view.id == "post-list" and isinstance(event.item, PostListItem):
            if self.service is not None:
                self.push_screen(
                    PostDetailScreen(
                        self.service,
                        event.item.post,
                        on_reply=self.open_reply_composer,
                        can_reply=(
                            event.item.post.media_type is not None
                            and event.item.post.media_type != "REPOST_FACADE"
                        ),
                        on_deleted=self._post_deleted,
                        can_delete=(
                            event.item.post.media_type is not None
                            and event.item.post.media_type != "REPOST_FACADE"
                        ),
                        can_manage_replies=(
                            event.item.post.media_type is not None
                            and event.item.post.media_type != "REPOST_FACADE"
                        ),
                    )
                )

    async def on_unmount(self) -> None:
        if self.service is not None:
            try:
                await self.service.aclose()
            except Exception:  # pragma: no cover - shutdown should not fail
                pass
