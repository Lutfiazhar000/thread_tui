# Known limitations

## Threads API access

- Search, public profile discovery, insights, publishing, and reply moderation require the corresponding optional scope and Meta app access. API review or standard-access restrictions can limit results even when a scope is requested.
- Search is limited to 2,200 queries per user per rolling 24 hours. Public profile discovery is limited to 1,000 requests per user per rolling 24 hours, and eligible profiles must be public and have at least 100 followers.
- The authenticated-user timeline is not a replacement for the native algorithmic feed. Notifications, direct messages, likes, follows, bookmarks, and arbitrary public-post replies are not implemented.
- Media insight values for `views` and `shares` are omitted because Meta marks them as in development.

## Media publishing

- The composer accepts public HTTPS media URLs only. It does not upload local files, download media for preview, or verify remote MIME type, dimensions, accessibility, size, or duration before Meta processes it.
- Meta fetches media from the supplied URL. Users should not provide URLs that expose credentials or private content.
- Media processing can take up to five minutes. Users can cancel before final publication; if the final publish result is ambiguous, the app does not retry and the user must verify the result in Threads.

## Reliability and platform verification

- Automated API tests use mocked responses. Real-account behavior still depends on Meta scopes, app review, account eligibility, and service availability.
- GitHub Actions is configured for Windows and Ubuntu with Python 3.11 and 3.13, but a configured workflow is not evidence that the current changes have passed on every matrix entry.
- Performance measurements from `scripts/benchmark.py` cover process imports/app construction, in-process UI navigation under Textual's test driver, and bounded cache fixtures. They are not an end-to-end live API or native terminal benchmark.
- The CLI diagnostics sanitizer redacts recognized secret assignments, URLs, quoted strings, and named content fields. Arbitrary free-form descriptions cannot be guaranteed to contain no sensitive information; review a report before sharing it.
