from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from thread_tui.auth.credentials import Credentials, CredentialStoreError
from thread_tui.auth.oauth import (
    AUTHORIZATION_ENDPOINT,
    MAX_TOKEN_RESPONSE_BYTES,
    TOKEN_ENDPOINT,
    AuthorizationCode,
    OAuthAuthorizationDenied,
    OAuthCallbackError,
    OAuthClientSecret,
    OAuthConfig,
    OAuthConfigurationError,
    OAuthNetworkError,
    OAuthStateError,
    OAuthStateStore,
    OAuthTokenExchangeError,
    ThreadsOAuthClient,
)


class MemoryCredentialStore:
    def __init__(self) -> None:
        self.credentials: Credentials | None = None

    def save(self, credentials: Credentials) -> None:
        self.credentials = credentials

    def load(self, user_id: str) -> Credentials | None:
        if self.credentials and self.credentials.user_id == user_id:
            return self.credentials
        return None

    def delete(self, user_id: str) -> None:
        if self.credentials and self.credentials.user_id == user_id:
            self.credentials = None


def make_client(
    *,
    handler: httpx.MockTransport | None = None,
    state_store: OAuthStateStore | None = None,
    credential_store: MemoryCredentialStore | None = None,
    scopes: tuple[str, ...] = ("threads_basic",),
    clock=lambda: datetime(2026, 12, 3, tzinfo=UTC),
) -> tuple[ThreadsOAuthClient, httpx.Client | None, MemoryCredentialStore]:
    config = OAuthConfig(
        client_id="123456789",
        redirect_uri="https://example.test/oauth/callback",
        scopes=scopes,
    )
    store = credential_store or MemoryCredentialStore()
    transport = httpx.Client(transport=handler) if handler is not None else None
    client = ThreadsOAuthClient(
        config,
        OAuthClientSecret("app-secret"),
        store,
        state_store=state_store,
        http_client=transport,
        clock=clock,
    )
    return client, transport, store


def test_authorization_url_requests_minimal_scope_and_random_state() -> None:
    client, transport, _ = make_client()
    try:
        first_url = client.build_authorization_url()
        first = parse_qs(urlsplit(first_url).query)
        second = parse_qs(urlsplit(client.build_authorization_url()).query)

        assert urlsplit(first_url).scheme == "https"
        assert urlsplit(first_url).netloc == urlsplit(AUTHORIZATION_ENDPOINT).netloc
        assert first["scope"] == ["threads_basic"]
        assert first["response_type"] == ["code"]
        assert first["state"][0] != second["state"][0]
        assert len(first["state"][0]) >= 40
    finally:
        client.close()
        if transport is not None:
            transport.close()


def test_oauth_config_rejects_unknown_scope_and_non_loopback_http() -> None:
    with pytest.raises(OAuthConfigurationError, match="unsupported scope"):
        OAuthConfig(
            client_id="123",
            redirect_uri="https://example.test/callback",
            scopes=("threads_basic", "threads_unknown"),
        )
    with pytest.raises(OAuthConfigurationError, match="loopback"):
        OAuthConfig(client_id="123", redirect_uri="http://example.test:8080/callback")
    with pytest.raises(OAuthConfigurationError, match="numeric"):
        OAuthConfig(client_id="١٢٣", redirect_uri="https://example.test/callback")


def test_environment_config_does_not_read_secret_from_toml() -> None:
    config = OAuthConfig.from_environment(
        {
            "THREAD_TUI_CLIENT_ID": "123",
            "THREAD_TUI_REDIRECT_URI": "http://127.0.0.1:8765/callback",
        }
    )

    assert config.scopes == ("threads_basic",)
    with pytest.raises(OAuthConfigurationError, match="THREAD_TUI_CLIENT_SECRET"):
        OAuthClientSecret.from_environment({})


def test_oauth_config_persists_only_requested_permissions() -> None:
    config = OAuthConfig.from_environment(
        {
            "THREAD_TUI_CLIENT_ID": "123",
            "THREAD_TUI_REDIRECT_URI": "https://example.test/callback",
            "THREAD_TUI_SCOPES": (
                "threads_basic,threads_content_publish,threads_manage_replies,threads_delete"
            ),
        }
    )

    assert config.scopes == (
        "threads_basic",
        "threads_content_publish",
        "threads_manage_replies",
        "threads_delete",
    )


def test_oauth_callback_state_is_single_use_and_expires() -> None:
    now = [100.0]
    state_store = OAuthStateStore(ttl_seconds=10, clock=lambda: now[0])
    state = state_store.create()
    state_store.validate_and_consume(state)
    with pytest.raises(OAuthStateError, match="already been used"):
        state_store.validate_and_consume(state)

    expired_state = state_store.create()
    now[0] += 10
    with pytest.raises(OAuthStateError, match="expired"):
        state_store.validate_and_consume(expired_state)


def test_callback_rejects_wrong_redirect_and_state() -> None:
    client, transport, _ = make_client()
    try:
        state = client.build_authorization_url()
        state_value = parse_qs(urlsplit(state).query)["state"][0]
        with pytest.raises(OAuthCallbackError, match="did not match the registered URI"):
            client.complete_authorization(
                f"https://attacker.test/oauth/callback?state={state_value}&code=abc"
            )
        with pytest.raises(OAuthStateError, match="did not match"):
            client.complete_authorization(
                "https://example.test/oauth/callback?state=wrong&code=abc"
            )
    finally:
        client.close()
        if transport is not None:
            transport.close()


