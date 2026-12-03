from dataclasses import dataclass
from datetime import datetime
from typing import Generic, TypeVar

ItemT = TypeVar("ItemT")


@dataclass(frozen=True, slots=True)
class ThreadsProfile:
    user_id: str
    username: str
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


@dataclass(frozen=True, slots=True)
class Page(Generic[ItemT]):
    items: tuple[ItemT, ...]
    next_cursor: str | None = None
