from __future__ import annotations

import ipaddress
import json
import os
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from thread_tui.auth.credentials import Credentials, CredentialStore

AUTHORIZATION_ENDPOINT: Final = "https://threads.com/oauth/authorize"
TOKEN_ENDPOINT: Final = "https://graph.threads.com/oauth/access_token"
DEFAULT_SCOPE: Final = "threads_basic"
SUPPORTED_SCOPES: Final = frozenset(
    {
        "threads_basic",
        "threads_content_publish",
        "threads_delete",
        "threads_keyword_search",
        "threads_location_tagging",
        "threads_manage_insights",
        "threads_manage_mentions",
        "threads_manage_replies",
        "threads_profile_discovery",
        "threads_read_replies",
    }
)
MAX_TOKEN_RESPONSE_BYTES: Final = 64 * 1024
SHORT_LIVED_TOKEN_SECONDS: Final = 3600


class OAuthError(RuntimeError):
    """Base class for safe OAuth errors that never include secret values."""


class OAuthConfigurationError(OAuthError):
    """OAuth configuration is missing or invalid."""


class OAuthCallbackError(OAuthError):
    """The authorization callback is invalid, expired, or rejected."""


class OAuthAuthorizationDenied(OAuthCallbackError):
    """The Threads user denied the authorization request."""


class OAuthTokenExchangeError(OAuthError):
    """The authorization code could not be exchanged for a token."""


class OAuthNetworkError(OAuthError):
    """The token exchange request could not reach Threads."""


class OAuthStateError(OAuthCallbackError):
    """The OAuth state is missing, expired, mismatched, or already used."""


@dataclass(frozen=True, slots=True)
class OAuthConfig:
    client_id: str
    redirect_uri: str
    scopes: tuple[str, ...] = (DEFAULT_SCOPE,)

    def __post_init__(self) -> None:
        if not self.client_id.isascii() or not self.client_id.isdigit():
            raise OAuthConfigurationError("THREAD_TUI_CLIENT_ID must be a numeric Threads app ID.")
        _validate_redirect_uri(self.redirect_uri)
        if not self.scopes or DEFAULT_SCOPE not in self.scopes:
            raise OAuthConfigurationError("OAuth scopes must include threads_basic.")
        if len(set(self.scopes)) != len(self.scopes):
            raise OAuthConfigurationError("OAuth scopes must not contain duplicates.")
        unsupported = set(self.scopes) - SUPPORTED_SCOPES
        if unsupported:
            raise OAuthConfigurationError("OAuth configuration contains an unsupported scope.")

    @classmethod
    def from_environment(cls, environ: Mapping[str, str] | None = None) -> OAuthConfig:
        environment = os.environ if environ is None else environ
        client_id = environment.get("THREAD_TUI_CLIENT_ID", "").strip()
        redirect_uri = environment.get("THREAD_TUI_REDIRECT_URI", "").strip()
        raw_scopes = environment.get("THREAD_TUI_SCOPES", DEFAULT_SCOPE)
        scopes = tuple(scope.strip() for scope in raw_scopes.split(",") if scope.strip())
        if not client_id:
            raise OAuthConfigurationError("Set THREAD_TUI_CLIENT_ID to your Threads app ID.")
        if not redirect_uri:
            raise OAuthConfigurationError(
                "Set THREAD_TUI_REDIRECT_URI to an exact redirect URI registered with Meta."
            )
        return cls(client_id=client_id, redirect_uri=redirect_uri, scopes=scopes)


@dataclass(frozen=True, slots=True)
class OAuthClientSecret:
    value: str = field(repr=False)

    @classmethod
    def from_environment(cls, environ: Mapping[str, str] | None = None) -> OAuthClientSecret:
        environment = os.environ if environ is None else environ
        value = environment.get("THREAD_TUI_CLIENT_SECRET", "")
        if not value:
            raise OAuthConfigurationError(
                "Set THREAD_TUI_CLIENT_SECRET for the local Meta app. "
                "Never commit it or bundle it in a distributed binary."
            )
        return cls(value=value)


