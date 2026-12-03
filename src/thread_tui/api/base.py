from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from thread_tui.api.errors import CapabilityNotSupported
from thread_tui.api.models import (
    DeleteReceipt,
    Page,
    PublishReceipt,
    RepostReceipt,
    ThreadsPost,
    ThreadsProfile,
)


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

    async def publish_text_post(self, text: str) -> PublishReceipt: ...

    async def create_reply(self, text: str, reply_to_id: str) -> PublishReceipt: ...

    async def repost_post(self, post_id: str) -> RepostReceipt: ...

    async def delete_post(self, post_id: str) -> DeleteReceipt: ...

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
TEXT_PUBLISH_CAPABILITY = CapabilitySpec(
    name="text_publish",
    endpoint="POST /{threads-user-id}/threads and POST /{threads-user-id}/threads_publish",
    http_method="POST",
    required_scopes=("threads_basic", "threads_content_publish"),
    documentation_url="https://developers.facebook.com/documentation/threads/posts",
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Text-only posts up to 500 UTF-8 bytes. Media, link attachments, polls, and other "
        "publishing options are not implemented."
    ),
)
CREATE_REPLY_CAPABILITY = CapabilitySpec(
    name="create_reply",
    endpoint="POST /{threads-user-id}/threads and POST /{threads-user-id}/threads_publish",
    http_method="POST",
    required_scopes=("threads_basic", "threads_content_publish", "threads_manage_replies"),
    documentation_url=(
        "https://developers.facebook.com/documentation/threads/"
        "retrieve-and-manage-replies/create-replies"
    ),
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Replies are offered only on the authenticated user's own top-level posts. "
        "Replying to arbitrary public posts is not enabled."
    ),
)
REPOST_CAPABILITY = CapabilitySpec(
    name="repost",
    endpoint="POST /{threads-media-id}/repost",
    http_method="POST",
    required_scopes=("threads_basic", "threads_content_publish"),
    documentation_url="https://developers.facebook.com/documentation/threads/posts/reposts",
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Only posts retrievable through the authenticated app's API access can be reposted. "
        "This client does not provide an undo action."
    ),
)
DELETE_POST_CAPABILITY = CapabilitySpec(
    name="delete_post",
    endpoint="DELETE /{threads-media-id}",
    http_method="DELETE",
    required_scopes=("threads_basic", "threads_delete"),
    documentation_url="https://developers.facebook.com/documentation/threads/posts/delete-posts",
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Only posts created by the authenticated user can be deleted. Meta limits this "
        "operation to 100 deletes per account per day."
    ),
)
VERIFIED_READ_CAPABILITIES: Mapping[str, CapabilitySpec] = {
    PROFILE_CAPABILITY.name: PROFILE_CAPABILITY,
    OWN_POSTS_CAPABILITY.name: OWN_POSTS_CAPABILITY,
    POST_DETAIL_CAPABILITY.name: POST_DETAIL_CAPABILITY,
    REPLIES_CAPABILITY.name: REPLIES_CAPABILITY,
}
VERIFIED_WRITE_CAPABILITIES: Mapping[str, CapabilitySpec] = {
    TEXT_PUBLISH_CAPABILITY.name: TEXT_PUBLISH_CAPABILITY,
    CREATE_REPLY_CAPABILITY.name: CREATE_REPLY_CAPABILITY,
    REPOST_CAPABILITY.name: REPOST_CAPABILITY,
    DELETE_POST_CAPABILITY.name: DELETE_POST_CAPABILITY,
}


def require_capability(
    capabilities: Mapping[str, CapabilitySpec],
    capability: str,
) -> CapabilitySpec:
    spec = capabilities.get(capability)
    if spec is None or spec.status is not CapabilityStatus.IMPLEMENTED:
        raise CapabilityNotSupported(capability)
    return spec
