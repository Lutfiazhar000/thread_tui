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

## Pagination

Pagination cursors come only from the API response (`paging.cursors.after`). The client
never synthesizes cursors and does not prefetch pages. Home and post detail keep their own
cursor and append results on explicit `n` presses.

## Write flow

- The composer validates text, then shows a preview and requires a separate publish confirmation.
- Text posts and replies use the documented create-container and publish endpoints.
- Reply actions are offered only for the authenticated user's own top-level posts.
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

## Extension rule

Additional write operations, search, media, insights, and moderation must be added as separate
capabilities with a verified endpoint, scopes, fixtures, adapter tests, service tests, and TUI
tests. Do not add private or undocumented endpoints.
