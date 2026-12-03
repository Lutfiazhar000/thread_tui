# Performance benchmark

Run from the repository root in the project's installed development environment:

```shell
python scripts/benchmark.py
```

The script reports its environment and measures:

- Five cold subprocesses that import the package and construct `ThreadTuiApp` with default settings.
- Twenty local help-open/close navigation cycles using Textual's test driver.
- Twenty 4 KiB fixture pages inserted into the bounded cache, including elapsed time and traced Python-memory peak.

This benchmark has no Threads credentials and makes no network requests. Cold startup excludes terminal initialization and rendering; local navigation uses a test driver rather than a native terminal. Memory is Python `tracemalloc` data for the fixture operation, not total process RSS. The script does not claim a comparison against Threads web/mobile.

## Reference run

Reference run recorded on 2026-12-04:

| Field | Result |
|---|---|
| OS / CPU / RAM | Windows 11 (10.0.26200), AMD Ryzen 7 3700U, 5.9 GiB |
| Python / app version | Python 3.13.15 / 0.1.0 |
| Terminal emulator | Not reported (`TERM` and `TERM_PROGRAM` unset) |
| Cold import + app construction, median of 5 | 1,243 ms |
| Textual test-driver navigation, median of 20 | 413 ms per help-open/close cycle |
| Cache fixtures | 20 pages; 82,630 approximate cache bytes; 2.82 ms insertion; 87,136 current / 97,549 peak traced bytes |
| Idle CPU/network and native terminal resize | Manual checks pending |

The cold subprocess measurement is below the PRD's 2-second startup target as a proxy, but it excludes terminal initialization and rendering and does **not** establish end-to-end startup compliance. The 413 ms test-driver cycle includes asynchronous test-driver overhead and is not comparable to the PRD's 100 ms native cached-navigation target. Native terminal latency and five-minute idle CPU/network behavior remain unmeasured.

Targets are documented in the PRD. Interpret values as local reference measurements, not guaranteed performance on every Windows/Linux terminal.
