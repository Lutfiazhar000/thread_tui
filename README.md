# thread_tui

A keyboard-first Threads terminal client for Windows and Linux. The project foundation, **Phase 2: API contract and authentication**, **Phase 3: read-only experience**, **Phase 4: text publishing and replies**, and all documented **Phase 5 capabilities** are implemented. Phase 6 hardening and release checks are in progress.

The app can authorize an account, browse its own posts and replies, publish text and media posts, search public posts, discover exact-match public profiles, view supported insights, and moderate eligible replies. Every operation uses Meta's documented Threads API and requires the corresponding permission and app access level.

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

The command prints an authorization URL, opens it in the default browser when possible, and asks you to paste the complete callback URL. Input is hidden. Only the requested permissions are shown and requested: `threads_basic` by default. Request only the additional scopes for features you intend to use, then authorize again:

```shell
THREAD_TUI_SCOPES=threads_basic,threads_read_replies,threads_content_publish,threads_manage_replies
```

Add feature scopes as needed:

| Feature | Additional scope |
|---|---|
| Read replies | `threads_read_replies` |
| Publish text/media or repost | `threads_content_publish` |
| Reply to own posts | `threads_content_publish`, `threads_manage_replies` |
| Moderate replies | `threads_manage_replies` |
| Delete own posts | `threads_delete` |
| Search public posts | `threads_keyword_search` |
| Discover public profiles | `threads_profile_discovery` |
| View account/post insights | `threads_manage_insights` |

For example, add `threads_keyword_search` to `THREAD_TUI_SCOPES` to enable search and run `thread-tui login` again.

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

### Diagnostics

Diagnostics are created only when explicitly requested:

```shell
thread-tui diagnostics
thread-tui diagnostics --output diagnostics.json
thread-tui diagnostics --error "HTTP 429 from Threads"
```

The report contains app/Python/OS versions and an optional sanitized error description. It does not collect logs, account data, or credentials and does not make network requests. Known credential assignments, URLs, quoted strings, and named content fields are redacted; arbitrary free-form text cannot be reliably classified, so inspect the report before sharing. An existing output file is never overwritten.

### Keyboard shortcuts

| Key | Action |
|---|---|
| `j` / `k` or arrows | Move selection |
| `Enter` | Open the selected post or reply |
| `Esc` | Back / close help |
| `r` | Refresh the current view |
| `n` | Load the next page of posts or replies |
| `c` | Compose a text post |
| `m` | Compose an image, video, or carousel post |
| `s` | Search public Threads posts |
| `u` | Discover a public profile by exact username |
| `i` | View account insights |
| `a` | Reply to your own top-level post |
| `d` | Delete your own post from its detail view |
| `Shift+R` | Repost a post by numeric media ID |
| `Shift+M` | Open pending replies for your own post |
| `m` (post detail) | Hide/unhide the selected top-level reply |
| `i` (post detail) | View insights for the post |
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
- Search uses Meta's documented keyword/topic-tag search. Meta's permission review and access level affect whether public results are returned; the API limit is 2,200 queries per user per rolling 24 hours.
- Profile discovery requires an exact username. Meta returns only public profiles with at least 100 followers and restricts standard access to selected official accounts. Profile discovery is limited to 1,000 requests per user per rolling 24 hours.
- Media publishing accepts public HTTPS URLs, not local file paths. Meta fetches and validates the remote media; the client validates URL syntax, caption length, and carousel size, but does not download or inspect remote media. Carousels contain 2–20 images/videos.
- Media processing is checked at Meta's recommended once-per-minute cadence, for no more than five minutes. Users can cancel before the final publish request; ambiguous publish outcomes are never retried.
- Post insights omit media `views` and `shares`, which Meta marks as in development. The interface displays only metrics returned by the API, never inferred zeros.
- Reply moderation is limited to top-level replies on the authenticated user's own posts. Hide/unhide and pending approve/ignore actions require confirmation; hidden state is refreshed from the API.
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

- Media is URL-based; local file upload and remote media download/preview are not implemented.
- Replies to arbitrary public posts, reply-control changes, notifications, direct messages, likes, bookmarks, and follow actions are not implemented.
- Delete is limited to eligible posts in the authenticated user's own timeline; the app relies on the API's ownership check and 100-deletes-per-day limit.
- Reposts cannot be undone in this app.
- The profile and feed are for the authenticated app-scoped user. Repost previews may read a single post by numeric ID; visibility depends on app access and post eligibility.
- API permissions, app review, standard/advanced access, and profile eligibility can limit otherwise documented features.
- The short-lived token expires after about one hour and must be renewed with `thread-tui login`; long-lived token exchange is not implemented.
- Automated tests use mocked HTTP responses and never require a real token or issue live API writes.
- GitHub Actions is configured for Windows and Ubuntu with Python 3.11 and 3.13. Local verification in this workspace is Windows-only; see the [release checklist](docs/release-checklist.md) for checks still requiring CI or manual platform testing.
- The diagnostics command only redacts recognizable sensitive fields; it cannot guarantee arbitrary text entered with `--error` is safe to share.
