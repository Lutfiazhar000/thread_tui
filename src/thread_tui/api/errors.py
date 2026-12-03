from datetime import datetime


class ThreadsApiError(Exception):
    """Base class for safe, user-presentable Threads API errors."""


class AuthenticationError(ThreadsApiError):
    """Authentication is missing, invalid, expired, or revoked."""


class PermissionDeniedError(ThreadsApiError):
    """The account has not granted a required permission."""


class RateLimitedError(ThreadsApiError):
    """The API rejected a request because of rate limits."""

    def __init__(self, message: str, retry_at: datetime | None = None) -> None:
        super().__init__(message)
        self.retry_at = retry_at


class NetworkError(ThreadsApiError):
    """A network request could not be completed."""


class ServerError(ThreadsApiError):
    """Threads returned a server-side error."""


class ValidationError(ThreadsApiError):
    """A request or response did not satisfy the verified API contract."""


class NotFoundError(ThreadsApiError):
    """The requested Threads post does not exist or is not visible to this app."""


class AmbiguousWriteOutcomeError(ThreadsApiError):
    """A write may have succeeded, but the client did not receive confirmation."""


class CapabilityNotSupported(ThreadsApiError):
    """An operation is not implemented or is unavailable through the API."""

    def __init__(self, capability: str) -> None:
        super().__init__(f"The Threads API capability '{capability}' is unavailable.")
        self.capability = capability


class MediaPublishCancelled(ThreadsApiError):
    """Media processing was cancelled before the final publish request."""
