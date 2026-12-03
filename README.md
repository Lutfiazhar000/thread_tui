# thread_tui

A keyboard-first Threads terminal client for Windows and Linux. The project foundation and **Phase 2: API contract and authentication** are implemented. The app has an OAuth foundation and securely stores credentials, but does not yet provide a Threads content feed or other content operations.

The project will use Meta's officially supported Threads API only. Features will be added after their endpoints, permissions, and behavior have been verified against current official documentation.
See the [API capability matrix](docs/api-capability-matrix.md) for verified endpoints and current implementation status, and [security notes](docs/security.md) before configuring OAuth.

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

Secrets do not belong in this configuration file. OAuth setup for local development uses these environment variables:

- `THREAD_TUI_CLIENT_ID` — Threads app ID.
- `THREAD_TUI_CLIENT_SECRET` — developer-owned app secret for the short-lived authorization-code exchange. Never commit or bundle it.
- `THREAD_TUI_REDIRECT_URI` — exact redirect URI registered with Meta.
- `THREAD_TUI_SCOPES` — optional comma-separated scopes; defaults to `threads_basic`.

The OAuth foundation can construct authorization URLs, validate callback state, exchange the authorization code, and persist the token in a supported OS credential store. It is not wired into the TUI yet. Long-lived token exchange is not implemented because Meta documents it as a server-side operation. See [security notes](docs/security.md) for supported credential stores and setup limits.

## Checks

```shell
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

## Current limitations

- No connected login flow in the TUI and no content API client, feed, publishing, or profile features yet.
- The authentication foundation is tested with mocked requests; real Meta app credentials and callback configuration are required for an actual OAuth flow.
- Verified API operations remain unavailable until their implementations are completed in later PRD phases.
- Cross-platform CI is configured for Windows and Linux; local development so far has been verified on Windows with Python 3.13.15.
