from dataclasses import dataclass
from datetime import datetime
from typing import Generic, Literal, TypeVar

ItemT = TypeVar("ItemT")
MediaKind = Literal["IMAGE", "VIDEO"]


@dataclass(frozen=True, slots=True)
class ThreadsProfile:
    user_id: str
    username: str | None = None
    name: str | None = None
    biography: str | None = None
    profile_picture_url: str | None = None
    is_verified: bool | None = None


@dataclass(frozen=True, slots=True)
class ThreadsPublicProfile:
    username: str
    name: str | None = None
    biography: str | None = None
    profile_picture_url: str | None = None
    follower_count: int | None = None
    likes_count: int | None = None
    replies_count: int | None = None
    quotes_count: int | None = None
    reposts_count: int | None = None
    views_count: int | None = None
    is_verified: bool | None = None


@dataclass(frozen=True, slots=True)
class ThreadsPost:
    post_id: str
    text: str | None
    username: str | None
    timestamp: datetime | None
    permalink: str | None = None
    media_type: str | None = None
    topic_tag: str | None = None
    media_url: str | None = None
    thumbnail_url: str | None = None
    has_replies: bool | None = None
    is_reply: bool | None = None
    replied_to_id: str | None = None
    root_post_id: str | None = None
    is_verified: bool | None = None
    hide_status: str | None = None
    reply_approval_status: str | None = None


@dataclass(frozen=True, slots=True)
class MediaAsset:
    media_type: MediaKind
    url: str


@dataclass(frozen=True, slots=True)
class InsightValue:
    value: int | float | str | None
    end_time: datetime | None = None


@dataclass(frozen=True, slots=True)
class ThreadsInsight:
    name: str
    period: str | None
    values: tuple[InsightValue, ...]


@dataclass(frozen=True, slots=True)
class ModerationReceipt:
    success: bool


@dataclass(frozen=True, slots=True)
class Page(Generic[ItemT]):
    items: tuple[ItemT, ...]
    next_cursor: str | None = None


@dataclass(frozen=True, slots=True)
class PublishReceipt:
    media_id: str


@dataclass(frozen=True, slots=True)
class RepostReceipt:
    repost_id: str


@dataclass(frozen=True, slots=True)
class DeleteReceipt:
    deleted_id: str
