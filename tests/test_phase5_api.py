from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import httpx
import pytest

from thread_tui.api.errors import (
    AmbiguousWriteOutcomeError,
    MediaPublishCancelled,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from thread_tui.api.models import MediaAsset, PublishReceipt
from thread_tui.api.official_threads import (
    MEDIA_CONTAINER_POLL_SECONDS,
    OfficialThreadsApi,
)


def run_api(
    handler: Callable[[httpx.Request], httpx.Response],
    operation: Callable[[OfficialThreadsApi], Awaitable[object]],
    *,
    scopes: tuple[str, ...] = ("threads_basic",),
) -> tuple[object, list[httpx.Request], list[float]]:
    requests: list[httpx.Request] = []
    waits: list[float] = []

    async def no_wait(seconds: float) -> None:
        waits.append(seconds)

    def recording_handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    async def scenario() -> object:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(recording_handler),
        ) as client:
            api = OfficialThreadsApi(
                "private-token",
                requested_scopes=scopes,
                http_client=client,
                sleep=no_wait,
            )
            try:
                return await operation(api)
            finally:
                await api.aclose()

    return asyncio.run(scenario()), requests, waits


def test_keyword_search_uses_documented_parameters_and_pagination() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [{"id": "123", "username": "writer", "text": "search hit"}],
                "paging": {"cursors": {"after": "NEXT"}},
            },
        )

    page, requests, _ = run_api(
        handler,
        lambda api: api.search_posts(
            "  terminal apps ",
            search_type="RECENT",
            search_mode="TAG",
            media_type="IMAGE",
            after="PREVIOUS",
            limit=10,
        ),
        scopes=("threads_basic", "threads_keyword_search"),
    )

    assert page.items[0].post_id == "123"
    assert page.next_cursor == "NEXT"
    request = requests[0]
    assert request.url.path.endswith("/keyword_search")
    assert request.url.params["q"] == "terminal apps"
    assert request.url.params["search_type"] == "RECENT"
    assert request.url.params["search_mode"] == "TAG"
    assert request.url.params["media_type"] == "IMAGE"
    assert request.url.params["after"] == "PREVIOUS"
    assert request.url.params["limit"] == "10"
    assert "private-token" in request.url.params["access_token"]


def test_search_validation_and_scope_preflight_do_not_send_requests() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("Invalid or unauthorized search must not reach the API.")

    with pytest.raises(ValidationError, match="must not be empty"):
        run_api(handler, lambda api: api.search_posts("  "))
    with pytest.raises(ValidationError, match="Search type"):
        run_api(
            handler,
            lambda api: api.search_posts("term", search_type="TRENDING"),
            scopes=("threads_basic", "threads_keyword_search"),
        )
    with pytest.raises(PermissionDeniedError, match="threads_keyword_search"):
        run_api(handler, lambda api: api.search_posts("term"))


def test_public_profile_lookup_and_posts_use_exact_username_and_cursor() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/profile_lookup"):
            return httpx.Response(
                200,
                json={
                    "username": "meta",
                    "name": "Meta",
                    "biography": "Official profile",
                    "follower_count": 1234,
                    "is_verified": True,
                },
            )
        return httpx.Response(
            200,
            json={
                "data": [{"id": "456", "username": "meta", "text": "public post"}],
                "paging": {"cursors": {"after": "NEXT"}},
            },
        )

    async def operation(api: OfficialThreadsApi) -> tuple[object, object]:
        profile = await api.lookup_public_profile("@meta")
        posts = await api.get_public_profile_posts("meta", after="OLD", limit=7)
        return profile, posts

    (profile, posts), requests, _ = run_api(
        handler,
        operation,
        scopes=("threads_basic", "threads_profile_discovery"),
    )

    assert profile.username == "meta"
    assert profile.follower_count == 1234
    assert profile.is_verified is True
    assert posts.items[0].post_id == "456"
    assert requests[0].url.params["username"] == "meta"
    assert requests[1].url.path.endswith("/profile_posts")
    assert requests[1].url.params["username"] == "meta"
    assert requests[1].url.params["after"] == "OLD"
    assert requests[1].url.params["limit"] == "7"


def test_public_profile_rejects_non_exact_query_before_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("Invalid usernames must not reach the API.")

    with pytest.raises(ValidationError, match="exact Threads username"):
        run_api(
            handler,
            lambda api: api.lookup_public_profile("two users"),
            scopes=("threads_basic", "threads_profile_discovery"),
        )


def test_public_profile_lookup_surfaces_not_found_and_permission_errors() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.params["username"] == "missing":
            return httpx.Response(404, json={"error": {"message": "not found"}})
        return httpx.Response(403, json={"error": {"message": "permission denied"}})

    with pytest.raises(NotFoundError, match="did not find"):
        run_api(
            handler,
            lambda api: api.lookup_public_profile("missing"),
            scopes=("threads_basic", "threads_profile_discovery"),
        )
    with pytest.raises(PermissionDeniedError, match="threads_profile_discovery"):
        run_api(
            handler,
            lambda api: api.lookup_public_profile("restricted"),
            scopes=("threads_basic", "threads_profile_discovery"),
        )

    assert len(requests) == 2


