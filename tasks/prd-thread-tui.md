# PRD: thread_tui

> **Status:** Draft — ready for repository reconciliation and implementation planning  
> **Product:** `thread_tui`  
> **Repository:** https://github.com/Lutfiazhar000/thread_tui  
> **Target platforms:** Windows 10/11 and Linux  
> **Primary language:** Python  
> **Interface:** Terminal User Interface (TUI)  
> **API strategy:** Official Threads API first, optional compliant adapters only after explicit verification  
> **Audience:** Individual Threads users who want a fast, keyboard-first terminal client

---

## 1. Introduction / Overview

`thread_tui` is a lightweight, keyboard-driven terminal client for Threads. It aims to let users read and manage the Threads content that Meta makes available through supported APIs without needing to use the resource-heavy Threads web interface.

The application must run on Windows and Linux terminals, provide a responsive text interface, use limited CPU and memory, and remain understandable to junior developers and small/free-tier AI coding agents.

The product is **not** a browser wrapper and must not depend on embedding the Threads website. The default integration is Meta's official Threads API. The requested “hybrid” strategy means the application may support multiple independently isolated API adapters, but it does **not** authorize undocumented endpoints, private APIs, stealth scraping, browser-cookie extraction, or bypassing platform restrictions.

### Problem statement

The user experiences performance problems while using Threads through its usual social interface and wants a simpler terminal workflow. The application should reduce local interface overhead and make common supported actions accessible through keyboard navigation.

### Product principles

1. **Terminal-first:** no browser UI, mouse use is optional, and core actions are keyboard accessible.
2. **Low resource use:** bounded caches, pagination, lazy loading, no background polling by default.
3. **API correctness:** use documented capabilities and scopes; never invent endpoints.
4. **Safe by default:** explicit confirmation for destructive or externally visible actions.
5. **Small implementation steps:** each user story should be implementable and testable independently.
6. **Honest capability reporting:** unsupported actions must be clearly disabled or labelled unavailable.
7. **Cross-platform:** Windows and Linux are first-class targets, not later ports.

---

## 2. Goals

### 2.1 Product goals

- G-001: Allow a user to authenticate a Threads account through the supported Threads Login / OAuth flow.
- G-002: Display the authenticated user's profile and supported post feeds.
- G-003: Allow users to compose and publish supported text and media posts when the required API permissions are granted.
- G-004: Allow users to inspect supported post details, replies, and conversations.
- G-005: Provide supported reply, repost, deletion, discovery/search, and insights actions only where the current official API and granted permissions permit them.
- G-006: Clearly communicate features that are unavailable through the API.
- G-007: Run on supported Windows and Linux terminals with equivalent core workflows.
- G-008: Keep memory usage bounded and avoid unnecessary CPU/network activity.

### 2.2 Non-functional goals

- NFG-001: Initial application startup target: under 2 seconds on a typical modern desktop, excluding first-time OAuth/network activity.
- NFG-002: Cached screen navigation target: under 100 ms for local-only state changes on a typical modern desktop.
- NFG-003: The application must not continuously poll Threads when idle.
- NFG-004: Timeline retrieval must be paginated and have a configurable, bounded page size.
- NFG-005: Cache size and image/media preview size must be bounded.
- NFG-006: Network calls must have timeouts, cancellation where practical, and clear error states.
- NFG-007: The app must not log access tokens, client secrets, authorization codes, or full sensitive callback URLs.
- NFG-008: Automated tests must run without real Threads credentials by using mocked HTTP responses.

Targets are engineering goals, not guarantees across every terminal, machine, or network. Benchmarks must record test machine, Python version, terminal, dataset size, and measurement method.

---

## 3. Target Users

### Primary user

A desktop user who already has a Threads account and prefers terminal applications, keyboard navigation, low resource consumption, and a compact interface.

### Developer/operator

A junior Python developer or AI coding agent implementing the project from this document. The specification must not require guessing architecture, API behavior, or acceptance criteria.

---

## 4. Scope

### 4.1 MVP scope

The first usable release must include:

- Application startup and configuration.
- Secure account authorization/token storage.
- Current-user profile view.
- Authenticated user's supported Threads posts.
- Post detail view and supported reply retrieval.
- Text post composition and publishing.
- Reply composition/publishing only when API permissions and endpoint requirements are met.
- Manual refresh and pagination.
- Clear errors for expired tokens, missing permissions, rate limits, offline state, and unsupported operations.
- Keyboard help and accessible terminal status messages.
- Windows and Linux packaging/run instructions.

### 4.2 Full-scope features, gated by verified API support

- Image/video/carousel publishing.
- Keyword search and public profile discovery.
- Mentions retrieval.
- Reply moderation (hide/unhide/approve) where available and authorized.
- Repost.
- Account and post insights.
- Multiple account profiles, if this can be implemented without compromising security or MVP simplicity.

Each feature must be mapped to a current official endpoint, required permission, request schema, response schema, and test fixture before implementation.

