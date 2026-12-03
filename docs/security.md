# Security notes

## OAuth application setup

Configure a Meta app with the Threads use case and register the exact redirect URI in its OAuth settings. Set the following environment variables for local development:

- `THREAD_TUI_CLIENT_ID` — numeric Threads app ID.
- `THREAD_TUI_CLIENT_SECRET` — Threads app secret, required only during the short-lived code exchange.
- `THREAD_TUI_REDIRECT_URI` — exact registered redirect URI. HTTPS is required except for a loopback HTTP address used during local development.
- `THREAD_TUI_SCOPES` — optional comma-separated scopes. Defaults to `threads_basic`; request no additional permissions unless a user-enabled feature requires them.

Do not put the app secret or access token in TOML, command-line arguments, source files, screenshots, issue reports, or commits. The app secret is still exposed to the local process when provided in an environment variable. Use a developer-owned app for local development; never ship its secret inside a binary.

Meta's long-lived-token exchange requires the app secret and is documented as server-side only. This desktop client does not implement that exchange.

## User token storage

Authorization tokens are serialized only into the OS keyring. Supported backends are Windows Credential Locker and Linux Secret Service/KWallet. The app fails closed if the selected keyring is unsupported or unavailable; it never silently writes tokens to disk in plaintext.

## OAuth callback

Each authorization attempt uses a cryptographically random, in-memory state value with a ten-minute lifetime. The callback must match the configured redirect URI, include the matching state exactly once, and contain a single authorization code. State is consumed after successful validation. Callback codes and token endpoint response bodies are not logged.
