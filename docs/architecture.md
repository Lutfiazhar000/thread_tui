# Architecture

## Layers

```text
TUI screens/widgets (src/thread_tui/tui, app.py)
        |
        v
Timeline service (src/thread_tui/services/timeline.py)
        |
        +--> bounded cache (src/thread_tui/services/cache.py)
        |
        v
Threads API adapter (src/thread_tui/api/official_threads.py)
        |
        v
Shared models and typed errors (src/thread_tui/api/models.py, errors.py)
```

Supporting modules:

- `config/settings.py` loads non-secret TOML and environment settings.
- `auth/oauth.py` builds the authorization URL, validates state, and exchanges codes.
- `auth/credentials.py` stores tokens in the OS keyring only.
- `auth/account.py` stores the non-secret active user ID.
- `cli.py` wires configuration, credentials, adapter, and app; it contains no content logic.
- `utils/logging.py` writes size-limited logs with secret redaction.

## Read flow

1. A screen asks the read service for profile, posts, a post, or replies.
2. The service returns a fresh cache entry when available.
3. Otherwise it calls the adapter and caches the parsed result within TTL and size bounds.
4. If a network, rate-limit, or server error occurs and a stale entry exists, the service
   returns the stale entry with a warning. Permission and authentication errors are never
   hidden by stale data.
5. Screens render loading, live, cached, stale, empty, permission, and error states
   separately.
6. Search and profile discovery use separate cache keys and API cursors; insight values
   are rendered only when returned by Meta.

## Pagination

Pagination cursors come only from the API response (`paging.cursors.after`). The client
never synthesizes cursors and does not prefetch pages. Home and post detail keep their own
cursor and append results on explicit `n` presses.

## Write flow

- The composer validates text, then shows a preview and requires a separate publish confirmation.
- Text and media posts use the documented create-container and publish endpoints. Media
  URLs must be public HTTPS URLs because Meta fetches them; this client never uploads local
  files.
- Media containers are checked at the documented interval, with a bounded wait and a
  cancellation point before final publish.
- Reply actions are offered only for the authenticated user's own top-level posts.
- Moderation actions require confirmation and use only documented top-level/pending-reply
  endpoints.
- A confirmed write invalidates the read cache. A write with an unknown outcome also invalidates it,
  but is never retried automatically.
- If the publish response is lost or cannot confirm a media ID, the UI reports an ambiguous
  outcome and tells the user to check Threads before retrying.

## API safety

- Every endpoint and permission is verified against the official Threads API documentation.
- The adapter bounds response size, sets connect/read timeouts, validates required IDs, and
  maps errors to typed exceptions.
- Access tokens are sent in the request body for publishing and are never included in exception
  text or TUI output.
- Remote text is sanitized and rendered as Rich `Text`, not markup.
- The `diagnostics` CLI command is explicit, collects only environment metadata and an optional
  user-provided error description, redacts recognized credentials, URLs, and content fields,
  and never overwrites an existing output file.

## Extension rule

Additional API operations must be separate capabilities with a verified endpoint, scopes,
fixtures, adapter tests, service tests, and TUI tests. Do not add private or undocumented
endpoints.