### 4.3 Explicitly unsupported unless Meta adds and documents API support

The application must not promise the following as normal first-party capabilities unless current official documentation proves they are supported:

- A complete algorithmic “For You” feed equivalent to the Threads mobile/web app.
- A notification inbox equivalent to the native app.
- Direct messages.
- Follow/unfollow, follower/following graph browsing, block/mute management.
- Bookmark/save and saved-post collections.
- Liking/unliking posts.
- Editing an already published post.
- Any action that depends on undocumented private endpoints.

Unsupported features must appear in a capability matrix and must not be represented by fake success states. A web link/deep link may be offered as a fallback where appropriate, but opening a browser is not equivalent to implementing the feature in the TUI.

---

## 5. User Stories

Every story is intentionally narrow. Implement in order unless a dependency requires otherwise.

### US-001: Initialize the Python project

**Description:** As a developer, I want a predictable project structure so that implementation can be split into small modules.

**Acceptance Criteria:**
- [ ] The repository contains a documented `src/`-based Python package layout.
- [ ] Runtime and development dependencies are declared and pinned using a reproducible dependency strategy.
- [ ] A supported Python version range is documented and tested.
- [ ] A single documented command starts the application in development mode.
- [ ] A single documented command runs the test suite.
- [ ] Linting and formatting commands are documented.
- [ ] No application feature implementation is mixed into the CLI entrypoint.

### US-002: Load configuration

**Description:** As a user, I want configuration to be loaded from predictable locations so that I can customize the application without editing source code.

**Acceptance Criteria:**
- [ ] Configuration supports platform-appropriate user config directories.
- [ ] Environment variables may override non-secret configuration values.
- [ ] Invalid configuration produces a clear validation error and does not crash with an unhandled traceback.
- [ ] Defaults work without a manually created config file.
- [ ] Secrets are not stored in the ordinary configuration file.
- [ ] Tests cover defaults, valid overrides, invalid values, and missing files.

### US-003: Display the main terminal shell

**Description:** As a user, I want a consistent terminal layout so that I can navigate the application efficiently.

**Acceptance Criteria:**
- [ ] The main layout has a navigation area, content area, and status/help area.
- [ ] The interface adapts to narrow terminal widths without crashing.
- [ ] The interface handles terminal resize events.
- [ ] Keyboard focus is visible.
- [ ] A help view lists available shortcuts.
- [ ] The app exits cleanly and restores terminal state after normal exit and handled exceptions.
- [ ] UI tests cover narrow, normal, and resized terminal dimensions.

### US-004: Authenticate with Threads

**Description:** As a user, I want to authorize my Threads account so that the application can access permitted account data.

**Acceptance Criteria:**
- [ ] The authorization flow uses the official Threads Login/OAuth contract documented by Meta at implementation time.
- [ ] The user is shown the permissions being requested and why they are needed.
- [ ] The redirect/callback flow validates state and rejects mismatches.
- [ ] Authorization codes and tokens are never written to logs.
- [ ] Tokens are stored using an OS-appropriate secure credential store when available.
- [ ] If secure storage is unavailable, the app explains the limitation and requires explicit opt-in to a documented fallback; secrets must not be written in plaintext silently.
- [ ] The app handles cancellation, denial, invalid callback, network failure, and expired credentials.
- [ ] Tests use mocked OAuth responses; no real secret is required.

### US-005: View authenticated profile

**Description:** As a user, I want to see my connected Threads profile so that I can verify which account is active.

**Acceptance Criteria:**
- [ ] The profile view displays only fields returned by the supported API.
- [ ] Missing optional fields are rendered gracefully.
- [ ] A refresh action reloads profile data.
- [ ] The view identifies the active account without exposing token data.
- [ ] Tests cover complete and partial profile responses.

### US-006: Read my Threads posts

**Description:** As a user, I want to browse posts returned for my account so that I can read them in the terminal.

**Acceptance Criteria:**
- [ ] The timeline uses a documented API retrieval endpoint.
- [ ] Results are displayed in a readable, compact post list.
- [ ] Each item shows available author, text, timestamp, and supported engagement metadata.
- [ ] Missing fields do not break rendering.
- [ ] Pagination uses API-provided paging cursors; the client does not synthesize cursors.
- [ ] The app does not download full media files merely to render a text timeline.
- [ ] Refresh and next-page operations show loading/error states.
- [ ] Tests cover empty results, partial results, pagination, malformed response, and API error.

### US-007: View a post and its replies

**Description:** As a user, I want to inspect a post and its available replies so that I can understand a conversation.

**Acceptance Criteria:**
- [ ] Selecting a post opens a detail view.
- [ ] The detail view displays available post text, author, timestamp, permalink, and supported metrics.
- [ ] Replies are requested only when the relevant endpoint and permission are available.
- [ ] Reply pagination follows the API response.
- [ ] The UI distinguishes “no replies” from “replies unavailable” and “request failed.”
- [ ] Tests cover empty, paginated, permission-denied, and network-error responses.

