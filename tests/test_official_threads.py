import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from thread_tui.api.errors import (
    AuthenticationError,
    NetworkError,
    PermissionDeniedError,
    RateLimitedError,
    ServerError,
    ValidationError,
)
from thread_tui.api.official_threads import OfficialThreadsApi

FIXED_NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def run_with_handler(
    handler: httpx.MockTransport,
    operation,
    *,
    base_url: str = "https://graph.threads.com/v1.0",
    max_response_bytes: int = 2 * 1024 * 1024,
    token: str = "secret-token",
) -> object:
    async def scenario() -> object:
        async with httpx.AsyncClient(transport=handler) as client:
            api = OfficialThreadsApi(
                token,
                base_url=base_url,
                http_client=client,
                max_response_bytes=max_response_bytes,
                clock=lambda: FIXED_NOW,
            )
            try:
                return await operation(api)
            finally:
                await api.aclose()

    return asyncio.run(scenario())


def test_profile_response_is_parsed_and_partial_fields_are_tolerated() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": 1234567,
                "username": "threadsapitestuser",
                "name": "Threads API Test User",
                "threads_profile_picture_url": "https://cdn.example.test/picture",
                "threads_biography": "This is my Threads bio.",
                "is_verified": False,
            },
        )

    profile = run_with_handler(
        httpx.MockTransport(handler),
        lambda api: api.get_current_profile(),
    )

    assert profile.user_id == "1234567"
    assert profile.username == "threadsapitestuser"
    assert profile.biography == "This is my Threads bio."
    assert profile.is_verified is False
    assert len(requests) == 1
    assert requests[0].url.path == "/v1.0/me"
    assert requests[0].url.params["fields"] == (
        "id,username,name,threads_profile_picture_url,threads_biography,is_verified"
    )
    assert requests[0].url.params["access_token"] == "secret-token"

    def partial_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "123"})

    partial = run_with_handler(
        httpx.MockTransport(partial_handler),
        lambda api: api.get_current_profile(),
    )
    assert partial.user_id == "123"
    assert partial.username is None
    assert partial.name is None
    assert partial.biography is None


def test_own_posts_use_documented_fields_and_api_cursor() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "111",
                        "media_type": "TEXT_POST",
                        "permalink": "https://www.threads.com/@user/post/abc",
                        "username": "user",
                        "text": "Today Is Monday",
                        "topic_tag": "Mondays",
                        "timestamp": "2023-10-17T05:42:03+0000",
                    }
                ],
                "paging": {"cursors": {"before": "BEFORE", "after": "AFTER"}},
            },
        )

    async def operation(api: OfficialThreadsApi):
        first = await api.get_own_posts(limit=20)
        second = await api.get_own_posts(after=first.next_cursor, limit=20)
        return first, second

    first, second = run_with_handler(httpx.MockTransport(handler), operation)

    assert len(first.items) == 1
    assert first.items[0].post_id == "111"
    assert first.items[0].text == "Today Is Monday"
    assert first.items[0].topic_tag == "Mondays"
    assert first.items[0].timestamp == datetime(2023, 10, 17, 5, 42, 3, tzinfo=UTC)
    assert first.next_cursor == "AFTER"
    assert second.next_cursor == "AFTER"
    assert len(requests) == 2
    assert requests[0].url.path == "/v1.0/me/threads"
    assert requests[0].url.params["limit"] == "20"
    assert "topic_tag" in requests[0].url.params["fields"]
    assert "after" not in requests[0].url.params
    assert requests[1].url.params["after"] == "AFTER"


def test_empty_page_has_no_next_cursor() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"data": [], "paging": {"cursors": {"after": "CURSOR"}}},
        )

    page = run_with_handler(
        httpx.MockTransport(handler),
        lambda api: api.get_own_posts(),
    )
    assert page.items == ()
    assert page.next_cursor is None


def test_single_post_request_uses_media_id_path() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": "999",
                "text": "A post",
                "username": "user",
                "timestamp": "2023-10-09T23:18:27+0000",
                "permalink": "https://www.threads.com/@user/post/abc",
                "media_type": "IMAGE",
                "media_url": "https://cdn.example.test/image.jpg",
            },
        )

    post = run_with_handler(
        httpx.MockTransport(handler),
        lambda api: api.get_post("999"),
    )

    assert post.post_id == "999"
    assert post.media_type == "IMAGE"
    assert requests[0].url.path == "/v1.0/999"


