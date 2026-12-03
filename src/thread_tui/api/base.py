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


PROFILE_CAPABILITY = CapabilitySpec(
    name="current_profile",
    endpoint="GET /me",
    http_method="GET",
    required_scopes=("threads_basic",),
    documentation_url="https://developers.facebook.com/documentation/threads/threads-profiles",
    status=CapabilityStatus.VERIFIED_NOT_IMPLEMENTED,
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
    status=CapabilityStatus.VERIFIED_NOT_IMPLEMENTED,
    limitation="Returns the authenticated app-scoped user's posts, with API-provided pagination.",
)
VERIFIED_READ_CAPABILITIES: Mapping[str, CapabilitySpec] = {
    PROFILE_CAPABILITY.name: PROFILE_CAPABILITY,
    OWN_POSTS_CAPABILITY.name: OWN_POSTS_CAPABILITY,
}


def require_capability(
    capabilities: Mapping[str, CapabilitySpec],
    capability: str,
) -> CapabilitySpec:
    spec = capabilities.get(capability)
    if spec is None or spec.status is not CapabilityStatus.IMPLEMENTED:
        raise CapabilityNotSupported(capability)
    return spec
