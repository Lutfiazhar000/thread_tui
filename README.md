# thread_tui

A keyboard-first Threads terminal client for Windows and Linux. The project foundation, **Phase 2: API contract and authentication**, **Phase 3: read-only experience**, **Phase 4: text publishing and replies**, and the first two **Phase 5 capabilities: reposting and deleting own posts** are implemented.

The current release can authorize an account, show the authenticated profile, list the account's own posts with pagination, open a post, read top-level replies, publish text posts, reply to the authenticated user's own top-level posts, repost API-accessible posts by numeric media ID, and delete eligible posts from the authenticated user's own timeline. It does not publish media, reply to arbitrary public posts, search, or download media. Every feature will be added only after its endpoint, permissions, and behavior are verified against Meta's official documentation.

See the [API capability matrix](docs/api-capability-matrix.md) for verified endpoints and current implementation status, the [architecture notes](docs/architecture.md) for the layer boundaries, and [security notes](docs/security.md) before configuring OAuth.

## Requirements

- Python 3.11 or newer
- Windows 10/11 or Linux
- A Meta developer app with the Threads use case and a registered redirect URI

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

## Authorize an account

Set the local OAuth configuration:

```shell
THREAD_TUI_CLIENT_ID=<numeric app ID>
THREAD_TUI_CLIENT_SECRET=<app secret>
THREAD_TUI_REDIRECT_URI=https://example.com/oauth/callback
```

Then run:

```shell
thread-tui login
```

The command prints an authorization URL, opens it in the default browser when possible, and asks you to paste the complete callback URL. Input is hidden. Only the requested permissions are shown and requested: `threads_basic` by default. To enable publishing and replies, request the additional verified permissions, then authorize again:

```shell
THREAD_TUI_SCOPES=threads_basic,threads_read_replies,threads_content_publish,threads_manage_replies
```

To enable deleting your own posts, add `threads_delete` to the requested scopes and run `thread-tui login` again.

The access token is stored in the OS credential store. The non-secret active user ID is stored in the platform configuration directory (`account.json`). Set `THREAD_TUI_USER_ID` to select a stored account explicitly.

Meta's short-lived token exchange returns a token valid for about one hour. The documented long-lived exchange requires the app secret and is described by Meta as a server-side operation, so this desktop client does not implement it. Run `thread-tui login` again when the token expires.

## Run

```shell
thread-tui
```

Or, without installing the command entry point:

```shell
python -m thread_tui
```

Without a saved account, the app explains that `thread-tui login` is required and makes no network requests.

### Keyboard shortcuts

| Key | Action |
|---|---|
| `j` / `k` or arrows | Move selection |
| `Enter` | Open the selected post or reply |
| `Esc` | Back / close help |
| `r` | Refresh the current view |
| `n` | Load the next page of posts or replies |
| `c` | Compose a text post |
| `a` | Reply to your own top-level post |
| `d` | Delete your own post from its detail view |
| `Shift+R` | Repost a post by numeric media ID |
| `p` | Open your profile |
| `h` | Return to My Threads |
| `?` | Open keyboard help |
| `q` | Quit from the main view |
| `Tab` | Move focus between the navigation and content |

## Configuration

The app loads optional TOML settings from the platform's user configuration directory:

- Windows: `%APPDATA%\thread_tui\config.toml`
- Linux: `$XDG_CONFIG_HOME/thread_tui/config.toml` (defaults to `~/.config/thread_tui/config.toml`)

An alternate file can be selected with `--config PATH` or `THREAD_TUI_CONFIG`. Example:

```toml
page_size = 20
cache_ttl_seconds = 300
api_base_url = "https://graph.threads.com/v1.0"
```

Supported environment variables:

- `THREAD_TUI_PAGE_SIZE` — integer from 1 to 100
- `THREAD_TUI_CACHE_TTL_SECONDS` — integer from 0 to 86400; zero disables read caching
- `THREAD_TUI_API_BASE_URL` — HTTPS API base URL without credentials, query, or fragment
- `THREAD_TUI_USER_ID` — select a stored account instead of the active-account file

OAuth environment variables:

- `THREAD_TUI_CLIENT_ID` — Threads app ID.
- `THREAD_TUI_CLIENT_SECRET` — developer-owned app secret for the short-lived authorization-code exchange. Never commit or bundle it.
- `THREAD_TUI_REDIRECT_URI` — exact redirect URI registered with Meta.
- `THREAD_TUI_SCOPES` — optional comma-separated scopes; defaults to `threads_basic`.

Secrets do not belong in the TOML file. See [security notes](docs/security.md) for supported credential stores and setup limits.

## Read and write behavior

- Posts and replies use API-provided cursors; the client never invents cursors.
- Lists request only documented fields and never download media files.
- Reads are cached with a TTL, entry limit, and approximate byte limit. Cached and stale data are labelled in the status line.
- Network, authentication, permission, rate-limit, malformed-response, and server errors are shown as distinct states.
- Replies are requested through the documented top-level replies endpoint. A missing `threads_read_replies` permission is reported explicitly.
- The composer validates the Threads text limit and requires a preview followed by a separate confirmation before publishing.
- Text posts and replies use Meta's two-step container/publish flow. The UI indicates the processing wait; a lost final response is reported as unknown and is never retried automatically.
- Reply actions are limited to the authenticated user's own top-level posts. The app preflights the scopes requested during login and reports when reauthorization is needed.
- Delete is offered only for non-repost posts selected from the authenticated user's own timeline. It requires `threads_delete` and a destructive confirmation; Meta limits deletes to 100 per account per day.
- If a delete request has an ambiguous result, the UI disables retry until the user refreshes My Threads to verify whether the post remains.
- Reposting requires `threads_content_publish`. Enter a numeric media ID, review the live API result, and confirm before the single repost request. Only posts accessible to the app can be reposted; this app has no undo action.
- If a repost request times out, returns a server error, or lacks a confirmed repost ID, the outcome is shown as unknown. Check your Threads profile's Reposts tab before retrying.
- A confirmed post, reply, or repost clears the read cache; check the app for the result rather than treating an unconfirmed request as successful.
- Remote post text, usernames, topics, and URLs are sanitized before rendering to prevent terminal control-sequence injection.

## Checks

```shell
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

## Current limitations

- Media publishing, replies to arbitrary public posts, search, insights, and moderation are not implemented.
- Delete is limited to eligible posts in the authenticated user's own timeline; the app relies on the API's ownership check and 100-deletes-per-day limit.
- Reposting requires a media ID the user already knows and the app can retrieve; public post search is not implemented. Reposts cannot be undone in this app.
- The profile and feed are for the authenticated app-scoped user. Repost previews may read a single post by numeric ID; visibility depends on app access and post eligibility.
- The short-lived token expires after about one hour and must be renewed with `thread-tui login`; long-lived token exchange is not implemented.
- Media previews, notifications, direct messages, likes, bookmarks, and follow actions are not promised by the API contract and are not implemented.
- Automated tests use mocked HTTP responses and never require a real token or issue real publish, repost, or delete requests.
- Cross-platform CI is configured for Windows and Linux. Local development so far has been verified on Windows with Python 3.13.15.
