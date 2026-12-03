from asyncio import Event
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from thread_tui.api.errors import CapabilityNotSupported
from thread_tui.api.models import (
    DeleteReceipt,
    MediaAsset,
    ModerationReceipt,
    Page,
    PublishReceipt,
    RepostReceipt,
    ThreadsInsight,
    ThreadsPost,
    ThreadsProfile,
    ThreadsPublicProfile,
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

    async def search_posts(
        self,
        query: str,
        *,
        search_type: str = "TOP",
        search_mode: str = "KEYWORD",
        media_type: str | None = None,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]: ...

    async def lookup_public_profile(self, username: str) -> ThreadsPublicProfile: ...

    async def get_public_profile_posts(
        self,
        username: str,
        *,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]: ...

    async def publish_media_post(
        self,
        text: str,
        assets: tuple[MediaAsset, ...],
        *,
        cancel_event: Event | None = None,
    ) -> PublishReceipt: ...

    async def get_media_insights(self, post_id: str) -> tuple[ThreadsInsight, ...]: ...

    async def get_account_insights(self) -> tuple[ThreadsInsight, ...]: ...

    async def set_reply_hidden(self, reply_id: str, *, hidden: bool) -> ModerationReceipt: ...

    async def get_pending_replies(
        self,
        post_id: str,
        *,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]: ...

    async def moderate_pending_reply(
        self,
        reply_id: str,
        *,
        approve: bool,
    ) -> ModerationReceipt: ...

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
        "Text-only posts up to 500 UTF-8 bytes. Link attachments, polls, and other publishing "
        "options are not implemented by this capability."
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
SEARCH_CAPABILITY = CapabilitySpec(
    name="search",
    endpoint="GET /keyword_search",
    http_method="GET",
    required_scopes=("threads_basic", "threads_keyword_search"),
    documentation_url="https://developers.facebook.com/documentation/threads/keyword-search",
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Search mode and type follow Meta's documented values. Without approved access, "
        "results may be limited to posts owned by the authenticated user."
    ),
)
PROFILE_DISCOVERY_CAPABILITY = CapabilitySpec(
    name="profile_discovery",
    endpoint="GET /profile_lookup and GET /profile_posts",
    http_method="GET",
    required_scopes=("threads_basic", "threads_profile_discovery"),
    documentation_url="https://developers.facebook.com/documentation/threads/threads-profiles",
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Username lookup is exact. Only public profiles with at least 100 followers are "
        "returned; standard access is restricted to selected Meta profiles."
    ),
)
MEDIA_PUBLISH_CAPABILITY = CapabilitySpec(
    name="media_publish",
    endpoint="POST /{threads-user-id}/threads and POST /{threads-user-id}/threads_publish",
    http_method="POST",
    required_scopes=("threads_basic", "threads_content_publish"),
    documentation_url="https://developers.facebook.com/documentation/threads/posts",
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Media must be hosted at public HTTPS URLs. This client does not upload local files; "
        "carousels support 2–20 image/video items."
    ),
)
INSIGHTS_CAPABILITY = CapabilitySpec(
    name="insights",
    endpoint="GET /{threads-media-id}/insights and GET /{threads-user-id}/threads_insights",
    http_method="GET",
    required_scopes=("threads_basic", "threads_manage_insights"),
    documentation_url="https://developers.facebook.com/documentation/threads/insights",
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Only stable documented metrics are requested; metrics marked in development are "
        "deliberately excluded."
    ),
)
REPLY_MODERATION_CAPABILITY = CapabilitySpec(
    name="reply_moderation",
    endpoint=(
        "GET /{threads-media-id}/pending_replies, "
        "POST /{threads-reply-id}/manage_reply, "
        "POST /{threads-reply-id}/manage_pending_reply"
    ),
    http_method="GET, POST",
    required_scopes=("threads_basic", "threads_manage_replies"),
    documentation_url="https://developers.facebook.com/documentation/threads/reply-management",
    status=CapabilityStatus.IMPLEMENTED,
    limitation=(
        "Only top-level reply hiding and approval of eligible pending replies are supported."
    ),
)
VERIFIED_READ_CAPABILITIES: Mapping[str, CapabilitySpec] = {
    PROFILE_CAPABILITY.name: PROFILE_CAPABILITY,
    OWN_POSTS_CAPABILITY.name: OWN_POSTS_CAPABILITY,
    POST_DETAIL_CAPABILITY.name: POST_DETAIL_CAPABILITY,
    REPLIES_CAPABILITY.name: REPLIES_CAPABILITY,
    SEARCH_CAPABILITY.name: SEARCH_CAPABILITY,
    PROFILE_DISCOVERY_CAPABILITY.name: PROFILE_DISCOVERY_CAPABILITY,
    INSIGHTS_CAPABILITY.name: INSIGHTS_CAPABILITY,
    REPLY_MODERATION_CAPABILITY.name: REPLY_MODERATION_CAPABILITY,
}
VERIFIED_WRITE_CAPABILITIES: Mapping[str, CapabilitySpec] = {
    TEXT_PUBLISH_CAPABILITY.name: TEXT_PUBLISH_CAPABILITY,
    CREATE_REPLY_CAPABILITY.name: CREATE_REPLY_CAPABILITY,
    REPOST_CAPABILITY.name: REPOST_CAPABILITY,
    DELETE_POST_CAPABILITY.name: DELETE_POST_CAPABILITY,
    MEDIA_PUBLISH_CAPABILITY.name: MEDIA_PUBLISH_CAPABILITY,
    REPLY_MODERATION_CAPABILITY.name: REPLY_MODERATION_CAPABILITY,
}


def require_capability(
    capabilities: Mapping[str, CapabilitySpec],
    capability: str,
) -> CapabilitySpec:
    spec = capabilities.get(capability)
    if spec is None or spec.status is not CapabilityStatus.IMPLEMENTED:
        raise CapabilityNotSupported(capability)
    return spec
