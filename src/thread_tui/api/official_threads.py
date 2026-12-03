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
    OWN_POSTS_CAPABILITY,
    POST_DETAIL_CAPABILITY,
    PROFILE_CAPABILITY,
    REPLIES_CAPABILITY,
    REPOST_CAPABILITY,
    TEXT_PUBLISH_CAPABILITY,
    CapabilitySpec,
)
from thread_tui.api.errors import (
    AmbiguousWriteOutcomeError,
    AuthenticationError,
    NetworkError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    ServerError,
    ValidationError,
)
from thread_tui.api.models import (
    DeleteReceipt,
    Page,
    PublishReceipt,
    RepostReceipt,
    ThreadsPost,
    ThreadsProfile,
)
from thread_tui.api.validation import validate_media_id, validate_text_post

DEFAULT_API_BASE_URL: Final = "https://graph.threads.com/v1.0"
MAX_RESPONSE_BYTES: Final = 2 * 1024 * 1024
DEFAULT_TIMEOUT: Final = httpx.Timeout(10.0, connect=5.0)
TEXT_CONTAINER_PROCESSING_SECONDS: Final = 30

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
)

_AUTHENTICATION_CODES: Final = frozenset({102, 190, 463, 467})
_PERMISSION_CODES: Final = frozenset({10, 200, 272, 278, 280, 283, 286, 289, 299})
_RATE_LIMIT_CODES: Final = frozenset({4, 17, 32, 613})
_TRACE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class OfficialThreadsApi:
    """Adapter for documented Threads read, text-publishing, and repost endpoints."""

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
