from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from rich.text import Text

from thread_tui.api.errors import (
    AuthenticationError,
    CapabilityNotSupported,
    NetworkError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    ServerError,
    ThreadsApiError,
    ValidationError,
)
from thread_tui.api.models import (
    ThreadsInsight,
    ThreadsPost,
    ThreadsProfile,
    ThreadsPublicProfile,
)
from thread_tui.services.timeline import ReadResult

_MAX_DISPLAY_TEXT = 240
_UNSAFE_CHARACTERS = frozenset(
    "\x00\x01\x02\x03\x04\x05\x06\x07\x08\x0b\x0c\x0e\x0f"
    "\x10\x11\x12\x13\x14\x15\x16\x17\x18\x19\x1a\x1b\x1c\x1d\x1e\x1f\x7f"
    "\u0080\u0081\u0082\u0083\u0084\u0085\u0086\u0087\u0088\u0089\u008a\u008b"
    "\u008c\u008d\u008e\u008f\u0090\u0091\u0092\u0093\u0094\u0095\u0096\u0097"
    "\u0098\u0099\u009a\u009b\u009c\u009d\u009e\u009f"
    "\u200b\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2060\u2066\u2067\u2068\u2069\ufeff"
)


def sanitize_text(value: str) -> str:
    """Remove terminal control and bidirectional override characters from remote text."""
    return "".join(character for character in value if character not in _UNSAFE_CHARACTERS)


def text(value: str, *, style: str | None = None) -> Text:
    return Text(sanitize_text(value), style="" if style is None else style)


def shorten(value: str, limit: int = _MAX_DISPLAY_TEXT) -> str:
    cleaned = " ".join(sanitize_text(value).split())
    if len(cleaned) <= limit:
        return cleaned
    return f"{cleaned[: limit - 1]}…"


def format_timestamp(value: datetime | None) -> str:
    if value is None:
        return "time unavailable"
    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def format_username(post: ThreadsPost | ThreadsProfile) -> str:
    username = post.username
    if username is None:
        return "unknown author"
    return f"@{sanitize_text(username)}"


def format_post_summary(post: ThreadsPost) -> Text:
    summary = Text()
    summary.append(format_timestamp(post.timestamp), style="dim")
    summary.append("  ")
    summary.append(format_username(post), style="bold")
    if post.topic_tag:
        summary.append(f"  #{sanitize_text(post.topic_tag)}", style="cyan")
    if post.media_type and post.media_type != "TEXT_POST":
        summary.append(f"  [{sanitize_text(post.media_type)}]", style="yellow")
    summary.append("\n")
    if post.text:
        summary.append(shorten(post.text))
    else:
        summary.append("(no text)", style="dim italic")
    return summary


def format_reply_summary(reply: ThreadsPost) -> Text:
    summary = Text()
    summary.append(format_timestamp(reply.timestamp), style="dim")
    summary.append("  ")
    summary.append(format_username(reply), style="bold")
    if reply.media_type and reply.media_type != "TEXT_POST":
        summary.append(f"  [{sanitize_text(reply.media_type)}]", style="yellow")
    if reply.has_replies:
        summary.append("  more replies", style="cyan")
    summary.append("\n")
    summary.append(shorten(reply.text) if reply.text else "(no text)", style="dim italic")
    return summary


def format_post_body(post: ThreadsPost) -> Text:
    body = Text()
    body.append(format_username(post), style="bold")
    body.append(f"  {format_timestamp(post.timestamp)}\n", style="dim")
    if post.topic_tag:
        body.append(f"Topic: #{sanitize_text(post.topic_tag)}\n", style="cyan")
    if post.media_type:
        body.append(f"Media: {sanitize_text(post.media_type)}\n", style="dim")
    body.append(f"Post ID: {sanitize_text(post.post_id)}\n", style="dim")
    if post.permalink:
        body.append(f"Permalink: {sanitize_text(post.permalink)}\n", style="dim")
    if post.replied_to_id:
        body.append(f"Reply to: {sanitize_text(post.replied_to_id)}\n", style="dim")
    if post.is_verified is not None:
        body.append(f"Verified author: {'yes' if post.is_verified else 'no'}\n", style="dim")
    body.append("\n")
    body.append(sanitize_text(post.text) if post.text else "(no text)", style="")
    return body


