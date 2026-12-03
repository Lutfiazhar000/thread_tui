import asyncio

from thread_tui.app import ThreadTuiApp
from thread_tui.config.settings import Settings
from thread_tui.tui.screens.help import HelpScreen


def test_help_shortcut_opens_and_closes_modal() -> None:
    async def run_test() -> None:
        async with ThreadTuiApp(Settings()).run_test(size=(80, 24)) as pilot:
            await pilot.press("?")
            assert isinstance(pilot.app.screen, HelpScreen)
            await pilot.press("escape")
            assert not isinstance(pilot.app.screen, HelpScreen)

    asyncio.run(run_test())


def test_app_composes_at_narrow_terminal_size() -> None:
    async def run_test() -> None:
        async with ThreadTuiApp(Settings()).run_test(size=(24, 8)) as pilot:
            await pilot.pause()
            assert pilot.app.query_one("#navigation-items")
            assert pilot.app.query_one("#posts-state")
            post_list = pilot.app.query_one("#post-list")
            assert not post_list.display

    asyncio.run(run_test())


def test_app_handles_terminal_resizing() -> None:
    async def run_test() -> None:
        async with ThreadTuiApp(Settings()).run_test(size=(80, 24)) as pilot:
            await pilot.resize_terminal(24, 8)
            await pilot.pause()
            assert pilot.app.size.width == 24
            assert pilot.app.size.height == 8
            assert pilot.app.query_one("#navigation-items")

            await pilot.resize_terminal(100, 30)
            await pilot.pause()
            assert pilot.app.size.width == 100
            assert pilot.app.size.height == 30

    asyncio.run(run_test())


def test_ctrl_c_exits_cleanly() -> None:
    async def run_test() -> None:
        async with ThreadTuiApp(Settings()).run_test(size=(80, 24)) as pilot:
            await pilot.press("?")
            await pilot.press("ctrl+c")
            await pilot.pause()
            assert not pilot.app.is_running

    asyncio.run(run_test())


def test_unauthenticated_app_explains_login_requirement() -> None:
    async def run_test() -> None:
        async with ThreadTuiApp(Settings()).run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            state = pilot.app.query_one("#posts-state")
            assert "Not authenticated" in str(state.render())
            assert "thread-tui login" in str(state.render())
            status = pilot.app.query_one("#status-line")
            assert "no network requests" in str(status.render()).lower()

    asyncio.run(run_test())
