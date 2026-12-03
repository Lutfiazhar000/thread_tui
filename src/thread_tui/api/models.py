from dataclasses import dataclass
from datetime import datetime
from typing import Generic, TypeVar

ItemT = TypeVar("ItemT")


@dataclass(frozen=True, slots=True)
class ThreadsProfile:
    user_id: str
    username: str | None = None
    name: str | None = None
    biography: str | None = None
    profile_picture_url: str | None = None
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