def test_invalid_media_id_is_rejected_without_a_request() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={})

    with pytest.raises(ValidationError):
        run_with_handler(
            httpx.MockTransport(handler),
            lambda api: api.get_post("../me"),
        )
    assert requests == []


def test_replies_use_reply_fields_and_pagination() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "222",
                        "text": "First Reply",
                        "username": "user",
                        "timestamp": "2024-01-01T18:20:00+0000",
                        "media_type": "TEXT_POST",
                        "has_replies": True,
                        "replied_to": {"id": "111"},
                        "root_post": {"id": "111"},
                        "is_reply": True,
                    }
                ],
                "paging": {"cursors": {"after": "NEXT"}},
            },
        )

    page = run_with_handler(
        httpx.MockTransport(handler),
        lambda api: api.get_post_replies("111", limit=20),
    )

    assert page.items[0].post_id == "222"
    assert page.items[0].has_replies is True
    assert page.items[0].replied_to_id == "111"
    assert page.items[0].root_post_id == "111"
    assert page.next_cursor == "NEXT"
    assert requests[0].url.path == "/v1.0/111/replies"
    assert requests[0].url.params["reverse"] == "false"
    assert "has_replies" in requests[0].url.params["fields"]


def test_authentication_error_does_not_echo_token() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={"error": {"code": 190, "message": "access_token=secret-token is invalid"}},
        )

    with pytest.raises(AuthenticationError) as error:
        run_with_handler(
            httpx.MockTransport(handler),
            lambda api: api.get_current_profile(),
        )
    assert "secret-token" not in str(error.value)


def test_permission_error_names_required_scope() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"code": 200}})

    with pytest.raises(PermissionDeniedError, match="threads_read_replies"):
        run_with_handler(
            httpx.MockTransport(handler),
            lambda api: api.get_post_replies("111"),
        )


def test_rate_limit_respects_retry_after_header() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "60"}, json={})

    with pytest.raises(RateLimitedError) as error:
        run_with_handler(
            httpx.MockTransport(handler),
            lambda api: api.get_own_posts(),
        )
    assert error.value.retry_at == FIXED_NOW + timedelta(seconds=60)


def test_server_error_includes_safe_trace_id() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            json={"error": {"code": 1, "fbtrace_id": "AbC_123", "message": "secret-token"}},
        )

    with pytest.raises(ServerError, match="AbC_123") as error:
        run_with_handler(
            httpx.MockTransport(handler),
            lambda api: api.get_own_posts(),
        )
    assert "secret-token" not in str(error.value)


def test_http_error_body_is_not_echoed() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "access_token=secret-token"}})

    with pytest.raises(ValidationError) as error:
        run_with_handler(
            httpx.MockTransport(handler),
            lambda api: api.get_own_posts(),
        )
    assert "secret-token" not in str(error.value)


def test_malformed_and_oversized_responses_are_validation_errors() -> None:
    def malformed(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    with pytest.raises(ValidationError):
        run_with_handler(httpx.MockTransport(malformed), lambda api: api.get_own_posts())

    def oversized(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 11)

    with pytest.raises(ValidationError, match="oversized"):
        run_with_handler(
            httpx.MockTransport(oversized),
            lambda api: api.get_own_posts(),
            max_response_bytes=10,
        )


def test_malformed_page_envelopes_are_rejected() -> None:
    def not_a_list(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": {}})

    with pytest.raises(ValidationError):
        run_with_handler(httpx.MockTransport(not_a_list), lambda api: api.get_own_posts())

    def missing_id(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"text": "no id"}]})

    with pytest.raises(ValidationError):
        run_with_handler(httpx.MockTransport(missing_id), lambda api: api.get_own_posts())


@pytest.mark.parametrize(
    "network_error",
    [
        httpx.ConnectError("access_token=secret-token"),
        httpx.ReadTimeout("access_token=secret-token"),
    ],
)
def test_network_errors_are_safe(network_error: httpx.RequestError) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise network_error

    with pytest.raises(NetworkError) as error:
        run_with_handler(
            httpx.MockTransport(handler),
            lambda api: api.get_own_posts(),
        )
    assert "secret-token" not in str(error.value)


def test_custom_base_url_is_used() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"id": "1"})

    run_with_handler(
        httpx.MockTransport(handler),
        lambda api: api.get_current_profile(),
        base_url="https://proxy.example.test/custom/",
    )
    assert requests[0].url.path == "/custom/me"