def format_profile_body(profile: ThreadsProfile) -> Text:
    body = Text()
    body.append(format_username(profile), style="bold")
    if profile.name:
        body.append(f"  ({sanitize_text(profile.name)})", style="dim")
    body.append("\n")
    body.append(f"User ID: {sanitize_text(profile.user_id)}\n", style="dim")
    if profile.is_verified is not None:
        body.append(f"Verified: {'yes' if profile.is_verified else 'no'}\n", style="dim")
    if profile.profile_picture_url:
        body.append(
            f"Profile picture: {sanitize_text(profile.profile_picture_url)}\n",
            style="dim",
        )
    body.append("\n")
    body.append(
        sanitize_text(profile.biography) if profile.biography else "(no biography returned)",
        style="" if profile.biography else "dim italic",
    )
    return body


def format_public_profile_body(profile: ThreadsPublicProfile) -> Text:
    body = Text()
    body.append(f"@{sanitize_text(profile.username)}", style="bold")
    if profile.name:
        body.append(f"  ({sanitize_text(profile.name)})", style="dim")
    body.append("\n")
    if profile.is_verified is not None:
        body.append(f"Verified: {'yes' if profile.is_verified else 'no'}\n", style="dim")
    for label, value in (
        ("Followers", profile.follower_count),
        ("Likes in past 7 days", profile.likes_count),
        ("Replies in past 7 days", profile.replies_count),
        ("Quotes in past 7 days", profile.quotes_count),
        ("Reposts in past 7 days", profile.reposts_count),
        ("Views in past 7 days", profile.views_count),
    ):
        if value is not None:
            body.append(f"{label}: {value}\n", style="dim")
    body.append("\n")
    body.append(
        sanitize_text(profile.biography) if profile.biography else "(no biography returned)",
        style="" if profile.biography else "dim italic",
    )
    return body


def format_insights_body(insights: tuple[ThreadsInsight, ...]) -> Text:
    body = Text()
    rendered = 0
    for insight in insights:
        if not insight.values:
            continue
        label = sanitize_text(insight.name)
        if insight.period:
            label = f"{label} ({sanitize_text(insight.period)})"
        body.append(f"{label}: ", style="bold")
        rendered_values: list[str] = []
        for value in insight.values:
            rendered_value = str(value.value)
            if value.end_time is not None:
                rendered_value += f" through {format_timestamp(value.end_time)}"
            rendered_values.append(rendered_value)
        body.append(", ".join(rendered_values) + "\n")
        rendered += 1
    if not rendered:
        body.append("No insights were returned. Missing metrics are not shown as zero.")
    return body


def source_label(result: ReadResult[Any]) -> str:
    labels = {
        "live": "live",
        "cache": "cached",
        "stale": "stale cache",
    }
    label = labels[result.source]
    if result.warning:
        return f"{label} — {result.warning}"
    return label


def describe_error(error: Exception) -> str:
    if isinstance(error, AuthenticationError):
        return f"{error} Run `thread-tui login` to authorize again."
    if isinstance(error, RateLimitedError):
        if error.retry_at is not None:
            return f"{error} Try again after {format_timestamp(error.retry_at)}."
        return str(error)
    if isinstance(error, PermissionDeniedError):
        return str(error)
    if isinstance(error, NotFoundError):
        return str(error)
    if isinstance(error, NetworkError):
        return f"{error} Check your connection and press r to retry."
    if isinstance(error, ServerError):
        return f"{error} Try again later."
    if isinstance(error, (ValidationError, CapabilityNotSupported)):
        return str(error)
    if isinstance(error, ThreadsApiError):
        return str(error)
    return "An unexpected error occurred. Check the local log for details."


def describe_replies_error(error: Exception) -> str:
    if isinstance(error, PermissionDeniedError):
        return f"{error} Replies are unavailable until the account grants threads_read_replies."
    return describe_error(error)
