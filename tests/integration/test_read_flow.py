import asyncio
from typing import Any

import httpx

from thread_tui.api.official_threads import OfficialThreadsApi
from thread_tui.app import ThreadTuiApp
from thread_tui.config.settings import Settings
from thread_tui.services.timeline import TimelineService
from thread_tui.tui.screens.post_detail import PostDetailScreen
from thread_tui.tui.widgets import PostListView


def handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/v1.0/me":
        return httpx.Response(
            200,
            json={
                "id": "1",
                "username": "user",
                "name": "Test User",
                "threads_biography": "Bio",
            },
        )
    if path == "/v1.0/me/threads":
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "111",
                        "text": "First post",
                        "username": "user",
                        "timestamp": "2026-12-03T10:00:00+0000",
                    },
                    {
                        "id": "222",
                        "text": "Second post",
                        "username": "user",
                        "timestamp": "2026-12-03T09:00:00+0000",
                    },
                ]
            },
        )
    if path == "/v1.0/111":
        return httpx.Response(
            200,
            json={
                "id": "111",
                "text": "First post",
                "username": "user",
                "timestamp": "2026-12-03T10:00:00+0000",
                "permalink": "https://www.threads.com/@user/post/abc",
            },
        )
    if path == "/v1.0/111/replies":
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "444",
                        "text": "A reply",
                        "username": "other",
                        "timestamp": "2026-12-03T10:05:00+0000",
                        "is_reply": True,
                        "replied_to": {"id": "111"},
                    }
                ]
            },
        )
    return httpx.Response(404, json={"error": {"code": 803}})


def test_mocked_read_flow_renders_posts_and_replies() -> None:
    async def runner() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = OfficialThreadsApi("test-token", http_client=client)
            service = TimelineService(
                adapter,
                Settings(cache_ttl_seconds=300, page_size=20),
            )
            app = ThreadTuiApp(Settings(), service=service)
            async with app.run_test(size=(90, 26)) as pilot:
                await app.workers.wait_for_complete()
                await pilot.pause()
                post_list = app.query_one("#post-list", PostListView)
                assert len(post_list.children) == 2
                assert "2 posts" in str(app.query_one("#status-line").render())

                await pilot.press("enter")
                await app.workers.wait_for_complete()
                await pilot.pause()
                detail = app.screen
                assert isinstance(detail, PostDetailScreen)
                assert len(detail.query_one("#reply-list", PostListView).children) == 1
                assert "1 reply" in str(detail.query_one("#replies-status").render())

    asyncio.run(runner())


def test_mocked_profile_flow() -> None:
    async def runner() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = OfficialThreadsApi("test-token", http_client=client)
            service = TimelineService(adapter, Settings(cache_ttl_seconds=300))
            app = ThreadTuiApp(Settings(), service=service)
            async with app.run_test(size=(90, 26)) as pilot:
                await app.workers.wait_for_complete()
                await pilot.press("p")
                await app.workers.wait_for_complete()
                await pilot.pause()
                body: Any = pilot.app.screen.query_one("#profile-body").render()
                assert "@user" in str(body)

    asyncio.run(runner())