### US-008: Compose a text post

**Description:** As a user, I want to compose a text post in the terminal so that I can publish without opening the browser.

**Acceptance Criteria:**
- [ ] The composer displays the current text length and documented platform limit.
- [ ] The app validates content before sending.
- [ ] The user sees a preview and must confirm publication.
- [ ] The publish request uses the official documented publishing flow.
- [ ] The UI reports success only after the API confirms publication.
- [ ] A failed request preserves the draft for retry.
- [ ] Tests cover valid text, empty text, over-limit text, cancellation, and API failure.

### US-009: Reply to a post

**Description:** As a user, I want to reply to a post when the API permits it so that I can participate in a conversation.

**Acceptance Criteria:**
- [ ] Reply action is enabled only when the required endpoint and permission are available.
- [ ] The target post ID is taken from the selected API object, not parsed from arbitrary display text.
- [ ] The user previews and confirms the reply.
- [ ] The app reports success only after API confirmation.
- [ ] Missing permission is explained with the exact required permission name from current documentation.
- [ ] Tests cover allowed, denied, invalid target, and network failure.

### US-010: Repost a post

**Description:** As a user, I want to repost a supported post so that I can share it with my audience.

**Acceptance Criteria:**
- [x] Repost is enabled only after verifying the current official API contract.
- [x] The UI confirms the target post before the action.
- [x] Success is shown only after API confirmation.
- [x] The UI does not claim an undo/unrepost capability unless a documented endpoint exists.
- [x] Tests cover success, permission denial, rate limit, and server error.

**Implementation note:** The user enters a numeric media ID because public post discovery is not implemented. The client fetches the post through the documented single-post endpoint and displays it for confirmation before sending the repost request.

### US-011: Delete my own post

**Description:** As a user, I want to delete my own post so that I can manage my published content.

**Acceptance Criteria:**
- [x] Delete is available only for content the API identifies as deletable by the authenticated user.
- [x] A destructive confirmation displays the post text or a clear identifying excerpt.
- [x] The action requires the documented delete permission.
- [x] The UI updates only after API confirmation.
- [x] The app never silently retries a destructive request after an ambiguous timeout.
- [x] Tests cover cancel, success, denied permission, not-found, and ambiguous network outcome.

**Implementation note:** Delete is offered only for non-repost posts selected from the authenticated user's own timeline. Ambiguous results disable another delete until the detail view is refreshed or the user returns to My Threads and refreshes the list.

### US-012: Search Threads content

**Description:** As a user, I want to search for public Threads content so that I can discover relevant discussions.

**Acceptance Criteria:**
- [ ] Search is enabled only if the current official API exposes the requested search operation and the account has the required permission.
- [ ] The UI distinguishes keyword search from profile discovery.
- [ ] Query length and request parameters follow current official documentation.
- [ ] Search results use API pagination.
- [ ] Missing permission and unsupported search modes are explained clearly.
- [ ] Tests use deterministic mocked search results.

### US-013: Discover a public profile

**Description:** As a user, I want to look up a public profile when supported so that I can inspect its available public content.

**Acceptance Criteria:**
- [ ] Profile discovery uses only documented lookup semantics.
- [ ] The UI explains limitations (for example, exact username lookup if that is the current API contract).
- [ ] The app does not imply that arbitrary fuzzy profile search is supported.
- [ ] Profile and post retrieval respect API pagination and permission errors.
- [ ] Tests cover found, not found, invalid query, and denied permission.

### US-014: Publish supported media

**Description:** As a user, I want to publish supported image, video, or carousel content so that I can share media from the terminal.

**Acceptance Criteria:**
- [ ] Each media type is implemented only after its current Meta requirements are documented in the adapter.
- [ ] Local file validation checks supported type, size, and media constraints before upload/publish.
- [ ] The app clearly explains whether the API requires a publicly accessible media URL or supports another upload mechanism.
- [ ] Multi-step container creation, status polling, and publish operations follow the official flow.
- [ ] Polling uses bounded intervals, timeouts, and cancellation; it does not busy-loop.
- [ ] Failed publishing does not claim success and preserves enough context for safe recovery.
- [ ] Tests cover validation, processing, timeout, and publish failure.

### US-015: View insights

**Description:** As a user, I want to view available account and post insights so that I can understand performance.

**Acceptance Criteria:**
- [ ] Insights are requested only with the required permission.
- [ ] The UI displays only metrics currently returned and documented by Meta.
- [ ] Metrics that are unavailable or in development are not fabricated or shown as zero.
- [ ] The UI identifies the reporting period when provided.
- [ ] Tests cover missing metrics, structured values, permission denial, and API errors.

### US-016: Manage reply moderation where supported

**Description:** As a user, I want to manage eligible replies so that I can moderate conversations on my own content.

