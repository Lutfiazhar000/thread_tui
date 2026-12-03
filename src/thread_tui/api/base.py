from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from thread_tui.api.errors import CapabilityNotSupported
from thread_tui.api.models import Page, ThreadsPost, ThreadsProfile


class CapabilityStatus(StrEnum):
    VERIFIED_NOT_IMPLEMENTED = "verified_not_implemented"
    IMPLEMENTED = "implemented"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class CapabilitySpec:
    name: str
    endpoint: str
    http_method: str
    required_scopes: tuple[str, ...]
    documentation_url: str
    status: CapabilityStatus
    limitation: str


class ThreadsApiAdapter(Protocol):
    @property
    def capabilities(self) -> Mapping[str, CapabilitySpec]: ...

    async def get_current_profile(self) -> ThreadsProfile: ...

    async def get_own_posts(
        self,
        *,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]: ...

    async def get_post(self, post_id: str) -> ThreadsPost: ...

    async def get_post_replies(
        self,
        post_id: str,
        *,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]: ...

    async def aclose(self) -> None: ...


PROFILE_CAPABILITY = CapabilitySpec(
    name="current_profile",
    endpoint="GET /me",
    http_method="GET",
    required_scopes=("threads_basic",),
    documentation_url="https://developers.facebook.com/documentation/threads/threads-profiles",
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Only the authenticated app-scoped user's profile is available through this operation."
    ),
)
OWN_POSTS_CAPABILITY = CapabilitySpec(
    name="own_posts",
    endpoint="GET /me/threads",
    http_method="GET",
    required_scopes=("threads_basic",),
    documentation_url=(
        "https://developers.facebook.com/documentation/threads/"
        "retrieve-and-discover-posts/retrieve-posts"
    ),
    status=CapabilityStatus.IMPLEMENTED,
    limitation="Returns the authenticated app-scoped user's posts, with API-provided pagination.",
)
POST_DETAIL_CAPABILITY = CapabilitySpec(
    name="post_detail",
    endpoint="GET /{threads-media-id}",
    http_method="GET",
    required_scopes=("threads_basic",),
    documentation_url=(
        "https://developers.facebook.com/documentation/threads/"
        "retrieve-and-discover-posts/retrieve-posts"
    ),
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Visibility follows the app access level and the account that created the post. "
        "With standard access only app-scoped or tester-created posts can be retrieved."
    ),
)
REPLIES_CAPABILITY = CapabilitySpec(
    name="post_replies",
    endpoint="GET /{threads-media-id}/replies",
    http_method="GET",
    required_scopes=("threads_basic", "threads_read_replies"),
    documentation_url=(
        "https://developers.facebook.com/documentation/threads/"
        "retrieve-and-manage-replies/replies-and-conversations"
    ),
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Returns paginated top-level replies. The account must grant threads_read_replies, "
        "and reply visibility depends on the app access level."
    ),
)
VERIFIED_READ_CAPABILITIES: Mapping[str, CapabilitySpec] = {
    PROFILE_CAPABILITY.name: PROFILE_CAPABILITY,
    OWN_POSTS_CAPABILITY.name: OWN_POSTS_CAPABILITY,
    POST_DETAIL_CAPABILITY.name: POST_DETAIL_CAPABILITY,
    REPLIES_CAPABILITY.name: REPLIES_CAPABILITY,
}


def require_capability(
    capabilities: Mapping[str, CapabilitySpec],
    capability: str,
) -> CapabilitySpec:
    spec = capabilities.get(capability)
    if spec is None or spec.status is not CapabilityStatus.IMPLEMENTED:
        raise CapabilityNotSupported(capability)
    return spec
