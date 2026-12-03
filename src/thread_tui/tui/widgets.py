from __future__ import annotations

from textual.binding import Binding
from textual.widgets import ListItem, ListView, Static

from thread_tui.api.models import ThreadsPost
from thread_tui.tui.formatting import format_post_summary, format_reply_summary


class NavigationListView(ListView):
    BINDINGS = [
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
    ]


class PostListView(ListView):
    """List view with vim-style movement that also works with arrow keys."""

    BINDINGS = [
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
    ]


class PostListItem(ListItem):
    def __init__(self, post: ThreadsPost) -> None:
        self.post = post
        super().__init__(Static(format_post_summary(post)))


class ReplyListItem(ListItem):
    def __init__(self, reply: ThreadsPost) -> None:
        self.reply = reply
        super().__init__(Static(format_reply_summary(reply)))