**Acceptance Criteria:**
- [ ] Moderation actions are limited to documented operations and authorized content.
- [ ] Hide, unhide, approve, or reply-control actions are shown only when the current API supports them.
- [ ] Destructive or visibility-changing actions require confirmation.
- [ ] The UI displays API-confirmed state and does not infer success.
- [ ] Tests cover permission denial and invalid state transitions.

### US-017: Handle rate limits and transient failures

**Description:** As a user, I want useful feedback when Threads is unavailable or rate-limits requests so that I know what happened.

**Acceptance Criteria:**
- [ ] HTTP 429 and documented rate-limit responses are recognized.
- [ ] `Retry-After` is respected when supplied.
- [ ] Automatic retry is limited to safe/idempotent reads unless a documented idempotency mechanism exists.
- [ ] Mutating actions are not blindly repeated after ambiguous failures.
- [ ] The UI presents concise recovery guidance.
- [ ] Tests cover 429, timeout, connection loss, 5xx, malformed JSON, and expired token.

### US-018: Cache and refresh data efficiently

**Description:** As a user, I want recently viewed content to remain available briefly so that navigation feels fast without excessive network calls.

**Acceptance Criteria:**
- [ ] Cache entries have explicit TTL and maximum item/byte limits.
- [ ] Cache invalidation is defined for successful mutations.
- [ ] Cached content is labelled as cached/stale when appropriate.
- [ ] No unbounded in-memory list is allowed.
- [ ] Cache can be cleared from settings or command.
- [ ] Tests verify TTL expiry, size bounds, invalidation, and offline reads.

### US-019: Provide keyboard navigation

**Description:** As a user, I want keyboard shortcuts for common actions so that I can operate the app without a mouse.

**Acceptance Criteria:**
- [ ] All primary views and actions have documented shortcuts.
- [ ] Shortcuts do not conflict with text editing in the composer.
- [ ] A help overlay lists context-sensitive shortcuts.
- [ ] The user can navigate lists, open details, go back, refresh, and open the composer.
- [ ] Tests cover key bindings and focus transitions.

### US-020: Support Windows and Linux

**Description:** As a user, I want the same core application on Windows and Linux so that I can use my preferred terminal.

**Acceptance Criteria:**
- [ ] CI tests run on Windows and Linux.
- [ ] Config, cache, and credential paths use platform-aware libraries.
- [ ] No shell-specific command is required for normal app operation.
- [ ] Terminal capability differences are handled gracefully.
- [ ] Installation and troubleshooting instructions exist for both platforms.

### US-021: Export diagnostics safely

**Description:** As a user, I want to export useful diagnostics when something fails so that I can report bugs without leaking credentials.

**Acceptance Criteria:**
- [ ] Diagnostics include app version, Python version, OS, and sanitized error details.
- [ ] Access tokens, secrets, authorization codes, and private content are redacted.
- [ ] Export requires user action.
- [ ] Tests verify redaction for known sensitive key names and URL query parameters.

---

## 6. Functional Requirements

### 6.1 Application and interface

- FR-001: The application must start from a documented command on Windows and Linux.
- FR-002: The application must provide a main navigation view, content view, status area, and contextual help.
- FR-003: The application must support keyboard-only operation for all primary workflows.
- FR-004: The application must handle terminal resize and narrow terminal dimensions without unhandled exceptions.
- FR-005: The application must restore terminal state on normal exit and handled errors.
- FR-006: The application must show loading, empty, stale-cache, success, and error states distinctly.

### 6.2 Account and authentication

- FR-007: The application must use the official Threads OAuth authorization flow.
- FR-008: OAuth `state` must be generated securely, stored for the authorization attempt, validated on callback, and invalidated after use.
- FR-009: The application must request only scopes required by enabled features.
- FR-010: The application must store credentials through a secure OS credential backend where available.
- FR-011: The application must provide logout/revoke guidance and remove locally stored credentials on user-requested disconnect.
- FR-012: Secrets must never appear in logs, crash reports, screenshots generated by diagnostics, or ordinary config files.

### 6.3 API adapter design

- FR-013: All Threads HTTP operations must be isolated behind a provider adapter interface.
- FR-014: UI modules must not call HTTP endpoints directly.
- FR-015: Each adapter operation must declare its required scopes, request model, response model, and supported status.
- FR-016: Official Meta API behavior is authoritative; third-party examples are not sufficient to establish endpoint support.
- FR-017: Alternative adapters must be opt-in, independently testable, and disabled by default until reviewed.
- FR-018: No undocumented private endpoint, reverse-engineered mobile endpoint, browser-cookie session, or stealth scraping method may be implemented.
- FR-019: Unsupported capabilities must return a typed `CapabilityNotSupported` result and be represented honestly in the UI.
- FR-020: API version and base URL must be configurable only through validated configuration; do not hardcode undocumented version assumptions.
- FR-021: HTTP requests must use explicit connect/read timeouts and bounded response sizes.
- FR-022: API pagination must use server-provided cursor/next-page data.

### 6.4 Content operations

