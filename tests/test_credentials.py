import json
import sys
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from thread_tui.auth.credentials import (
    Credentials,
    CredentialStoreError,
    KeyringCredentialStore,
    _is_supported_secure_backend,
)


class FakeKeyringApi:
    def __init__(self) -> None:
        self.backend = type(
            "WinVaultKeyring",
            (),
            {"__module__": "keyring.backends.Windows", "priority": 5},
        )()
        self.passwords: dict[tuple[str, str], str] = {}

    def get_keyring(self) -> object:
        return self.backend

    def get_password(self, service_name: str, username: str) -> str | None:
        return self.passwords.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.passwords[(service_name, username)] = password

    def delete_password(self, service_name: str, username: str) -> None:
        self.passwords.pop((service_name, username), None)


def test_credentials_token_is_not_in_repr() -> None:
    credentials = Credentials(access_token="secret-token", user_id="123")

    assert "secret-token" not in repr(credentials)


def test_keyring_store_round_trips_and_deletes_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    keyring_api = FakeKeyringApi()
    store = KeyringCredentialStore(keyring_api)
    credentials = Credentials(
        access_token="secret-token",
        user_id="123",
        expires_at=datetime(2026, 12, 3, tzinfo=UTC),
        requested_scopes=("threads_basic", "threads_content_publish"),
    )

    store.save(credentials)
    stored_value = keyring_api.passwords[(store.SERVICE_NAME, "123")]
    assert json.loads(stored_value)["access_token"] == "secret-token"
    assert json.loads(stored_value)["requested_scopes"] == [
        "threads_basic",
        "threads_content_publish",
    ]
    assert store.load("123") == credentials

    store.delete("123")
    assert store.load("123") is None


def test_keyring_store_rejects_an_unsupported_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    insecure_backend = type(
        "Keyring",
        (),
        {"__module__": "keyring.backends.null", "priority": 1},
    )()
    keyring_api = Mock()
    keyring_api.get_keyring.return_value = insecure_backend

    with pytest.raises(CredentialStoreError, match="No supported secure credential store"):
        KeyringCredentialStore(keyring_api)


def test_linux_secret_service_is_supported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    secret_service = type(
        "Keyring",
        (),
        {"__module__": "keyring.backends.SecretService", "priority": 5},
    )()

    assert _is_supported_secure_backend(secret_service)


def test_low_priority_keyring_backend_is_not_supported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    backend = type(
        "WinVaultKeyring",
        (),
        {"__module__": "keyring.backends.Windows", "priority": 0},
    )()

    assert not _is_supported_secure_backend(backend)


def test_credentials_without_saved_scopes_remain_readable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    keyring_api = FakeKeyringApi()
    store = KeyringCredentialStore(keyring_api)
    keyring_api.passwords[(store.SERVICE_NAME, "123")] = json.dumps(
        {"access_token": "old-token", "user_id": "123", "token_type": "bearer"}
    )

    credentials = store.load("123")

    assert credentials is not None
    assert credentials.requested_scopes == ("threads_basic",)
