# thread_tui

A keyboard-first Threads terminal client for Windows and Linux. This repository is currently at **Phase 1: project foundation**. The app provides a responsive TUI shell; Threads authentication and network features are not implemented yet.

The project will use Meta's officially supported Threads API only. Features will be added after their endpoints, permissions, and behavior have been verified against current official documentation.

## Requirements

- Python 3.11 or newer
- Windows 10/11 or Linux

Python 3.13.15 is the currently verified development interpreter.

## Install for development

Create and activate a virtual environment:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
```

```bash
python3.13 -m venv .venv
source .venv/bin/activate
```

Install the pinned dependencies and the local package:

```shell
python -m pip install -r requirements.lock
python -m pip install --no-deps --no-build-isolation -e .
```

## Run

```shell
thread-tui
```

Or, without installing the command entry point:

```shell
python -m thread_tui
```

Press `?` to open help and `q` to quit. The current shell makes no network requests and does not claim that Threads features are available.

## Configuration

The app loads optional TOML settings from the platform's user configuration directory:

- Windows: `%APPDATA%\thread_tui\config.toml`
- Linux: `$XDG_CONFIG_HOME/thread_tui/config.toml` (defaults to `~/.config/thread_tui/config.toml`)

An alternate file can be selected with `--config PATH` or `THREAD_TUI_CONFIG`. Environment overrides are available for non-secret settings:

```toml
page_size = 20
cache_ttl_seconds = 300
```

Supported environment variables:

- `THREAD_TUI_PAGE_SIZE` — integer from 1 to 100
- `THREAD_TUI_CACHE_TTL_SECONDS` — integer from 0 to 86400; zero disables caching

Secrets do not belong in this configuration file.

## Checks

```shell
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

## Current limitations

- No Threads login, API client, feed, publishing, or profile features yet.
- API-dependent capabilities will remain unavailable until verified and implemented in a later PRD phase.
- Cross-platform CI is configured for Windows and Linux; local development so far has been verified on Windows with Python 3.13.15.