- FR-023: The app must retrieve and display authenticated-user profile data supported by the API.
- FR-024: The app must retrieve the authenticated user's posts where supported.
- FR-025: The app must retrieve post details and replies where supported and authorized.
- FR-026: The app must publish text posts through the documented publishing workflow.
- FR-027: The app may publish supported media types only after implementing documented validation and publishing lifecycle.
- FR-028: The app may reply, repost, delete, search, discover profiles, moderate replies, and retrieve insights only when each capability is documented and authorized.
- FR-029: Every externally visible write action must have a confirmation step, except where a future user setting explicitly changes this behavior and is documented.
- FR-030: A write action is successful only after receiving an API response that confirms success.

### 6.5 Performance and resource management

- FR-031: Timeline requests must be paginated; initial page size must be configurable within a safe documented range.
- FR-032: Media must not be downloaded automatically for list rendering.
- FR-033: Image previews, if implemented, must be lazy-loaded and size-limited.
- FR-034: Cache entries must have TTL and maximum capacity.
- FR-035: Background refresh must be off by default.
- FR-036: The app must avoid tight polling loops and use bounded backoff for eligible transient operations.
- FR-037: Large API responses must be parsed and retained only as needed for the current view and bounded cache.
- FR-038: The app must provide a command or setting to clear cached application data.

### 6.6 Reliability and diagnostics

- FR-039: The app must distinguish authentication, permission, rate-limit, network, server, validation, and unsupported-capability errors.
- FR-040: Retry policy must be operation-aware; non-idempotent writes must not be automatically replayed after an ambiguous timeout.
- FR-041: Logs must be local, size-limited, and sanitized.
- FR-042: Diagnostic export must be user-initiated and redact credentials and private content.

---

## 7. API Capability Policy

This section is a **verification gate**, not a permanent assertion that every operation is available. The implementation agent must re-check Meta's current official documentation before coding each operation.

| Capability | Product expectation | Implementation rule |
|---|---|---|
| OAuth / account identity | Required | Official Threads Login only |
| Own profile | Required | Use documented profile fields |
| Own posts retrieval | Required | Use documented retrieval and pagination |
| Text publishing | Required | Use documented create/publish lifecycle |
| Media publishing | Full-scope target | Verify current media constraints and lifecycle |
| Read replies | Full-scope target | Require documented endpoint and scope |
| Create replies | Full-scope target | Verify endpoint and all required scopes |
| Repost | Supported posts | Use documented endpoint and scopes; require target preview and explicit confirmation; do not claim an undocumented reversal |
| Delete own posts | Supported own posts | Require documented delete scope and API ownership confirmation |
| Keyword search | Full-scope target | Require documented search permission and review status |
| Public profile discovery | Full-scope target | Follow documented lookup semantics and restrictions |
| Insights | Full-scope target | Show only currently supported metrics |
| Reply moderation | Full-scope target | Verify exact moderation operations and scopes |
| Notifications inbox | Not promised | Do not implement without official API support |
| Direct messages | Not promised | Do not implement without official API support |
| Follow graph/actions | Not promised | Do not implement without official API support |
| Likes/bookmarks | Not promised | Do not implement without official API support |

**Required implementation artifact:** maintain `docs/api-capability-matrix.md` with one row per operation: official documentation URL, checked date, endpoint, HTTP method, required scopes, request/response fixture, support status, and known limitations. Do not copy endpoint paths from unofficial blogs into production code without confirming them in Meta documentation.

---

## 8. Non-Goals (Out of Scope)

- NG-001: Recreating the full Threads mobile/web experience pixel-for-pixel.
- NG-002: Embedding or automating the Threads website.
- NG-003: Bypassing Meta authentication, permissions, rate limits, or app review.
- NG-004: Using undocumented private APIs, reverse-engineered endpoints, or session-cookie scraping.
- NG-005: Building a backend service, hosted sync server, or multi-user SaaS in the initial release.
- NG-006: Storing user credentials in a project database or plaintext file by default.
- NG-007: Building an algorithmic recommendation engine.
- NG-008: Guaranteeing access to features Meta does not expose through its API.
- NG-009: Automatically downloading all media in a feed.
- NG-010: Implementing Windows and Linux-specific code paths when a standard cross-platform library provides the same behavior.

---

## 9. Design Considerations

### 9.1 Suggested screen map

```text
thread_tui
├── Home / My Threads
│   ├── Posts list
│   └── Post detail
│       └── Replies
├── Compose
├── Search (if permitted)
├── Profile
├── Insights (if permitted)
├── Settings
│   ├── Account / Permissions
│   ├── Cache
│   └── Diagnostics
└── Help / Keyboard shortcuts
```

The navigation must be capability-aware. Unsupported sections should be hidden or shown as unavailable with an explanation.

### 9.2 Suggested keyboard model

The exact key map may be refined during implementation, but it must be documented and consistent:

| Key | Suggested action |
|---|---|
| `j` / `k` or arrows | Move selection |
| `Enter` | Open selected item |
| `Esc` | Back / close overlay |
| `r` | Refresh current view |
| `c` | Compose |
| `?` | Help |
| `q` | Quit from top-level view |
| `/` | Search, only if available |

Do not intercept normal text-editing keys while the composer has focus.

### 9.3 Accessibility and terminal compatibility

- Use readable contrast and do not communicate status through color alone.
- Respect terminal width and height.
- Avoid excessive animation, blinking, or continuously changing status text.
- Support terminals with limited color capability.
- Ensure status and errors remain understandable to screen-reader-oriented terminal workflows where practical.

---

## 10. Technical Considerations

### 10.1 Recommended stack

Use Python with a small, well-supported dependency set. The implementation agent must verify current package maintenance and Python compatibility before selecting exact versions.

Recommended starting choices:

- **TUI:** Textual (preferred for structured layouts, keyboard handling, and testable widgets).
- **HTTP:** HTTPX (timeouts, async support, test transports).
- **Models/validation:** Pydantic only where schema validation materially helps; avoid unnecessary model layers.
- **Credential storage:** `keyring` with platform backend availability checks; never assume a backend is secure merely because the package is installed.
- **Configuration paths:** `platformdirs`.
- **Settings/config format:** TOML via standard-library `tomllib` for reading on supported Python versions; use a compatible writer only if config writing is needed.
- **Tests:** pytest and HTTPX mock transport / respx if selected.
- **Lint/format:** Ruff.
- **Type checking:** mypy or Pyright; select one and configure it consistently.

Do not add a database for the MVP unless a concrete persistence requirement cannot be met with a small bounded local cache. If a local database becomes necessary, document why and select SQLite with migrations and explicit retention limits.

### 10.2 Suggested package structure

```text
thread_tui/
├── pyproject.toml
├── README.md
├── LICENSE
├── .gitignore
├── src/
│   └── thread_tui/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── app.py
│       ├── config/
│       │   ├── __init__.py
│       │   └── settings.py
│       ├── auth/
│       │   ├── __init__.py
│       │   ├── oauth.py
│       │   └── credentials.py
│       ├── api/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── official_threads.py
│       │   ├── models.py
│       │   └── errors.py
│       ├── services/
│       │   ├── __init__.py
│       │   ├── timeline.py
│       │   ├── publishing.py
│       │   └── cache.py
│       ├── tui/
│       │   ├── __init__.py
│       │   ├── screens/
│       │   ├── widgets/
│       │   └── bindings.py
│       └── utils/
│           ├── __init__.py
│           └── logging.py
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
├── docs/
│   ├── architecture.md
│   ├── api-capability-matrix.md
│   └── security.md
└── tasks/
    └── prd-thread-tui.md
```

This is a proposed target structure, not permission to overwrite or delete existing repository files. Before creating or moving files, inspect the repository and preserve its current conventions where reasonable.

### 10.3 Architectural boundaries

- TUI layer: renders state and forwards user intents; contains no HTTP endpoint logic.
- Service layer: coordinates use cases, pagination, cache, and capability checks.
- API adapter: owns OAuth/API requests, response parsing, rate-limit handling, and API-specific models.
- Configuration/security layer: owns paths, settings, and credential access.
- Tests: use deterministic fixtures; unit tests must not require network access.

### 10.4 Dependency policy

- Keep runtime dependencies minimal.
- Avoid multiple libraries for the same responsibility.
- Pin supported version ranges and use a lockfile or reproducible dependency workflow.
- Do not introduce a dependency solely for a trivial helper that the standard library already provides.
- Record why each new runtime dependency is needed.

---

## 11. Security and Privacy

- SEC-001: OAuth state must be unpredictable and validated.
- SEC-002: Access tokens, refresh/long-lived tokens, app secrets, and authorization codes are secrets.
- SEC-003: Secrets must not be committed, printed, or included in diagnostic exports.
- SEC-004: Use OS credential storage where a functioning secure backend is available.
- SEC-005: If no secure credential backend is available, fail safely or require explicit opt-in to a clearly documented fallback.
- SEC-006: Do not collect or transmit analytics/telemetry by default.
- SEC-007: Do not send private post content to third-party services.
- SEC-008: Validate media file paths and reject unsupported file types/sizes before upload.
- SEC-009: Sanitize terminal output from remote content to prevent control-sequence injection. Treat post text, usernames, URLs, and error messages as untrusted input.
- SEC-010: Use HTTPS for remote API requests and validate TLS certificates.
- SEC-011: Redact sensitive query parameters and headers from logs.
- SEC-012: Document how to disconnect an account and remove locally cached data.

---

## 12. Performance Requirements and Measurement

### 12.1 Design constraints

- No automatic feed polling while idle.
- No unbounded task queues or caches.
- No automatic media download in list views.
- Use pagination rather than fetching an entire account history.
- Use lazy loading for detail data and media previews.
- Avoid repeated full-screen rebuilds when only a small status field changes.
- Cancel obsolete network requests when the user leaves the relevant view, where supported.
- Keep response bodies bounded and handle oversized payloads safely.