def test_single_media_publish_polls_then_publishes_once() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/me/threads"):
            return httpx.Response(200, json={"id": "101"})
        if request.method == "GET" and request.url.path.endswith("/101"):
            return httpx.Response(200, json={"status": "FINISHED"})
        if request.method == "POST" and request.url.path.endswith("/me/threads_publish"):
            return httpx.Response(200, json={"id": "900"})
        return httpx.Response(404)

    receipt, requests, waits = run_api(
        handler,
        lambda api: api.publish_media_post(
            "Caption",
            (MediaAsset("IMAGE", "https://cdn.example.test/photo.jpg"),),
        ),
        scopes=("threads_basic", "threads_content_publish"),
    )

    assert receipt == PublishReceipt(media_id="900")
    assert [request.method for request in requests] == ["POST", "GET", "POST"]
    assert requests[0].url.path.endswith("/me/threads")
    assert "image_url=https%3A%2F%2Fcdn.example.test%2Fphoto.jpg" in requests[0].read().decode()
    assert "text=Caption" in requests[0].read().decode()
    assert requests[1].url.params["fields"] == "status,error_message"
    assert requests[2].url.path.endswith("/me/threads_publish")
    assert waits == []


def test_carousel_media_publish_builds_children_before_parent() -> None:
    child_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal child_count
        if request.method == "POST" and request.url.path.endswith("/me/threads"):
            child_count += 1
            return httpx.Response(200, json={"id": str(100 + child_count)})
        if request.method == "GET":
            return httpx.Response(200, json={"status": "FINISHED"})
        if request.method == "POST" and request.url.path.endswith("/me/threads_publish"):
            return httpx.Response(200, json={"id": "903"})
        return httpx.Response(404)

    receipt, requests, _ = run_api(
        handler,
        lambda api: api.publish_media_post(
            "A carousel",
            (
                MediaAsset("IMAGE", "https://cdn.example.test/1.jpg"),
                MediaAsset("VIDEO", "https://cdn.example.test/2.mp4"),
            ),
        ),
        scopes=("threads_basic", "threads_content_publish"),
    )

    assert receipt == PublishReceipt(media_id="903")
    assert [request.method for request in requests] == [
        "POST",
        "GET",
        "POST",
        "GET",
        "POST",
        "GET",
        "POST",
    ]
    assert "is_carousel_item=true" in requests[0].read().decode()
    assert "is_carousel_item=true" in requests[2].read().decode()
    assert "media_type=CAROUSEL" in requests[4].read().decode()
    assert "children=101%2C102" in requests[4].read().decode()
    assert "text=A+carousel" in requests[4].read().decode()


def test_media_processing_uses_bounded_documented_polling() -> None:
    statuses = iter(("IN_PROGRESS", "FINISHED"))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/me/threads"):
            return httpx.Response(200, json={"id": "101"})
        if request.method == "GET" and request.url.path.endswith("/101"):
            return httpx.Response(200, json={"status": next(statuses)})
        if request.method == "POST" and request.url.path.endswith("/me/threads_publish"):
            return httpx.Response(200, json={"id": "900"})
        return httpx.Response(404)

    _, _, waits = run_api(
        handler,
        lambda api: api.publish_media_post(
            "",
            (MediaAsset("VIDEO", "https://cdn.example.test/clip.mp4"),),
        ),
        scopes=("threads_basic", "threads_content_publish"),
    )

    assert waits == [MEDIA_CONTAINER_POLL_SECONDS]


def test_media_processing_timeout_never_publishes() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST" and request.url.path.endswith("/me/threads"):
            return httpx.Response(200, json={"id": "101"})
        if request.method == "GET":
            return httpx.Response(200, json={"status": "IN_PROGRESS"})
        return httpx.Response(404)

    with pytest.raises(ValidationError, match="did not finish within five minutes"):
        run_api(
            handler,
            lambda api: api.publish_media_post(
                "",
                (MediaAsset("VIDEO", "https://cdn.example.test/clip.mp4"),),
            ),
            scopes=("threads_basic", "threads_content_publish"),
        )

    assert len([request for request in requests if request.method == "GET"]) == 5
    assert not any(request.url.path.endswith("/me/threads_publish") for request in requests)


def test_media_processing_error_never_publishes() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST" and request.url.path.endswith("/me/threads"):
            return httpx.Response(200, json={"id": "101"})
        if request.method == "GET":
            return httpx.Response(
                200,
                json={"status": "ERROR", "error_message": "private provider detail"},
            )
        return httpx.Response(404)

    with pytest.raises(ValidationError, match="could not process the media container") as error:
        run_api(
            handler,
            lambda api: api.publish_media_post(
                "",
                (MediaAsset("VIDEO", "https://cdn.example.test/clip.mp4"),),
            ),
            scopes=("threads_basic", "threads_content_publish"),
        )

    assert "private provider detail" not in str(error.value)
    assert not any(request.url.path.endswith("/me/threads_publish") for request in requests)


