import asyncio

from thread_tui.app import HelpScreen, ThreadTuiApp
from thread_tui.config.settings import Settings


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
            assert pilot.app.query_one("#connection-status")

    asyncio.run(run_test())