### 12.2 Initial benchmark targets

Measure on a documented reference machine and terminal. These are targets for the first release, not absolute guarantees.

| Metric | Target |
|---|---:|
| Cold startup (no OAuth/network) | < 2 seconds |
| Cached local navigation | < 100 ms |
| Idle CPU after startup | Near 0%; no periodic busy work |
| Idle network requests | 0 by default |
| Memory growth after repeated pagination | Bounded; no linear unbounded growth |
| Timeline page size | Configurable, default 20 or lower |
| Cache | Explicit TTL and maximum size |

### 12.3 Benchmark procedure

- Record OS, CPU, RAM, Python version, terminal emulator, and app build.
- Run a cold-start measurement at least five times and report median.
- Navigate cached views repeatedly and report median latency.
- Load at least 20 pages using fixture data and verify cache bounds.
- Leave the app idle for five minutes and record CPU/network activity.
- Compare memory after startup and after repeated pagination; investigate monotonic growth.
- Do not claim a performance improvement over the Threads website unless a reproducible, apples-to-apples benchmark is performed.

---

## 13. Error Handling

The application must map API failures to user-readable categories:

| Category | UI behavior |
|---|---|
| Not authenticated | Explain that account authorization is required |
| Token expired/revoked | Offer reauthorization |
| Permission missing | Name the missing permission and affected feature |
| Rate limited | Show retry time when available; do not spin |
| Offline / timeout | Preserve safe drafts and offer manual retry |
| Server error | Show concise error and request/correlation ID if available |
| Invalid input | Explain the field and validation rule |
| Unsupported capability | Explain that the current API does not expose the operation |
| Ambiguous write outcome | Warn that the result is unknown; verify remote state before retry |

Never display raw stack traces in the normal TUI. A debug mode may show sanitized technical details.

---

## 14. Testing Strategy

### Unit tests

- Configuration parsing and validation.
- OAuth state generation/validation.
- Credential-store interface behavior.
- API request construction and response parsing.
- Scope/capability gating.
- Pagination cursor handling.
- Cache TTL and capacity.
- Error mapping and log redaction.
- Terminal key bindings and UI state transitions.

### Integration tests

- Mocked OAuth exchange.
- Mocked profile and post retrieval.
- Mocked publishing lifecycle.
- Mocked reply/repost/delete operations where implemented.
- Rate-limit and retry behavior.
- Windows/Linux path and configuration behavior.

### Manual verification

- Run on Windows Terminal and at least one common Linux terminal emulator.
- Verify terminal restoration after normal exit, Ctrl+C, and handled API failures.
- Verify narrow terminal layout.
- Verify OAuth callback setup using a developer/test account.
- Verify supported API operations against a Meta test app only after local mocked tests pass.

No automated test may require a real user's token or publish real content.

---

## 15. Success Metrics

- SM-001: A new developer can install dependencies and launch the app using only README instructions.
- SM-002: A user can complete OAuth and see their profile without exposing secrets.
- SM-003: A user can browse paginated supported posts and open a post detail view.
- SM-004: A user can publish a text post with a preview and explicit confirmation when permission is granted.
- SM-005: Unsupported operations are never presented as successful.
- SM-006: All unit and integration tests pass on Windows and Linux CI.
- SM-007: Performance benchmark targets are measured and documented.
- SM-008: No known credential leakage exists in logs, diagnostics, or committed files.

---

## 16. Implementation Plan for AI Coding Agents

**Mandatory rule: implement one phase at a time. Do not implement the entire product in one generation.**

### Phase 0 — Repository reconnaissance

1. Inspect all existing files, branches, project conventions, and current tests.
2. Read existing PRDs in `tasks/`.
3. Do not delete, replace, or rename existing files without an explicit reason.
4. Compare this PRD with existing repository documentation and report conflicts.
5. Produce a concise implementation plan and identify unresolved blockers.
6. Stop before coding if repository state or API requirements are ambiguous.

**Exit criteria:** repository map, current-state summary, dependency inventory, and implementation plan are documented.

### Phase 1 — Project foundation

1. Establish package structure and dependency configuration.
2. Add CLI entrypoint and minimal TUI shell.
3. Add configuration and safe logging.
4. Add unit-test and lint/type-check commands.
5. Verify startup and clean terminal exit on Windows and Linux.

**Exit criteria:** shell starts, exits cleanly, and CI checks pass.

### Phase 2 — API contract and authentication

1. Read current official Meta Threads documentation.
2. Create/update `docs/api-capability-matrix.md`.
3. Implement typed API errors and adapter interface.
4. Implement OAuth state validation and secure credential storage.
5. Add mocked tests for every auth path.
6. Do not add features whose endpoint/scope contract is unverified.

**Exit criteria:** mocked OAuth flow passes and no secrets appear in logs.

### Phase 3 — Read-only experience