class OAuthStateStore:
    def __init__(
        self,
        *,
        ttl_seconds: int = 600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_seconds < 1:
            raise ValueError("OAuth state lifetime must be positive.")
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._pending: dict[str, float] = {}

    def create(self) -> str:
        state = secrets.token_urlsafe(32)
        self._pending = {state: self._clock() + self._ttl_seconds}
        return state

    def validate_and_consume(self, returned_state: str | None) -> None:
        if returned_state is None:
            raise OAuthStateError("The OAuth callback is missing its state parameter.")
        now = self._clock()
        active_state = next(iter(self._pending), None)
        if active_state is None:
            raise OAuthStateError("The OAuth state is invalid or has already been used.")
        expires_at = self._pending[active_state]
        if now >= expires_at:
            self._pending.clear()
            raise OAuthStateError("The OAuth state has expired. Start authorization again.")
        if not secrets.compare_digest(active_state, returned_state):
            raise OAuthStateError("The OAuth state did not match. Start authorization again.")
        self._pending.clear()


@dataclass(frozen=True, slots=True)
class AuthorizationCode:
    value: str = field(repr=False)


class ThreadsOAuthClient:
    def __init__(
        self,
        config: OAuthConfig,
        client_secret: OAuthClientSecret,
        credential_store: CredentialStore,
        *,
        state_store: OAuthStateStore | None = None,
        http_client: httpx.Client | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._config = config
        self._client_secret = client_secret
        self._credential_store = credential_store
        self._state_store = state_store or OAuthStateStore()
        self._http_client = http_client or httpx.Client(
            timeout=httpx.Timeout(10.0, connect=5.0),
            follow_redirects=False,
        )
        self._owns_http_client = http_client is None
        self._clock = clock

    def close(self) -> None:
        if self._owns_http_client:
            self._http_client.close()

    def __enter__(self) -> ThreadsOAuthClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def build_authorization_url(self) -> str:
        state = self._state_store.create()
        parameters = urlencode(
            {
                "client_id": self._config.client_id,
                "redirect_uri": self._config.redirect_uri,
                "scope": ",".join(self._config.scopes),
                "response_type": "code",
                "state": state,
            }
        )
        return f"{AUTHORIZATION_ENDPOINT}?{parameters}"

    def complete_authorization(self, callback_url: str) -> Credentials:
        code = self._parse_callback(callback_url)
        credentials = self._exchange_code(code)
        self._credential_store.save(credentials)
        return credentials

    def _parse_callback(self, callback_url: str) -> AuthorizationCode:
        try:
            received = urlsplit(callback_url)
            expected = urlsplit(self._config.redirect_uri)
        except ValueError as exc:
            raise OAuthCallbackError("The OAuth callback URL is invalid.") from exc
        if received.fragment or (received.scheme, received.netloc, received.path) != (
            expected.scheme,
            expected.netloc,
            expected.path,
        ):
            raise OAuthCallbackError("The OAuth callback did not match the registered URI.")

        parameters = parse_qs(received.query, keep_blank_values=True, strict_parsing=False)
        if any(len(values) != 1 for values in parameters.values()):
            raise OAuthCallbackError("The OAuth callback contains duplicate parameters.")

        state_values = parameters.get("state")
        self._state_store.validate_and_consume(state_values[0] if state_values else None)

        if "error" in parameters:
            if parameters["error"][0] == "access_denied":
                raise OAuthAuthorizationDenied("Threads authorization was denied.")
            raise OAuthCallbackError("Threads returned an authorization error.")

        code_values = parameters.get("code")
        if not code_values or not code_values[0]:
            raise OAuthCallbackError("The OAuth callback did not contain an authorization code.")
        return AuthorizationCode(code_values[0])

    def _exchange_code(self, code: AuthorizationCode) -> Credentials:
        fields = {
            "client_id": self._config.client_id,
            "client_secret": self._client_secret.value,
            "grant_type": "authorization_code",
            "redirect_uri": self._config.redirect_uri,
            "code": code.value,
        }
        multipart_fields = {name: (None, value) for name, value in fields.items()}
        try:
            with self._http_client.stream(
                "POST",
                TOKEN_ENDPOINT,
                files=multipart_fields,
            ) as response:
                if response.status_code >= 400:
                    raise OAuthTokenExchangeError(
                        f"Threads rejected the token exchange (HTTP {response.status_code})."
                    )
                body = bytearray()
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > MAX_TOKEN_RESPONSE_BYTES:
                        raise OAuthTokenExchangeError(
                            "Threads returned an oversized token response."
                        )
                    body.extend(chunk)
        except httpx.TimeoutException as exc:
            raise OAuthNetworkError("The Threads token exchange timed out.") from exc
        except httpx.NetworkError as exc:
            raise OAuthNetworkError(
                "The Threads token exchange failed due to a network error."
            ) from exc
        except httpx.RequestError as exc:
            raise OAuthTokenExchangeError("The Threads token response could not be read.") from exc

        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise OAuthTokenExchangeError("Threads returned an invalid token response.") from exc
        if not isinstance(payload, dict):
            raise OAuthTokenExchangeError("Threads returned an invalid token response.")

        access_token = payload.get("access_token")
        user_id = payload.get("user_id")
        token_type = payload.get("token_type")
        if not isinstance(access_token, str) or not access_token:
            raise OAuthTokenExchangeError("Threads token response is missing an access token.")
        if isinstance(user_id, bool) or not isinstance(user_id, (str, int)):
            raise OAuthTokenExchangeError("Threads token response is missing a valid user ID.")
        if not str(user_id).isascii() or not str(user_id).isdigit():
            raise OAuthTokenExchangeError("Threads token response is missing a valid user ID.")
        if not isinstance(token_type, str) or token_type.lower() != "bearer":
            raise OAuthTokenExchangeError("Threads returned an unsupported token type.")

        expires_in = payload.get("expires_in", SHORT_LIVED_TOKEN_SECONDS)
        if isinstance(expires_in, bool) or not isinstance(expires_in, int) or expires_in <= 0:
            raise OAuthTokenExchangeError("Threads returned an invalid token lifetime.")
        expires_at = self._clock() + timedelta(seconds=expires_in)
        return Credentials(
            access_token=access_token,
            user_id=str(user_id),
            token_type=token_type.lower(),
            expires_at=expires_at,
            requested_scopes=self._config.scopes,
        )


def _validate_redirect_uri(redirect_uri: str) -> None:
    try:
        parsed = urlsplit(redirect_uri)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise OAuthConfigurationError("THREAD_TUI_REDIRECT_URI is invalid.") from exc
    if not hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise OAuthConfigurationError(
            "THREAD_TUI_REDIRECT_URI must be a registered base URI without credentials or query."
        )
    if parsed.scheme == "https":
        return
    if parsed.scheme != "http" or port is None:
        raise OAuthConfigurationError("OAuth redirect URIs must use HTTPS or loopback HTTP.")
    if hostname.lower() == "localhost":
        return
    try:
        if ipaddress.ip_address(hostname).is_loopback:
            return
    except ValueError:
        pass
    raise OAuthConfigurationError("HTTP OAuth redirects must use a loopback host.")