def test_callback_denial_is_reported_without_echoing_provider_description() -> None:
    client, transport, _ = make_client()
    try:
        state = parse_qs(urlsplit(client.build_authorization_url()).query)["state"][0]
        with pytest.raises(OAuthAuthorizationDenied, match="authorization was denied") as error:
            client.complete_authorization(
                "https://example.test/oauth/callback?"
                f"state={state}&error=access_denied&error_description=private+detail"
            )
        assert "private detail" not in str(error.value)
    finally:
        client.close()
        if transport is not None:
            transport.close()


def test_callback_rejects_duplicate_state_and_code() -> None:
    client, transport, _ = make_client()
    try:
        state = parse_qs(urlsplit(client.build_authorization_url()).query)["state"][0]
        with pytest.raises(OAuthCallbackError, match="duplicate parameters"):
            client.complete_authorization(
                f"https://example.test/oauth/callback?state={state}&code=one&code=two"
            )
    finally:
        client.close()
        if transport is not None:
            transport.close()


def test_token_exchange_uses_official_multipart_fields_and_stores_token() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "access_token": "THQVJ-secret",
                "token_type": "bearer",
                "user_id": 987654,
            },
        )

    client, transport, store = make_client(
        handler=httpx.MockTransport(handler),
        scopes=("threads_basic", "threads_content_publish", "threads_manage_replies"),
    )
    try:
        state = parse_qs(urlsplit(client.build_authorization_url()).query)["state"][0]
        credentials = client.complete_authorization(
            f"https://example.test/oauth/callback?state={state}&code=one-use-code"
        )

        assert len(requests) == 1
        assert requests[0].method == "POST"
        assert str(requests[0].url) == TOKEN_ENDPOINT
        assert requests[0].headers["content-type"].startswith("multipart/form-data;")
        body = requests[0].read().decode()
        for field in ("client_id", "client_secret", "grant_type", "redirect_uri", "code"):
            assert f'name="{field}"' in body
        assert credentials.user_id == "987654"
        assert credentials.expires_at == datetime(2026, 12, 3, 1, tzinfo=UTC)
        assert credentials.requested_scopes == (
            "threads_basic",
            "threads_content_publish",
            "threads_manage_replies",
        )
        assert store.credentials == credentials
        assert "THQVJ-secret" not in repr(credentials)
    finally:
        client.close()
        if transport is not None:
            transport.close()


@pytest.mark.parametrize(
    "payload",
    [
        {"access_token": "", "token_type": "bearer", "user_id": "1"},
        {"access_token": "token", "token_type": "mac", "user_id": "1"},
        {"access_token": "token", "token_type": "bearer", "user_id": "bad"},
        {"access_token": "token", "token_type": "bearer", "user_id": "1", "expires_in": -1},
    ],
)
def test_token_exchange_rejects_invalid_payload(payload: dict[str, object]) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    client, transport, _ = make_client(handler=httpx.MockTransport(handler))
    try:
        with pytest.raises(OAuthTokenExchangeError):
            client._exchange_code(AuthorizationCode("code"))
    finally:
        client.close()
        if transport is not None:
            transport.close()


def test_token_exchange_rejects_oversized_response() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * (MAX_TOKEN_RESPONSE_BYTES + 1))

    client, transport, _ = make_client(handler=httpx.MockTransport(handler))
    try:
        with pytest.raises(OAuthTokenExchangeError, match="oversized"):
            client._exchange_code(AuthorizationCode("code"))
    finally:
        client.close()
        if transport is not None:
            transport.close()


def test_token_exchange_rejects_non_json_response() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    client, transport, _ = make_client(handler=httpx.MockTransport(handler))
    try:
        with pytest.raises(OAuthTokenExchangeError, match="invalid token response"):
            client._exchange_code(AuthorizationCode("code"))
    finally:
        client.close()
        if transport is not None:
            transport.close()


def test_token_exchange_rejects_http_error_without_echoing_body() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error_message": "client_secret=private"})

    client, transport, _ = make_client(handler=httpx.MockTransport(handler))
    try:
        with pytest.raises(OAuthTokenExchangeError, match="HTTP 400") as error:
            client._exchange_code(AuthorizationCode("code"))
        assert "private" not in str(error.value)
    finally:
        client.close()
        if transport is not None:
            transport.close()


@pytest.mark.parametrize(
    "network_exception",
    [httpx.ConnectError("token=secret"), httpx.ReadTimeout("token=secret")],
)
def test_token_exchange_network_errors_are_safe(
    network_exception: httpx.RequestError,
) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise network_exception

    client, transport, _ = make_client(handler=httpx.MockTransport(handler))
    try:
        with pytest.raises(OAuthNetworkError) as error:
            client._exchange_code(AuthorizationCode("code"))
        assert "secret" not in str(error.value)
    finally:
        client.close()
        if transport is not None:
            transport.close()


def test_failed_credential_storage_surfaces_after_exchange() -> None:
    class FailedStore(MemoryCredentialStore):
        def save(self, _: Credentials) -> None:
            raise CredentialStoreError("secure store unavailable")

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"access_token": "secret", "token_type": "bearer", "user_id": "123"},
        )

    store = FailedStore()
    client, transport, _ = make_client(
        handler=httpx.MockTransport(handler),
        credential_store=store,
    )
    try:
        state = parse_qs(urlsplit(client.build_authorization_url()).query)["state"][0]
        with pytest.raises(CredentialStoreError, match="secure store unavailable"):
            client.complete_authorization(
                f"https://example.test/oauth/callback?state={state}&code=code"
            )
    finally:
        client.close()
        if transport is not None:
            transport.close()
