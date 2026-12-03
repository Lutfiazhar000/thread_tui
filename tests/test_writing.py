import asyncio
from collections.abc import Awaitable, Callable

import httpx
import pytest

from thread_tui.api.errors import (
    AmbiguousWriteOutcomeError,
    NetworkError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    ValidationError,
)
from thread_tui.api.models import DeleteReceipt, PublishReceipt, RepostReceipt
from thread_tui.api.official_threads import (
    TEXT_CONTAINER_PROCESSING_SECONDS,
    OfficialThreadsApi,
)
from thread_tui.api.validation import (
    MAX_TEXT_POST_UTF8_BYTES,
    text_post_size,
    validate_text_post,
)


def run_write(
    handler: Callable[[httpx.Request], httpx.Response],
    operation: Callable[[OfficialThreadsApi], Awaitable[object]],
    *,
    requested_scopes: tuple[str, ...] = ("threads_basic", "threads_content_publish"),
) -> tuple[object, list[httpx.Request], list[float]]:
    requests: list[httpx.Request] = []
    waits: list[float] = []

    async def no_wait(seconds: float) -> None:
        waits.append(seconds)

    async def scenario() -> object:
        def recording_handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return handler(request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(recording_handler)) as client:
            api = OfficialThreadsApi(
                "private-token",
                requested_scopes=requested_scopes,
                http_client=client,
                sleep=no_wait,
            )
            try:
                return await operation(api)
            finally:
                await api.aclose()

    result = asyncio.run(scenario())
    return result, requests, waits


