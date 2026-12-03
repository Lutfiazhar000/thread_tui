from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Final, Literal
from urllib.parse import urlsplit

import httpx

from thread_tui.api.base import (
    CREATE_REPLY_CAPABILITY,
    DELETE_POST_CAPABILITY,
    INSIGHTS_CAPABILITY,
    MEDIA_PUBLISH_CAPABILITY,
    OWN_POSTS_CAPABILITY,
    POST_DETAIL_CAPABILITY,
    PROFILE_CAPABILITY,
    PROFILE_DISCOVERY_CAPABILITY,
    REPLIES_CAPABILITY,
    REPLY_MODERATION_CAPABILITY,
    REPOST_CAPABILITY,
    SEARCH_CAPABILITY,
    TEXT_PUBLISH_CAPABILITY,
    CapabilitySpec,
)
from thread_tui.api.errors import (
    AmbiguousWriteOutcomeError,
    AuthenticationError,
    MediaPublishCancelled,
    NetworkError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    ServerError,
    ValidationError,
)
from thread_tui.api.models import (
    DeleteReceipt,
    InsightValue,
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
from thread_tui.api.validation import (
    validate_media_assets,
    validate_media_id,
    validate_page_limit,
    validate_search,
    validate_text_post,
    validate_username,
)

DEFAULT_API_BASE_URL: Final = "https://graph.threads.com/v1.0"
MAX_RESPONSE_BYTES: Final = 2 * 1024 * 1024
DEFAULT_TIMEOUT: Final = httpx.Timeout(10.0, connect=5.0)
TEXT_CONTAINER_PROCESSING_SECONDS: Final = 30
MEDIA_CONTAINER_POLL_SECONDS: Final = 60
MEDIA_CONTAINER_MAX_POLLS: Final = 5

PROFILE_FIELDS: Final = (
    "id",
    "username",
    "name",
    "threads_profile_picture_url",
    "threads_biography",
    "is_verified",
)
POST_FIELDS: Final = (
    "id",
    "media_product_type",
    "media_type",
    "media_url",
    "permalink",
    "username",
    "text",
    "topic_tag",
    "timestamp",
    "shortcode",
    "thumbnail_url",
    "is_quote_post",
    "is_verified",
)
REPLY_FIELDS: Final = (
    "id",
    "text",
    "username",
    "permalink",
    "timestamp",
    "media_product_type",
    "media_type",
    "media_url",
    "shortcode",
    "thumbnail_url",
    "has_replies",
    "root_post",
    "replied_to",
    "is_reply",
    "is_verified",
    "hide_status",
)
SEARCH_FIELDS: Final = (
    "id",
    "text",
    "media_type",
    "permalink",
    "timestamp",
    "username",
    "has_replies",
    "is_quote_post",
    "is_reply",
)
PENDING_REPLY_FIELDS: Final = (
    "id",
    "text",
    "topic_tag",
    "timestamp",
    "media_product_type",
    "media_type",
    "media_url",
    "shortcode",
    "thumbnail_url",
    "children",
    "has_replies",
    "root_post",
    "replied_to",
    "is_reply",
    "hide_status",
    "reply_approval_status",
)
MEDIA_INSIGHT_METRICS: Final = "likes,replies,reposts,quotes"
ACCOUNT_INSIGHT_METRICS: Final = "views,likes,replies,reposts,quotes,followers_count"

_AUTHENTICATION_CODES: Final = frozenset({102, 190, 463, 467})
_PERMISSION_CODES: Final = frozenset({10, 200, 272, 278, 280, 283, 286, 289, 299})
_RATE_LIMIT_CODES: Final = frozenset({4, 17, 32, 613})
_TRACE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class OfficialThreadsApi:
    """Adapter for documented Threads API operations."""

    def __init__(
        self,
        access_token: str,
        *,
        base_url: str = DEFAULT_API_BASE_URL,
        requested_scopes: tuple[str, ...] = ("threads_basic",),
        http_client: httpx.AsyncClient | None = None,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        token = access_token.strip()
        if not token:
            raise ValueError("A Threads access token is required.")
        if max_response_bytes < 1:
            raise ValueError("max_response_bytes must be positive.")
        self._access_token = token
        self._base_url = _normalize_base_url(base_url)
        if "threads_basic" not in requested_scopes:
            raise ValueError("requested_scopes must include threads_basic.")
        self._requested_scopes = frozenset(requested_scopes)
        self._max_response_bytes = max_response_bytes
        self._clock = clock
        self._sleep = sleep
        self._client = http_client or httpx.AsyncClient(
            timeout=DEFAULT_TIMEOUT,
            follow_redirects=False,
        )
        self._owns_client = http_client is None

    @property
    def capabilities(self) -> Mapping[str, CapabilitySpec]:
        return {
            PROFILE_CAPABILITY.name: PROFILE_CAPABILITY,
            OWN_POSTS_CAPABILITY.name: OWN_POSTS_CAPABILITY,
            POST_DETAIL_CAPABILITY.name: POST_DETAIL_CAPABILITY,
            REPLIES_CAPABILITY.name: REPLIES_CAPABILITY,
            TEXT_PUBLISH_CAPABILITY.name: TEXT_PUBLISH_CAPABILITY,
            CREATE_REPLY_CAPABILITY.name: CREATE_REPLY_CAPABILITY,
            REPOST_CAPABILITY.name: REPOST_CAPABILITY,
            DELETE_POST_CAPABILITY.name: DELETE_POST_CAPABILITY,
            SEARCH_CAPABILITY.name: SEARCH_CAPABILITY,
            PROFILE_DISCOVERY_CAPABILITY.name: PROFILE_DISCOVERY_CAPABILITY,
            MEDIA_PUBLISH_CAPABILITY.name: MEDIA_PUBLISH_CAPABILITY,
            INSIGHTS_CAPABILITY.name: INSIGHTS_CAPABILITY,
            REPLY_MODERATION_CAPABILITY.name: REPLY_MODERATION_CAPABILITY,
        }

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> OfficialThreadsApi:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def get_current_profile(self) -> ThreadsProfile:
        payload = await self._get_json(
            "me",
            {"fields": ",".join(PROFILE_FIELDS)},
            required_scopes=PROFILE_CAPABILITY.required_scopes,
        )
        return _parse_profile(payload)

    async def get_own_posts(
        self,
        *,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]:
        parameters = {"fields": ",".join(POST_FIELDS), "limit": str(limit)}
        if after is not None:
            parameters["after"] = after
        payload = await self._get_json(
            "me/threads",
            parameters,
            required_scopes=OWN_POSTS_CAPABILITY.required_scopes,
        )
        return _parse_post_page(payload)

    async def get_post(self, post_id: str) -> ThreadsPost:
        validated_id = validate_media_id(post_id)
        payload = await self._get_json(
            validated_id,
            {"fields": ",".join(POST_FIELDS)},
            required_scopes=POST_DETAIL_CAPABILITY.required_scopes,
        )
        return _parse_post(payload)

    async def get_post_replies(
        self,
        post_id: str,
        *,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]:
        validated_id = validate_media_id(post_id)
        parameters = {
            "fields": ",".join(REPLY_FIELDS),
            "reverse": "false",
            "limit": str(limit),
        }
        if after is not None:
            parameters["after"] = after
        payload = await self._get_json(
            f"{validated_id}/replies",
            parameters,
            required_scopes=REPLIES_CAPABILITY.required_scopes,
        )
        return _parse_post_page(payload)

    async def publish_text_post(self, text: str) -> PublishReceipt:
        validate_text_post(text)
        required_scopes = TEXT_PUBLISH_CAPABILITY.required_scopes
        self._require_requested_scopes(required_scopes)
        container_id = await self._create_text_container(text, required_scopes)
        await self._sleep(TEXT_CONTAINER_PROCESSING_SECONDS)
        return await self._publish_container(container_id, required_scopes)

    async def create_reply(self, text: str, reply_to_id: str) -> PublishReceipt:
        validate_text_post(text)
        validated_reply_id = validate_media_id(reply_to_id)
        required_scopes = CREATE_REPLY_CAPABILITY.required_scopes
        self._require_requested_scopes(required_scopes)
        container_id = await self._post_form(
            "me/threads",
            {
                "media_type": "TEXT",
                "text": text,
                "reply_to_id": validated_reply_id,
            },
            required_scopes=required_scopes,
        )
        await self._sleep(TEXT_CONTAINER_PROCESSING_SECONDS)
        return await self._publish_container(container_id, required_scopes)

    async def repost_post(self, post_id: str) -> RepostReceipt:
        validated_id = validate_media_id(post_id)
        required_scopes = REPOST_CAPABILITY.required_scopes
        self._require_requested_scopes(required_scopes)
        payload = await self._write_json(
            "POST",
            f"{validated_id}/repost",
            {},
            required_scopes=required_scopes,
            ambiguous_action="reposted the post",
            ambiguous_recovery="Check your Threads profile's Reposts tab before retrying.",
        )
        try:
            repost_id = _required_numeric_response_id(payload)
        except ValidationError as exc:
            raise _ambiguous_write_error(
                "reposted the post",
                "did not confirm its ID",
                "Check your Threads profile's Reposts tab before retrying.",
            ) from exc
        return RepostReceipt(repost_id=repost_id)

    async def delete_post(self, post_id: str) -> DeleteReceipt:
        validated_id = validate_media_id(post_id)
        required_scopes = DELETE_POST_CAPABILITY.required_scopes
        self._require_requested_scopes(required_scopes)
        payload = await self._write_json(
            "DELETE",
            validated_id,
            {},
            required_scopes=required_scopes,
            ambiguous_action="deleted the post",
            ambiguous_recovery="Refresh My Threads before considering another delete.",
        )
        if not isinstance(payload, dict):
            raise _ambiguous_write_error(
                "deleted the post",
                "returned an invalid response",
                "Refresh My Threads before considering another delete.",
            )
        if payload.get("success") is False:
            raise ValidationError("Threads did not delete the requested post.")
        if payload.get("success") is not True:
            raise _ambiguous_write_error(
                "deleted the post",
                "did not confirm success",
                "Refresh My Threads before considering another delete.",
            )
        try:
            deleted_id = _required_numeric_response_id(payload, "deleted_id")
        except ValidationError as exc:
            raise _ambiguous_write_error(
                "deleted the post",
                "did not confirm its ID",
                "Refresh My Threads before considering another delete.",
            ) from exc
        if deleted_id != validated_id:
            raise _ambiguous_write_error(
                "deleted the post",
                "returned a different post ID",
                "Refresh My Threads before considering another delete.",
            )
        return DeleteReceipt(deleted_id=deleted_id)

    async def search_posts(
        self,
        query: str,
        *,
        search_type: str = "TOP",
        search_mode: str = "KEYWORD",
        media_type: str | None = None,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]:
        validate_page_limit(limit)
        value, selected_type, selected_mode, selected_media = validate_search(
            query,
            search_type,
            search_mode,
            media_type,
        )
        self._require_requested_scopes(SEARCH_CAPABILITY.required_scopes)
        parameters = {
            "q": value,
            "search_type": selected_type,
            "search_mode": selected_mode,
            "fields": ",".join(SEARCH_FIELDS),
            "limit": str(limit),
        }
        if selected_media is not None:
            parameters["media_type"] = selected_media
        if after is not None:
            parameters["after"] = after
        payload = await self._get_json(
            "keyword_search",
            parameters,
            required_scopes=SEARCH_CAPABILITY.required_scopes,
        )
        return _parse_post_page(payload)

    async def lookup_public_profile(self, username: str) -> ThreadsPublicProfile:
        value = validate_username(username)
        self._require_requested_scopes(PROFILE_DISCOVERY_CAPABILITY.required_scopes)
        payload = await self._get_json(
            "profile_lookup",
            {"username": value},
            required_scopes=PROFILE_DISCOVERY_CAPABILITY.required_scopes,
        )
        return _parse_public_profile(payload)

    async def get_public_profile_posts(
        self,
        username: str,
        *,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]:
        value = validate_username(username)
        validate_page_limit(limit)
        self._require_requested_scopes(PROFILE_DISCOVERY_CAPABILITY.required_scopes)
        parameters = {
            "username": value,
            "fields": ",".join(POST_FIELDS),
            "limit": str(limit),
        }
        if after is not None:
            parameters["after"] = after
        payload = await self._get_json(
            "profile_posts",
            parameters,
            required_scopes=PROFILE_DISCOVERY_CAPABILITY.required_scopes,
        )
        return _parse_post_page(payload)

    async def publish_media_post(
        self,
        text: str,
        assets: tuple[MediaAsset, ...],
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> PublishReceipt:
        validated_assets = validate_media_assets(text, assets)
        required_scopes = MEDIA_PUBLISH_CAPABILITY.required_scopes
        self._require_requested_scopes(required_scopes)
        caption = text if text.strip() else None
        child_ids: list[str] = []

        for asset in validated_assets:
            fields = {
                "media_type": asset.media_type,
                "image_url" if asset.media_type == "IMAGE" else "video_url": asset.url,
            }
            if len(validated_assets) == 1 and text.strip():
                fields["text"] = text
            if len(validated_assets) > 1:
                fields["is_carousel_item"] = "true"
            child_id = await self._post_form(
                "me/threads",
                fields,
                required_scopes=required_scopes,
            )
            child_ids.append(child_id)
            await self._wait_for_media_container(child_id, cancel_event)

        if len(child_ids) == 1:
            creation_id = child_ids[0]
        else:
            fields = {
                "media_type": "CAROUSEL",
                "children": ",".join(child_ids),
            }
            if caption is not None:
                fields["text"] = caption
            creation_id = await self._post_form(
                "me/threads",
                fields,
                required_scopes=required_scopes,
            )
            await self._wait_for_media_container(creation_id, cancel_event)

        if cancel_event is not None and cancel_event.is_set():
            raise MediaPublishCancelled(
                "Media processing was cancelled before publishing. The media container "
                "was not published."
            )
        return await self._publish_container(creation_id, required_scopes)

    async def get_media_insights(self, post_id: str) -> tuple[ThreadsInsight, ...]:
        validated_id = validate_media_id(post_id)
        self._require_requested_scopes(INSIGHTS_CAPABILITY.required_scopes)
        payload = await self._get_json(
            f"{validated_id}/insights",
            {"metric": MEDIA_INSIGHT_METRICS},
            required_scopes=INSIGHTS_CAPABILITY.required_scopes,
        )
        return _parse_insights(payload)

    async def get_account_insights(self) -> tuple[ThreadsInsight, ...]:
        self._require_requested_scopes(INSIGHTS_CAPABILITY.required_scopes)
        payload = await self._get_json(
            "me/threads_insights",
            {"metric": ACCOUNT_INSIGHT_METRICS},
            required_scopes=INSIGHTS_CAPABILITY.required_scopes,
        )
        return _parse_insights(payload)

    async def set_reply_hidden(self, reply_id: str, *, hidden: bool) -> ModerationReceipt:
        validated_id = validate_media_id(reply_id)
        required_scopes = REPLY_MODERATION_CAPABILITY.required_scopes
        self._require_requested_scopes(required_scopes)
        payload = await self._write_json(
            "POST",
            f"{validated_id}/manage_reply",
            {"hide": str(hidden).lower()},
            required_scopes=required_scopes,
            ambiguous_action="changed the reply's visibility",
            ambiguous_recovery="Refresh the conversation before trying again.",
        )
        return _parse_moderation_receipt(payload)

    async def get_pending_replies(
        self,
        post_id: str,
        *,
        after: str | None = None,
        limit: int = 20,
    ) -> Page[ThreadsPost]:
        validated_id = validate_media_id(post_id)
        validate_page_limit(limit)
        self._require_requested_scopes(REPLY_MODERATION_CAPABILITY.required_scopes)
        parameters = {
            "fields": ",".join(PENDING_REPLY_FIELDS),
            "reverse": "true",
            "limit": str(limit),
        }
        if after is not None:
            parameters["after"] = after
        payload = await self._get_json(
            f"{validated_id}/pending_replies",
            parameters,
            required_scopes=REPLY_MODERATION_CAPABILITY.required_scopes,
        )
        return _parse_post_page(payload)

    async def moderate_pending_reply(
        self,
        reply_id: str,
        *,
        approve: bool,
    ) -> ModerationReceipt:
        validated_id = validate_media_id(reply_id)
        required_scopes = REPLY_MODERATION_CAPABILITY.required_scopes
        self._require_requested_scopes(required_scopes)
        payload = await self._write_json(
            "POST",
            f"{validated_id}/manage_pending_reply",
            {"approve": str(approve).lower()},
            required_scopes=required_scopes,
            ambiguous_action="moderated the pending reply",
            ambiguous_recovery="Refresh pending replies before trying again.",
        )
        return _parse_moderation_receipt(payload)

    async def _wait_for_media_container(
        self,
        container_id: str,
        cancel_event: asyncio.Event | None,
    ) -> None:
        for poll in range(MEDIA_CONTAINER_MAX_POLLS):
            if cancel_event is not None and cancel_event.is_set():
                raise MediaPublishCancelled(
                    "Media processing was cancelled before publishing. The media container "
                    "was not published."
                )
            payload = await self._get_json(
                container_id,
                {"fields": "status,error_message"},
                required_scopes=MEDIA_PUBLISH_CAPABILITY.required_scopes,
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("status"), str):
                raise ValidationError("Threads returned an invalid media container status.")
            status = payload["status"]
            if status == "FINISHED":
                return
            if status in {"ERROR", "EXPIRED"}:
                raise ValidationError(
                    "Threads could not process the media container. Check the URL and "
                    "Meta's current media specifications before retrying."
                )
            if status == "PUBLISHED":
                raise AmbiguousWriteOutcomeError(
                    "Threads reports this media container as already published. Check your "
                    "profile before retrying."
                )
            if status != "IN_PROGRESS":
                raise ValidationError("Threads returned an unknown media container status.")
            if poll < MEDIA_CONTAINER_MAX_POLLS - 1:
                await self._wait_or_cancel(cancel_event)
        raise ValidationError(
            "Media processing did not finish within five minutes. The post was not published; "
            "check Threads before creating another container."
        )

    async def _wait_or_cancel(self, cancel_event: asyncio.Event | None) -> None:
        if cancel_event is None:
            await self._sleep(MEDIA_CONTAINER_POLL_SECONDS)
            return
        try:
            await asyncio.wait_for(
                cancel_event.wait(),
                timeout=MEDIA_CONTAINER_POLL_SECONDS,
            )
        except TimeoutError:
            return
        raise MediaPublishCancelled(
            "Media processing was cancelled before publishing. The media container "
            "was not published."
        )

    async def _create_text_container(self, text: str, scopes: tuple[str, ...]) -> str:
        return await self._post_form(
            "me/threads",
            {"media_type": "TEXT", "text": text},
            required_scopes=scopes,
        )

    async def _publish_container(
        self,
        container_id: str,
        required_scopes: tuple[str, ...],
    ) -> PublishReceipt:
        try:
            payload = await self._write_json(
                "POST",
                "me/threads_publish",
                {"creation_id": container_id},
                required_scopes=required_scopes,
                ambiguous_action="published the content",
                ambiguous_recovery="Check your profile before retrying.",
            )
        except ValidationError as exc:
            raise AmbiguousWriteOutcomeError(
                "Threads may have published the content but returned an invalid response. "
                "Check your profile before retrying."
            ) from exc
        try:
            media_id = _required_numeric_response_id(payload)
        except ValidationError as exc:
            raise AmbiguousWriteOutcomeError(
                "Threads may have published the content but did not confirm its ID. "
                "Check your profile before retrying."
            ) from exc
        return PublishReceipt(media_id=media_id)

    def _require_requested_scopes(self, required_scopes: tuple[str, ...]) -> None:
        missing = tuple(scope for scope in required_scopes if scope not in self._requested_scopes)
        if missing:
            scopes = ",".join(required_scopes)
            raise PermissionDeniedError(
                "The current login did not request the required permission(s): "
                f"{', '.join(missing)}. Set THREAD_TUI_SCOPES={scopes} and run "
                "`thread-tui login` again."
            )

    async def _post_form(
        self,
        path: str,
        fields: Mapping[str, str],
        *,
        required_scopes: tuple[str, ...],
    ) -> str:
        payload = await self._write_json(
            "POST",
            path,
            fields,
            required_scopes=required_scopes,
        )
        return _required_numeric_response_id(payload)

    async def _write_json(
        self,
        method: Literal["POST", "DELETE"],
        path: str,
        fields: Mapping[str, str],
        *,
        required_scopes: tuple[str, ...],
        ambiguous_action: str | None = None,
        ambiguous_recovery: str = "Check Threads before retrying.",
    ) -> object:
        url = f"{self._base_url}/{path.lstrip('/')}"
        form_data = {**fields, "access_token": self._access_token}
        if method == "DELETE":
            request = self._client.stream(
                method,
                url,
                params={"access_token": self._access_token},
            )
        else:
            request = self._client.stream(method, url, data=form_data)
        try:
            async with request as response:
                status_code = response.status_code
                headers = response.headers
                body = await self._read_bounded_body(response)
        except httpx.TimeoutException as exc:
            if ambiguous_action is not None:
                raise _ambiguous_write_error(
                    ambiguous_action,
                    "timed out",
                    ambiguous_recovery,
                ) from exc
            raise NetworkError("The Threads request timed out.") from exc
        except httpx.NetworkError as exc:
            if ambiguous_action is not None:
                raise _ambiguous_write_error(
                    ambiguous_action,
                    "encountered a network error",
                    ambiguous_recovery,
                ) from exc
            raise NetworkError("The Threads request failed due to a network error.") from exc
        except httpx.RequestError as exc:
            if ambiguous_action is not None:
                raise _ambiguous_write_error(
                    ambiguous_action,
                    "could not be read",
                    ambiguous_recovery,
                ) from exc
            raise NetworkError("The Threads response could not be read.") from exc
        except ValidationError as exc:
            if ambiguous_action is not None:
                raise _ambiguous_write_error(
                    ambiguous_action,
                    "returned an invalid response",
                    ambiguous_recovery,
                ) from exc
            raise

        if ambiguous_action is not None and (status_code >= 500 or 300 <= status_code < 400):
            raise _ambiguous_write_error(
                ambiguous_action,
                f"returned HTTP {status_code}",
                ambiguous_recovery,
            )
        if status_code >= 400:
            raise self._api_error(status_code, headers, body, required_scopes)

        try:
            return json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            if ambiguous_action is not None:
                raise _ambiguous_write_error(
                    ambiguous_action,
                    "returned an invalid response",
                    ambiguous_recovery,
                ) from exc
            raise ValidationError("Threads returned an invalid response.") from exc

    async def _get_json(
        self,
        path: str,
        parameters: Mapping[str, str],
        *,
        required_scopes: tuple[str, ...],
    ) -> object:
        query = dict(parameters)
        query["access_token"] = self._access_token
        url = f"{self._base_url}/{path.lstrip('/')}"
        try:
            async with self._client.stream("GET", url, params=query) as response:
                status_code = response.status_code
                headers = response.headers
                body = await self._read_bounded_body(response)
        except httpx.TimeoutException as exc:
            raise NetworkError("The Threads request timed out.") from exc
        except httpx.RequestError as exc:
            raise NetworkError("The Threads request failed due to a network error.") from exc

        if status_code >= 400:
            raise self._api_error(status_code, headers, body, required_scopes)

        try:
            payload: object = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValidationError("Threads returned an invalid response.") from exc
        return payload

    async def _read_bounded_body(self, response: httpx.Response) -> bytes:
        body = bytearray()
        async for chunk in response.aiter_bytes():
            if len(body) + len(chunk) > self._max_response_bytes:
                raise ValidationError("Threads returned an oversized response.")
            body.extend(chunk)
        return bytes(body)

    def _api_error(
        self,
        status_code: int,
        headers: httpx.Headers,
        body: bytes,
        required_scopes: tuple[str, ...],
    ) -> Exception:
        code, trace_id = _error_envelope(body)
        if status_code == 401 or code in _AUTHENTICATION_CODES:
            return AuthenticationError(
                "Threads authentication is missing, expired, or revoked. "
                "Authorize the account again."
            )
        if status_code == 429 or code in _RATE_LIMIT_CODES:
            return RateLimitedError(
                "Threads rate limit reached. Wait before retrying.",
                retry_at=_retry_at(headers, self._clock()),
            )
        if status_code == 403 or code in _PERMISSION_CODES:
            return PermissionDeniedError(
                "The account has not granted the required permission(s): "
                f"{', '.join(required_scopes)}."
            )
        if status_code == 404:
            return NotFoundError("Threads did not find the requested post.")
        if status_code >= 500:
            suffix = f", trace ID {trace_id}" if trace_id else ""
            return ServerError(f"Threads returned a server error (HTTP {status_code}{suffix}).")
        return ValidationError(f"Threads rejected the request (HTTP {status_code}).")


def _normalize_base_url(base_url: str) -> str:
    value = base_url.strip().rstrip("/")
    try:
        parsed = urlsplit(value)
    except ValueError as exc:
        raise ValueError("The Threads API base URL is invalid.") from exc
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("The Threads API base URL must be an HTTPS URL without credentials.")
    return value


def _parse_profile(payload: object) -> ThreadsProfile:
    if not isinstance(payload, dict):
        raise ValidationError("Threads returned an invalid profile response.")
    user_id = _required_id(payload, "id")
    return ThreadsProfile(
        user_id=user_id,
        username=_optional_string(payload, "username"),
        name=_optional_string(payload, "name"),
        biography=_optional_string(payload, "threads_biography"),
        profile_picture_url=_optional_string(payload, "threads_profile_picture_url"),
        is_verified=_optional_bool(payload, "is_verified"),
    )


def _parse_public_profile(payload: object) -> ThreadsPublicProfile:
    if not isinstance(payload, dict):
        raise ValidationError("Threads returned an invalid public profile response.")
    username = _optional_string(payload, "username")
    if not username:
        raise ValidationError("Threads returned an invalid public profile response.")
    return ThreadsPublicProfile(
        username=username,
        name=_optional_string(payload, "name"),
        biography=_optional_string(payload, "biography"),
        profile_picture_url=_optional_string(payload, "profile_picture_url"),
        follower_count=_optional_count(payload, "follower_count"),
        likes_count=_optional_count(payload, "likes_count"),
        replies_count=_optional_count(payload, "replies_count"),
        quotes_count=_optional_count(payload, "quotes_count"),
        reposts_count=_optional_count(payload, "reposts_count"),
        views_count=_optional_count(payload, "views_count"),
        is_verified=_optional_bool(payload, "is_verified"),
    )


def _parse_insights(payload: object) -> tuple[ThreadsInsight, ...]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValidationError("Threads returned an invalid insights response.")
    insights: list[ThreadsInsight] = []
    for item in payload["data"]:
        if not isinstance(item, dict):
            raise ValidationError("Threads returned an invalid insight metric.")
        name = _optional_string(item, "name")
        if not name:
            raise ValidationError("Threads returned an invalid insight metric.")
        values: list[InsightValue] = []
        raw_values = item.get("values")
        if isinstance(raw_values, list):
            for raw_value in raw_values:
                if not isinstance(raw_value, dict):
                    continue
                value = _optional_scalar(raw_value.get("value"))
                if value is not None:
                    values.append(
                        InsightValue(
                            value=value,
                            end_time=_optional_timestamp(raw_value, "end_time"),
                        )
                    )
        total_value = item.get("total_value")
        if isinstance(total_value, dict):
            value = _optional_scalar(total_value.get("value"))
            if value is not None:
                values.append(InsightValue(value=value))
        insights.append(
            ThreadsInsight(
                name=name,
                period=_optional_string(item, "period"),
                values=tuple(values),
            )
        )
    return tuple(insights)


def _parse_post_page(payload: object) -> Page[ThreadsPost]:
    if not isinstance(payload, dict):
        raise ValidationError("Threads returned an invalid post response.")
    data = payload.get("data")
    if not isinstance(data, list):
        raise ValidationError("Threads returned an invalid post response.")

    posts = tuple(_parse_post(item) for item in data)
    paging = payload.get("paging")
    next_cursor: str | None = None
    if posts and isinstance(paging, dict):
        cursors = paging.get("cursors")
        if isinstance(cursors, dict):
            after = cursors.get("after")
            if isinstance(after, str) and after:
                next_cursor = after
    return Page(items=posts, next_cursor=next_cursor)


def _parse_post(payload: object) -> ThreadsPost:
    if not isinstance(payload, dict):
        raise ValidationError("Threads returned an invalid post object.")
    return ThreadsPost(
        post_id=_required_id(payload, "id"),
        text=_optional_string(payload, "text"),
        username=_optional_string(payload, "username"),
        timestamp=_optional_timestamp(payload, "timestamp"),
        permalink=_optional_string(payload, "permalink"),
        media_type=_optional_string(payload, "media_type"),
        topic_tag=_optional_string(payload, "topic_tag"),
        media_url=_optional_string(payload, "media_url"),
        thumbnail_url=_optional_string(payload, "thumbnail_url"),
        has_replies=_optional_bool(payload, "has_replies"),
        is_reply=_optional_bool(payload, "is_reply"),
        replied_to_id=_optional_id(payload, "replied_to"),
        root_post_id=_optional_id(payload, "root_post"),
        is_verified=_optional_bool(payload, "is_verified"),
        hide_status=_optional_string(payload, "hide_status"),
        reply_approval_status=_optional_string(payload, "reply_approval_status"),
    )


def _required_id(payload: Mapping[str, object], key: str) -> str:
    value = payload.get(key)
    if isinstance(value, bool):
        raise ValidationError("Threads returned an invalid ID.")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValidationError("Threads returned an invalid ID.")


def _required_numeric_response_id(payload: object, key: str = "id") -> str:
    if not isinstance(payload, dict):
        raise ValidationError("Threads returned an invalid ID response.")
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValidationError("Threads returned an invalid ID.")
    identifier = str(value)
    if not identifier.isascii() or not identifier.isdigit():
        raise ValidationError("Threads returned an invalid ID.")
    return identifier


def _ambiguous_write_error(
    action: str,
    reason: str,
    recovery: str,
) -> AmbiguousWriteOutcomeError:
    return AmbiguousWriteOutcomeError(
        f"Threads may have {action}, but the client did not receive confirmation because "
        f"the request {reason}. {recovery}"
    )


def _optional_id(payload: Mapping[str, object], key: str) -> str | None:
    value = payload.get(key)
    if isinstance(value, dict):
        nested = value.get("id")
        if isinstance(nested, bool):
            return None
        if isinstance(nested, int):
            return str(nested)
        if isinstance(nested, str) and nested.strip():
            return nested.strip()
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _optional_string(payload: Mapping[str, object], key: str) -> str | None:
    value = payload.get(key)
    return value if isinstance(value, str) else None


def _optional_bool(payload: Mapping[str, object], key: str) -> bool | None:
    value = payload.get(key)
    return value if isinstance(value, bool) else None


def _optional_count(payload: Mapping[str, object], key: str) -> int | None:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _optional_scalar(value: object) -> int | float | str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str) and value:
        return value
    return None


def _optional_timestamp(payload: Mapping[str, object], key: str) -> datetime | None:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _parse_moderation_receipt(payload: object) -> ModerationReceipt:
    if not isinstance(payload, dict):
        raise AmbiguousWriteOutcomeError(
            "Threads may have changed the reply, but did not return a confirmation. "
            "Refresh the conversation before trying again."
        )
    if payload.get("success") is False:
        raise ValidationError("Threads did not confirm the requested moderation action.")
    if payload.get("success") is not True:
        raise AmbiguousWriteOutcomeError(
            "Threads may have changed the reply, but did not return a confirmation. "
            "Refresh the conversation before trying again."
        )
    return ModerationReceipt(success=True)


def _error_envelope(body: bytes) -> tuple[int | None, str | None]:
    try:
        payload: object = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, None
    if not isinstance(payload, dict):
        return None, None
    error = payload.get("error")
    if not isinstance(error, dict):
        return None, None
    code = error.get("code")
    trace_id = error.get("fbtrace_id")
    if isinstance(code, bool) or not isinstance(code, int):
        code = None
    if not isinstance(trace_id, str) or _TRACE_ID.fullmatch(trace_id) is None:
        trace_id = None
    return code, trace_id


def _retry_at(headers: httpx.Headers, now: datetime) -> datetime | None:
    raw_value = headers.get("Retry-After")
    if raw_value is None:
        return None
    value = raw_value.strip()
    if value.isdigit():
        return now + timedelta(seconds=int(value))
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
