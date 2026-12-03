# Security notes

## OAuth application setup

Configure a Meta app with the Threads use case and register the exact redirect URI in its OAuth settings. Set the following environment variables for local development:

- `THREAD_TUI_CLIENT_ID` — numeric Threads app ID.
- `THREAD_TUI_CLIENT_SECRET` — Threads app secret, required only during the short-lived code exchange.
- `THREAD_TUI_REDIRECT_URI` — exact registered redirect URI. HTTPS is required except for a loopback HTTP address used during local development.
- `THREAD_TUI_SCOPES` — optional comma-separated scopes. Defaults to `threads_basic`; request no additional permissions unless a user-enabled feature requires them.

Request only scopes needed by enabled features: `threads_content_publish` for text/media publishing, reposts, and replies; `threads_manage_replies` for replies and moderation; `threads_delete` for deletions; `threads_keyword_search` for search; `threads_profile_discovery` for public profile discovery; and `threads_manage_insights` for insights. Reading replies also requires `threads_read_replies`. After changing scopes, run `thread-tui login` again; the locally stored requested-scope list is used to prevent sending a request for a scope that was never requested.

Do not put the app secret or access token in TOML, command-line arguments, source files, screenshots, issue reports, or commits. The app secret is still exposed to the local process when provided in an environment variable. Use a developer-owned app for local development; never ship its secret inside a binary.

Meta's long-lived-token exchange requires the app secret and is documented as server-side only. This desktop client does not implement that exchange.

## User token storage

Authorization tokens are serialized only into the OS keyring. Supported backends are Windows Credential Locker and Linux Secret Service/KWallet. The app fails closed if the selected keyring is unsupported or unavailable; it never silently writes tokens to disk in plaintext.

The active account ID is stored separately in `account.json` under the platform configuration directory. It is not a secret and contains no token. `THREAD_TUI_USER_ID` can override it.

Short-lived tokens expire after about one hour. Long-lived token exchange is not implemented because Meta documents it as a server-side operation that requires the app secret.

## OAuth callback

`thread-tui login` builds the authorization URL, opens it in the browser, and reads the callback URL with hidden terminal input. Each authorization attempt uses a cryptographically random, in-memory state value with a ten-minute lifetime. The callback must match the configured redirect URI, include the matching state exactly once, and contain a single authorization code. State is consumed after successful validation. Callback codes and token endpoint response bodies are not logged or echoed.

## Terminal rendering and publishing

Post text, usernames, topic tags, permalinks, and error text are treated as untrusted. Terminal control characters and bidirectional overrides are stripped, and remote text is rendered as Rich `Text` objects rather than markup strings. Media files are not downloaded in list or detail views.

The composers display the exact draft and require review and confirmation before sending. Reposting requires a live lookup and preview of the target post. Deleting and reply moderation require explicit confirmation. POST write tokens are sent in form bodies; the documented DELETE endpoint uses an `access_token` request parameter. The app does not log request URLs or token values. Media URLs are submitted to Meta, are not fetched by this client, and are not written to logs. A timeout or server error during publishing, reposting, deleting, or moderation is treated as an unknown outcome; the app does not retry and asks the user to verify in Threads first. No repost undo action is provided because no reversal endpoint is documented.

## Diagnostics export

`thread-tui diagnostics` is user-initiated and exports only app/Python/OS version information. An optional `--error` description is scrubbed for recognized credential assignments, URLs, quoted strings, and named content fields. The command does not read logs, inspect account content, or transmit the report. Because arbitrary free-form text may contain information the sanitizer cannot recognize, review the report before sharing it. File export uses create-only mode and refuses to overwrite an existing path.

## Cache

Read caches are bounded by TTL, entry count, and approximate byte size. Cached data never includes credentials. Stale entries may be shown only when a read fails with a network, rate-limit, or server error, and the status line labels them as stale.
