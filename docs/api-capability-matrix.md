# Threads API capability matrix

**Checked:** December 4, 2026
**Authority:** Meta's official Threads API documentation linked in each row  
**Scope policy:** Request `threads_basic` by default. Add optional permissions only after the user enables the related feature.  
**Current implementation:** OAuth authorization URL, callback state validation, authorization-code exchange, OS credential storage, read-only profile/post/reply experience, text-only post publishing, replies to the authenticated user's own top-level posts, and reposting API-accessible posts by numeric ID are implemented.

Meta's overview says the API can display posts within an app solely to the person who created them. Consequently, the MVP's read experience is limited to the authorized user's own content unless a separate, documented discovery permission and access level explicitly applies.

| Capability | Verified endpoint / method | Required permissions | Official documentation | Status and limitations |
|---|---|---|---|---|
| Authorization window | `GET https://threads.com/oauth/authorize` | `threads_basic` plus explicitly requested scopes | [Get access tokens](https://developers.facebook.com/documentation/threads/get-started/get-access-tokens-and-permissions) | Implemented as URL construction. State is required by this client although Meta documents it as optional. A registered redirect URI is required. `thread-tui login` opens the URL and accepts a pasted callback URL without logging it. |
| Short-lived token exchange | `POST https://graph.threads.com/oauth/access_token` | Threads app ID, app secret, registered redirect URI | [Get access tokens](https://developers.facebook.com/documentation/threads/get-started/get-access-tokens-and-permissions) | Implemented with bounded response size and timeout. App secret is read from `THREAD_TUI_CLIENT_SECRET`, never from TOML or source. Do not bundle the secret in a binary. |
| Long-lived token exchange | `GET https://graph.threads.com/access_token` | `threads_basic`, app secret | [Long-lived tokens](https://developers.facebook.com/documentation/threads/get-started/long-lived-tokens) | Verified, not implemented. Meta says this exchange must run server-side; a standalone client must not make this request. The stored short-lived token therefore expires and requires a new login. |
| Long-lived token refresh | `GET https://graph.threads.com/refresh_access_token` | `threads_basic` | [Long-lived tokens](https://developers.facebook.com/documentation/threads/get-started/long-lived-tokens) | Verified, not implemented. Refresh only an unexpired long-lived token; token lasts 60 days. |
| Read authenticated profile | `GET /me` | `threads_basic` | [Threads profiles](https://developers.facebook.com/documentation/threads/threads-profiles) | Implemented. Requests only documented profile fields and tolerates missing optional fields. Returns only the app-scoped authorized user's profile. |
| Read authenticated user's posts | `GET /me/threads` | `threads_basic` | [Retrieve user posts](https://developers.facebook.com/documentation/threads/retrieve-and-discover-posts/retrieve-posts) | Implemented with documented fields, configurable limit, API `paging.cursors.after`, and manual refresh. Only the app-scoped user's posts are available through this operation. |
| Read a single post | `GET /{threads-media-id}` | `threads_basic` | [Retrieve user posts](https://developers.facebook.com/documentation/threads/retrieve-and-discover-posts/retrieve-posts) | Implemented. Retrieval visibility depends on the app's access level and post/account eligibility. Media files are never downloaded. |
| Read user's replies | `GET /me/replies` | `threads_basic`, `threads_read_replies` | [Retrieve user replies](https://developers.facebook.com/documentation/threads/retrieve-and-manage-replies/retrieve-replies) | Verified, not implemented. Paginated and subject to fields and visibility returned by the API. |
| Read replies/conversation | `GET /{threads-media-id}/replies`; `GET /{threads-media-id}/conversation` | `threads_basic`, `threads_read_replies` | [Replies and conversations](https://developers.facebook.com/documentation/threads/retrieve-and-manage-replies/replies-and-conversations) | Top-level `GET /{threads-media-id}/replies` is implemented with `reverse=false` and API pagination. A missing `threads_read_replies` permission is shown explicitly instead of being treated as an empty result. Conversations are not implemented. |
| Publish text post | `POST /me/threads`; `POST /me/threads_publish` | `threads_basic`, `threads_content_publish` | [Posts](https://developers.facebook.com/documentation/threads/posts) and [Publishing reference](https://developers.facebook.com/documentation/threads/reference/publishing) | Implemented for text-only posts. Validates the 500 UTF-8-byte limit, waits the documented ~30 seconds between container creation and publish, requires explicit preview/confirmation, and never retries an ambiguous publish. |
| Create a reply | `POST /me/threads`; `POST /me/threads_publish` | `threads_basic`, `threads_content_publish`, `threads_manage_replies` for `reply_to_id` | [Create replies](https://developers.facebook.com/documentation/threads/retrieve-and-manage-replies/create-replies) | Implemented only for the authenticated user's own top-level posts. Arbitrary public posts and reply-to-reply are not enabled. |
| Repost | `POST /{threads-media-id}/repost` | `threads_basic`, `threads_content_publish` | [Reposts](https://developers.facebook.com/documentation/threads/posts/reposts) | Implemented. The user enters a numeric media ID, the client retrieves and previews that exact post, and requires explicit confirmation. API access and app review can limit which posts are retrievable. An ambiguous response is never retried automatically. Meta documents no reversal endpoint, so the client offers no undo action. |
| Delete own post | `DELETE /{threads-media-id}` | `threads_basic`, `threads_delete` | [Delete posts](https://developers.facebook.com/documentation/threads/posts/delete-posts) | Verified, not implemented. Only posts created by the authenticated user; 100 deletes per account per day. |
| Search public posts | `GET /keyword_search` | `threads_basic`, `threads_keyword_search` | [Keyword search](https://developers.facebook.com/documentation/threads/keyword-search) | Verified, not implemented. Search permission and app review affect whether results include public posts. |
| Discover public profile | `GET /profile_lookup?username=...` | `threads_basic`, `threads_profile_discovery` | [Threads profiles](https://developers.facebook.com/documentation/threads/threads-profiles) | Verified, not implemented. Exact username only; public profiles with at least 100 followers; standard access is restricted. |
| Read insights | `GET /{threads-media-id}/insights`; `GET /{threads-user-id}/threads_insights` | `threads_basic`, `threads_manage_insights` | [Threads Insights](https://developers.facebook.com/documentation/threads/insights) | Verified, not implemented. Some metrics are marked in development; do not present them as established measurements. |
| Manage replies | `POST /{threads-reply-id}/manage_reply`; `GET /{threads-media-id}/pending_replies`; `POST /{threads-reply-id}/manage_pending_reply` | `threads_basic`, `threads_manage_replies` | [Reply management](https://developers.facebook.com/documentation/threads/reply-management) | Verified, not implemented. Only documented top-level hide/unhide and pending-reply moderation flows. |
| Notifications, direct messages, likes/bookmarks, follow graph | No supported endpoint verified for the promised workflows | N/A | [Threads API reference](https://developers.facebook.com/documentation/threads/reference) | Not promised; do not emulate through private endpoints or scraping. |

## OAuth and credential handling decisions

- The authorization request asks only for `threads_basic` unless an explicitly selected feature supplies additional approved scopes.
- The client generates a cryptographically random state value, validates the callback URI and state, expires pending state after ten minutes, and consumes state once.
- Authorization codes are one-use and valid for one hour per Meta documentation. They are held in memory only and are not logged.
- The OAuth code exchange follows Meta's documented multipart form request. The client secret is read from `THREAD_TUI_CLIENT_SECRET`; it is not accepted from TOML and must not be committed or bundled into a binary.
- Requested OAuth scopes are stored with the keyring credential so write operations can fail before network activity when the required permissions were not requested.
- User access tokens are stored in the OS credential store only. Windows Credential Locker and Linux Secret Service/KWallet are accepted; unsupported or fail-backend keyrings are rejected. There is no plaintext fallback.
- The app secret is still sensitive even when provided via environment. Use a developer-owned Meta app for local development and do not distribute its secret.
- Long-lived token exchange is explicitly server-side in Meta's documentation and is not included in this desktop client.
- Callback errors, token endpoint error bodies, token strings, and authorization codes are never included in user-facing exception text or logs.
- Publishing requests use form bodies for tokens. A timeout, server error, or malformed success response during the final publish step is reported as an unknown outcome, never as success, and is never retried automatically.
- Repost requests also keep the access token in the form body. A timeout, server error, malformed response, or missing repost ID is an unknown outcome; check your Threads profile's Reposts tab before retrying.

## Sources checked

- [Threads API overview](https://developers.facebook.com/documentation/threads/overview)
- [Get started](https://developers.facebook.com/documentation/threads/get-started)
- [Threads use case and permissions](https://developers.facebook.com/documentation/development/create-an-app/threads-use-case)
- [Get access tokens](https://developers.facebook.com/documentation/threads/get-started/get-access-tokens-and-permissions)
- [Long-lived tokens](https://developers.facebook.com/documentation/threads/get-started/long-lived-tokens)

Re-check official documentation before implementing each content operation. This matrix records documentation facts checked on the date above; it is not a guarantee of account access, app review approval, or API availability.
