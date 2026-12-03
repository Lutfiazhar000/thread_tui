from __future__ import annotations

import asyncio
import json
import os
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc
from typing import Any

from thread_tui import __version__
from thread_tui.app import ThreadTuiApp
from thread_tui.config.settings import Settings
from thread_tui.services.cache import BoundedTTLCache

COLD_START_RUNS = 5
NAVIGATION_RUNS = 20
FIXTURE_PAGE_COUNT = 20
FIXTURE_PAGE_BYTES = 4096


def measure_cold_start() -> list[float]:
    source = (
        "from thread_tui.app import ThreadTuiApp; "
        "from thread_tui.config.settings import Settings; "
        "ThreadTuiApp(Settings())"
    )
    results: list[float] = []
    for _ in range(COLD_START_RUNS):
        started = time.perf_counter()
        subprocess.run(
            [sys.executable, "-c", source],
            check=True,
            capture_output=True,
            text=True,
        )
        results.append((time.perf_counter() - started) * 1000)
    return results


async def measure_navigation() -> list[float]:
    results: list[float] = []
    async with ThreadTuiApp(Settings()).run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        for _ in range(NAVIGATION_RUNS):
            started = time.perf_counter()
            await pilot.press("?")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            results.append((time.perf_counter() - started) * 1000)
    return results


def measure_cache_fixtures() -> dict[str, int | float]:
    cache: BoundedTTLCache[tuple[str, ...], dict[str, Any]] = BoundedTTLCache(
        ttl_seconds=300,
        max_entries=128,
        max_bytes=1_000_000,
    )
    tracemalloc.start()
    started = time.perf_counter()
    for index in range(FIXTURE_PAGE_COUNT):
        page = {"posts": [{"text": f"fixture-{index}-" + ("x" * FIXTURE_PAGE_BYTES)}]}
        cache.put(("posts", str(index)), page)
    elapsed_ms = (time.perf_counter() - started) * 1000
    current_bytes, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    if cache.entry_count != FIXTURE_PAGE_COUNT or cache.byte_size > 1_000_000:
        raise RuntimeError("The bounded cache did not retain the expected fixture pages.")
    return {
        "fixture_pages": cache.entry_count,
        "cache_bytes": cache.byte_size,
        "fixture_page_target_bytes": FIXTURE_PAGE_BYTES,
        "insert_elapsed_ms": round(elapsed_ms, 3),
        "tracemalloc_current_bytes": current_bytes,
        "tracemalloc_peak_bytes": peak_bytes,
    }


def median(values: list[float]) -> float:
    return round(statistics.median(values), 3)


async def main() -> None:
    cold_start_ms = measure_cold_start()
    navigation_ms = await measure_navigation()
    report = {
        "app_version": __version__,
        "python_version": platform.python_version(),
        "operating_system": platform.platform(),
        "cpu_count": os.cpu_count(),
        "terminal": {
            "term": os.environ.get("TERM"),
            "term_program": os.environ.get("TERM_PROGRAM"),
        },
        "cold_import_and_app_construction_ms": {
            "runs": len(cold_start_ms),
            "median": median(cold_start_ms),
            "samples": [round(value, 3) for value in cold_start_ms],
        },
        "test_driver_navigation_ms": {
            "runs": len(navigation_ms),
            "median": median(navigation_ms),
            "samples": [round(value, 3) for value in navigation_ms],
        },
        "cache_fixture": measure_cache_fixtures(),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