def test_ambiguous_media_publish_is_never_retried() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST" and request.url.path.endswith("/me/threads"):
            return httpx.Response(200, json={"id": "101"})
        if request.method == "GET":
            return httpx.Response(200, json={"status": "FINISHED"})
        if request.url.path.endswith("/me/threads_publish"):
            raise httpx.ReadTimeout("timed out")
        return httpx.Response(404)

    with pytest.raises(AmbiguousWriteOutcomeError, match="Check your profile"):
        run_api(
            handler,
            lambda api: api.publish_media_post(
                "",
                (MediaAsset("IMAGE", "https://cdn.example.test/photo.jpg"),),
            ),
            scopes=("threads_basic", "threads_content_publish"),
        )

    assert sum(request.url.path.endswith("/me/threads_publish") for request in requests) == 1


def test_cancelled_media_processing_never_publishes() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"id": "101"})
        return httpx.Response(200, json={"status": "IN_PROGRESS"})

    async def operation(api: OfficialThreadsApi) -> object:
        cancellation = asyncio.Event()
        cancellation.set()
        return await api.publish_media_post(
            "",
            (MediaAsset("VIDEO", "https://cdn.example.test/clip.mp4"),),
            cancel_event=cancellation,
        )

    with pytest.raises(MediaPublishCancelled):
        run_api(
            handler,
            operation,
            scopes=("threads_basic", "threads_content_publish"),
        )
    assert len(requests) == 1
    assert not any(request.url.path.endswith("/me/threads_publish") for request in requests)


def test_local_media_paths_and_oversized_carousels_are_rejected() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("Invalid media must not reach the API.")

    with pytest.raises(ValidationError, match="local file uploads"):
        run_api(
            handler,
            lambda api: api.publish_media_post(
                "",
                (MediaAsset("IMAGE", "C:\\media\\photo.jpg"),),
            ),
            scopes=("threads_basic", "threads_content_publish"),
        )
    with pytest.raises(ValidationError, match="more than 20"):
        run_api(
            handler,
            lambda api: api.publish_media_post(
                "",
                tuple(
                    MediaAsset("IMAGE", f"https://cdn.example.test/{index}.jpg")
                    for index in range(21)
                ),
            ),
            scopes=("threads_basic", "threads_content_publish"),
        )


def test_insights_include_only_metrics_returned_by_api() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "name": "likes",
                        "period": "lifetime",
                        "total_value": {"value": 8},
                    },
                    {
                        "name": "views",
                        "period": "day",
                        "values": [{"value": 12, "end_time": "2026-12-01T08:00:00+0000"}],
                    },
                ]
            },
        )

    insights, requests, _ = run_api(
        handler,
        lambda api: api.get_media_insights("123"),
        scopes=("threads_basic", "threads_manage_insights"),
    )

    assert [(item.name, item.values[0].value) for item in insights] == [
        ("likes", 8),
        ("views", 12),
    ]
    assert insights[1].values[0].end_time is not None
    assert requests[0].url.params["metric"] == "likes,replies,reposts,quotes"


def test_reply_moderation_uses_documented_actions_and_fields() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "201",
                            "text": "Waiting for approval",
                            "reply_approval_status": "pending",
                        }
                    ],
                    "paging": {"cursors": {"after": "MORE"}},
                },
            )
        return httpx.Response(200, json={"success": True})

    async def operation(api: OfficialThreadsApi) -> tuple[object, object, object]:
        pending = await api.get_pending_replies("100", limit=5)
        hidden = await api.set_reply_hidden("201", hidden=True)
        approved = await api.moderate_pending_reply("201", approve=True)
        return pending, hidden, approved

    (pending, hidden, approved), requests, _ = run_api(
        handler,
        operation,
        scopes=("threads_basic", "threads_manage_replies"),
    )

    assert pending.items[0].reply_approval_status == "pending"
    assert pending.next_cursor == "MORE"
    assert hidden.success is True
    assert approved.success is True
    assert requests[0].url.path.endswith("/100/pending_replies")
    assert requests[0].url.params["reverse"] == "true"
    assert "reply_approval_status" in requests[0].url.params["fields"]
    assert requests[1].url.path.endswith("/201/manage_reply")
    assert requests[1].read().decode().startswith("hide=true&")
    assert requests[2].url.path.endswith("/201/manage_pending_reply")
    assert requests[2].read().decode().startswith("approve=true&")


def test_moderation_requires_permission_before_network_activity() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("Moderation must fail before HTTP without its scope.")

    with pytest.raises(PermissionDeniedError, match="threads_manage_replies"):
        run_api(handler, lambda api: api.set_reply_hidden("201", hidden=True))