def test_text_post_is_validated_by_utf8_bytes() -> None:
    text = "🙂" * (MAX_TEXT_POST_UTF8_BYTES // 4)

    assert text_post_size(text) == MAX_TEXT_POST_UTF8_BYTES
    assert validate_text_post(text) == MAX_TEXT_POST_UTF8_BYTES
    with pytest.raises(ValidationError, match="500-byte"):
        validate_text_post(f"{text}a")
    with pytest.raises(ValidationError, match="must not be empty"):
        validate_text_post(" \n\t ")


def test_adapter_advertises_verified_write_capabilities() -> None:
    async def scenario() -> None:
        async with OfficialThreadsApi("private-token") as api:
            assert api.capabilities["text_publish"].required_scopes == (
                "threads_basic",
                "threads_content_publish",
            )
            assert api.capabilities["create_reply"].required_scopes == (
                "threads_basic",
                "threads_content_publish",
                "threads_manage_replies",
            )
            assert api.capabilities["repost"].required_scopes == (
                "threads_basic",
                "threads_content_publish",
            )
            assert api.capabilities["delete_post"].required_scopes == (
                "threads_basic",
                "threads_delete",
            )

    asyncio.run(scenario())


def test_text_post_creates_then_publishes_container() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/me/threads"):
            return httpx.Response(200, json={"id": "123"})
        if request.url.path.endswith("/me/threads_publish"):
            return httpx.Response(200, json={"id": "456"})
        return httpx.Response(404)

    receipt, requests, waits = run_write(
        handler,
        lambda api: api.publish_text_post("Hello, Threads!"),
    )

    assert receipt == PublishReceipt(media_id="456")
    assert [request.method for request in requests] == ["POST", "POST"]
    assert requests[0].url.path.endswith("/me/threads")
    assert requests[0].read().decode() == (
        "media_type=TEXT&text=Hello%2C+Threads%21&access_token=private-token"
    )
    assert requests[1].url.path.endswith("/me/threads_publish")
    assert requests[1].read().decode() == "creation_id=123&access_token=private-token"
    assert all("private-token" not in request.url.query.decode() for request in requests)
    assert waits == [TEXT_CONTAINER_PROCESSING_SECONDS]


def test_reply_uses_documented_target_id_and_permissions() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/me/threads"):
            return httpx.Response(200, json={"id": "789"})
        return httpx.Response(200, json={"id": "987"})

    receipt, requests, waits = run_write(
        handler,
        lambda api: api.create_reply("A reply", "123"),
        requested_scopes=(
            "threads_basic",
            "threads_content_publish",
            "threads_manage_replies",
        ),
    )

    assert receipt == PublishReceipt(media_id="987")
    assert "reply_to_id=123" in requests[0].read().decode()
    assert requests[1].url.path.endswith("/me/threads_publish")
    assert waits == [TEXT_CONTAINER_PROCESSING_SECONDS]


def test_repost_uses_documented_endpoint_and_confirms_repost_id() -> None:
    receipt, requests, waits = run_write(
        lambda _: httpx.Response(200, json={"id": "456"}),
        lambda api: api.repost_post("123"),
    )

    assert receipt == RepostReceipt(repost_id="456")
    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url.path.endswith("/123/repost")
    assert requests[0].read().decode() == "access_token=private-token"
    assert requests[0].url.query == b""
    assert waits == []


def test_repost_requires_publish_scope_before_network_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("A repost request must not be sent without required scopes.")

    with pytest.raises(PermissionDeniedError, match="threads_content_publish"):
        run_write(
            handler,
            lambda api: api.repost_post("123"),
            requested_scopes=("threads_basic",),
        )


def test_repost_permission_denial_is_reported() -> None:
    with pytest.raises(PermissionDeniedError, match="threads_content_publish"):
        run_write(
            lambda _: httpx.Response(403, json={"error": {"code": 200}}),
            lambda api: api.repost_post("123"),
        )


def test_invalid_repost_target_is_rejected_before_network_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("An invalid repost target must not be sent.")

    with pytest.raises(ValidationError, match="media ID"):
        run_write(
            handler,
            lambda api: api.repost_post("../me"),
        )


def test_repost_rate_limit_is_reported_without_success() -> None:
    with pytest.raises(RateLimitedError):
        run_write(
            lambda _: httpx.Response(429, headers={"Retry-After": "30"}, json={}),
            lambda api: api.repost_post("123"),
        )


def test_repost_server_error_is_ambiguous_and_not_retried() -> None:
    request_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(500, json={})

    with pytest.raises(AmbiguousWriteOutcomeError, match="Reposts tab") as error:
        run_write(handler, lambda api: api.repost_post("123"))

    assert request_count == 1
    assert "reposted the post" in str(error.value)


def test_repost_missing_id_is_ambiguous() -> None:
    with pytest.raises(AmbiguousWriteOutcomeError, match="did not confirm its ID"):
        run_write(
            lambda _: httpx.Response(200, json={"status": "ok"}),
            lambda api: api.repost_post("123"),
        )


def test_delete_uses_documented_endpoint_and_confirms_matching_deleted_id() -> None:
    receipt, requests, waits = run_write(
        lambda _: httpx.Response(200, json={"success": True, "deleted_id": "123"}),
        lambda api: api.delete_post("123"),
        requested_scopes=("threads_basic", "threads_delete"),
    )

    assert receipt == DeleteReceipt(deleted_id="123")
    assert len(requests) == 1
    assert requests[0].method == "DELETE"
    assert requests[0].url.path.endswith("/123")
    assert requests[0].url.params["access_token"] == "private-token"
    assert requests[0].read() == b""
    assert waits == []


def test_delete_requires_scope_before_network_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("A delete request must not be sent without required scopes.")

    with pytest.raises(PermissionDeniedError, match="threads_delete"):
        run_write(
            handler,
            lambda api: api.delete_post("123"),
            requested_scopes=("threads_basic",),
        )


def test_invalid_delete_target_is_rejected_before_network_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("An invalid delete target must not be sent.")

    with pytest.raises(ValidationError, match="media ID"):
        run_write(
            handler,
            lambda api: api.delete_post("../me"),
            requested_scopes=("threads_basic", "threads_delete"),
        )


def test_delete_permission_denial_and_not_found_are_reported() -> None:
    with pytest.raises(PermissionDeniedError, match="threads_delete"):
        run_write(
            lambda _: httpx.Response(403, json={"error": {"code": 200}}),
            lambda api: api.delete_post("123"),
            requested_scopes=("threads_basic", "threads_delete"),
        )

    with pytest.raises(NotFoundError, match="did not find"):
        run_write(
            lambda _: httpx.Response(404, json={}),
            lambda api: api.delete_post("123"),
            requested_scopes=("threads_basic", "threads_delete"),
        )


def test_delete_rate_limit_is_reported() -> None:
    with pytest.raises(RateLimitedError):
        run_write(
            lambda _: httpx.Response(429, json={}),
            lambda api: api.delete_post("123"),
            requested_scopes=("threads_basic", "threads_delete"),
        )


def test_delete_false_success_is_reported_as_failure() -> None:
    with pytest.raises(ValidationError, match="did not delete"):
        run_write(
            lambda _: httpx.Response(200, json={"success": False, "deleted_id": "123"}),
            lambda api: api.delete_post("123"),
            requested_scopes=("threads_basic", "threads_delete"),
        )


@pytest.mark.parametrize(
    "response",
    [
        {"success": True},
        {"success": True, "deleted_id": "999"},
        {"deleted_id": "123"},
    ],
)
def test_delete_unconfirmed_success_is_ambiguous(response: dict[str, object]) -> None:
    with pytest.raises(AmbiguousWriteOutcomeError, match="Refresh My Threads"):
        run_write(
            lambda _: httpx.Response(200, json=response),
            lambda api: api.delete_post("123"),
            requested_scopes=("threads_basic", "threads_delete"),
        )


def test_delete_timeout_is_ambiguous_and_never_retried() -> None:
    request_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        raise httpx.ReadTimeout("private-token")

    with pytest.raises(AmbiguousWriteOutcomeError, match="Refresh My Threads") as error:
        run_write(
            handler,
            lambda api: api.delete_post("123"),
            requested_scopes=("threads_basic", "threads_delete"),
        )

    assert request_count == 1
    assert "private-token" not in str(error.value)


def test_delete_server_error_is_ambiguous_and_never_retried() -> None:
    request_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(500, json={})

    with pytest.raises(AmbiguousWriteOutcomeError):
        run_write(
            handler,
            lambda api: api.delete_post("123"),
            requested_scopes=("threads_basic", "threads_delete"),
        )

    assert request_count == 1


def test_missing_permissions_fail_before_any_write_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("A write request must not be sent without required scopes.")

    with pytest.raises(PermissionDeniedError, match="threads_content_publish"):
        run_write(
            handler,
            lambda api: api.publish_text_post("Hello"),
            requested_scopes=("threads_basic",),
        )

    with pytest.raises(PermissionDeniedError, match="threads_manage_replies"):
        run_write(
            handler,
            lambda api: api.create_reply("Hello", "123"),
            requested_scopes=("threads_basic", "threads_content_publish"),
        )


def test_invalid_reply_target_is_rejected_before_network_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("An invalid reply target must not be sent.")

    with pytest.raises(ValidationError, match="media ID"):
        run_write(
            handler,
            lambda api: api.create_reply("Hello", "../me"),
            requested_scopes=(
                "threads_basic",
                "threads_content_publish",
                "threads_manage_replies",
            ),
        )


def test_publish_timeout_is_ambiguous_and_never_retried() -> None:
    request_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        if request_count == 1:
            return httpx.Response(200, json={"id": "123"})
        raise httpx.ReadTimeout("access_token=private-token")

    with pytest.raises(AmbiguousWriteOutcomeError, match="before retrying") as error:
        run_write(
            handler,
            lambda api: api.publish_text_post("Hello"),
        )

    assert request_count == 2
    assert "private-token" not in str(error.value)


def test_publish_server_error_is_not_reported_as_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/me/threads"):
            return httpx.Response(200, json={"id": "123"})
        return httpx.Response(500, json={"error": {"message": "private-token"}})

    with pytest.raises(AmbiguousWriteOutcomeError):
        run_write(
            handler,
            lambda api: api.publish_text_post("Hello"),
        )


def test_missing_publish_id_is_ambiguous() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/me/threads"):
            return httpx.Response(200, json={"id": "123"})
        return httpx.Response(200, json={"status": "published"})

    with pytest.raises(AmbiguousWriteOutcomeError, match="did not confirm its ID"):
        run_write(
            handler,
            lambda api: api.publish_text_post("Hello"),
        )


def test_container_network_failure_is_not_reported_as_published() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("private-token")

    with pytest.raises(NetworkError, match="network error"):
        run_write(
            handler,
            lambda api: api.publish_text_post("Hello"),
        )