1. Implement current-user profile.
2. Implement own-post retrieval and pagination.
3. Implement post detail and supported replies.
4. Add bounded cache and manual refresh.
5. Add loading, empty, stale, and error states.

**Exit criteria:** read workflows pass mocked integration tests on Windows and Linux.

### Phase 4 — Text publishing and replies

1. Implement composer and validation.
2. Implement preview and confirmation.
3. Implement text publishing lifecycle.
4. Implement replies only when API scopes and contracts are verified.
5. Handle ambiguous write outcomes safely.

**Exit criteria:** mocked publish/reply tests pass; no false success state is possible.

### Phase 5 — Additional supported capabilities

Implement one capability per task, in this order where supported:
1. Repost.
2. Delete own post.
3. Keyword search.
4. Public profile discovery.
5. Media publishing.
6. Insights.
7. Reply moderation.

For each capability: verify docs → update matrix → add adapter tests → add service → add TUI → update help/docs.

**Exit criteria:** each feature has a complete test suite and documented required scopes/limitations.

### Phase 6 — Hardening and release readiness

1. Run Windows/Linux CI.
2. Run performance benchmarks.
3. Review credential storage and log redaction.
4. Test terminal resize and interruption handling.
5. Review README installation and troubleshooting.
6. Audit every UI action against API capability matrix.
7. Produce release checklist and known limitations.

**Exit criteria:** all release checks pass and known limitations are documented.

---

## 17. AI Agent Operating Rules

These rules are mandatory for every coding task in this repository.

1. **Read before editing.** Inspect the target file and its callers before changing it.
2. **One task at a time.** Implement only the phase/story explicitly requested by the user.
3. **Small diffs.** Avoid unrelated refactors, broad rewrites, and speculative abstractions.
4. **No invented API.** Verify every endpoint, scope, parameter, and response field against current official Meta documentation.
5. **No fake functionality.** Never stub a UI action as successful when no working API implementation exists.
6. **Preserve repository conventions.** Do not replace existing tooling or restructure folders without a concrete need.
7. **Test every change.** Run focused tests first, then relevant full checks.
8. **Report honestly.** List changed files, commands run, test results, and known failures.
9. **Do not hide failures.** Never skip, delete, weaken, or rewrite a failing test just to make CI green.
10. **No secrets in code.** Use environment variables for local developer app configuration and secure credential storage for user tokens.
11. **No destructive git actions.** Do not force-push, rewrite history, or delete user work.
12. **Stop at blockers.** Ask for clarification when API behavior, permissions, or product requirements cannot be established.
13. **No dependency sprawl.** Explain each new runtime dependency.
14. **Keep docs current.** Update README and capability matrix when user-visible behavior changes.
15. **Do not claim cross-platform support from one platform's test.**

### Required completion report for each task

At the end of every implementation task, the agent must report:

```text
Task:
User story:
Files changed:
Behavior implemented:
Tests added/updated:
Commands executed:
Test results:
Platform verified:
API documentation checked:
Known limitations:
Next smallest task:
```

---

## 18. Repository Workflow and Definition of Done

A user story is complete only when:

- [ ] Its acceptance criteria are met.
- [ ] The implementation is limited to the requested scope.
- [ ] Tests cover success and relevant failure paths.
- [ ] Lint and type checks pass.
- [ ] Windows/Linux implications are considered and tested where relevant.
- [ ] API endpoint and permission claims are verified against official documentation.
- [ ] Documentation is updated.
- [ ] No secrets or generated local data are committed.
- [ ] The completion report is provided.

The PRD itself is complete when the project owner accepts the scope, API capability policy, technical direction, and phase plan. Any later scope change must be recorded in this document before implementation.

---

## 19. Open Questions

1. What Python minimum version should be supported? Recommended: Python 3.11 or newer, subject to dependency verification.
2. Should the initial release support only one connected Threads account, with multi-account support deferred?
3. Which secure credential backend should be supported on each target OS, and what fallback policy should apply on headless Linux?
4. Does the project owner already have a Meta developer app and the required Threads permissions?
5. Should the app support image/media previews in the first release, or remain text-first until the read/publish core is stable?
6. Which packaging method is preferred for release: pip/venv, pipx, or standalone binaries?

These questions do not block the initial project skeleton. They must be resolved before the affected feature is implemented.

---

## 20. References and Verification Policy

Primary source:
- Meta Threads API documentation: https://developers.facebook.com/docs/threads/
- Meta Threads API Postman collection: https://www.postman.com/meta/threads/documentation/dht3nzz/threads-api

Supplementary engineering reference (not authoritative over Meta):
- Meta sample repository: https://github.com/fbsamples/threads_api

**Verification rule:** documentation changes over time. The implementation agent must check the official Meta documentation and changelog on the date each API feature is implemented. Record the checked date and source URLs in `docs/api-capability-matrix.md`. If official documentation does not confirm an operation, mark it unsupported and stop implementation of that operation.
