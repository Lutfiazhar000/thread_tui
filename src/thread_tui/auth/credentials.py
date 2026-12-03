import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

import keyring
from keyring.errors import KeyringError, PasswordDeleteError


class CredentialStoreError(RuntimeError):
    """Raised when credentials cannot be safely read or stored."""


@dataclass(frozen=True, slots=True)
class Credentials:
    access_token: str = field(repr=False)
    user_id: str
    token_type: str = "bearer"
    expires_at: datetime | None = None
    requested_scopes: tuple[str, ...] = ("threads_basic",)

    def __post_init__(self) -> None:
        if not self.access_token.strip():
            raise ValueError("Access token must not be empty.")
        if not self.user_id.isascii() or not self.user_id.isdigit():
            raise ValueError("Threads user ID must contain only digits.")
        if self.token_type.lower() != "bearer":
            raise ValueError("Only bearer access tokens are supported.")
        if self.expires_at is not None and self.expires_at.utcoffset() is None:
            raise ValueError("Credential expiry must be timezone-aware.")
        if "threads_basic" not in self.requested_scopes:
            raise ValueError("Requested scopes must include threads_basic.")
        if len(set(self.requested_scopes)) != len(self.requested_scopes):
            raise ValueError("Requested scopes must not contain duplicates.")


class KeyringApi(Protocol):
    def get_keyring(self) -> object: ...

    def get_password(self, service_name: str, username: str) -> str | None: ...

    def set_password(self, service_name: str, username: str, password: str) -> None: ...

    def delete_password(self, service_name: str, username: str) -> None: ...


class CredentialStore(Protocol):
    def save(self, credentials: Credentials) -> None: ...

    def load(self, user_id: str) -> Credentials | None: ...

    def delete(self, user_id: str) -> None: ...


class KeyringCredentialStore:
    SERVICE_NAME = "thread_tui"

    def __init__(self, keyring_api: KeyringApi = keyring) -> None:
        self._keyring = keyring_api
        backend = keyring_api.get_keyring()
        if not _is_supported_secure_backend(backend):
            raise CredentialStoreError(
                "No supported secure credential store is available. "
                "Configure Windows Credential Locker or a Linux Secret Service/KWallet backend."
            )

    def save(self, credentials: Credentials) -> None:
        payload = {
            "access_token": credentials.access_token,
            "user_id": credentials.user_id,
            "token_type": credentials.token_type,
            "expires_at": credentials.expires_at.isoformat() if credentials.expires_at else None,
            "requested_scopes": credentials.requested_scopes,
        }
        try:
            self._keyring.set_password(
                self.SERVICE_NAME,
                credentials.user_id,
                json.dumps(payload, separators=(",", ":")),
            )
        except KeyringError as exc:
            raise CredentialStoreError("Could not save credentials to the OS keyring.") from exc

    def load(self, user_id: str) -> Credentials | None:
        try:
            payload = self._keyring.get_password(self.SERVICE_NAME, user_id)
        except KeyringError as exc:
            raise CredentialStoreError("Could not read credentials from the OS keyring.") from exc
        if payload is None:
            return None

        try:
            value = json.loads(payload)
            if not isinstance(value, dict) or value.get("user_id") != user_id:
                raise ValueError
            expires_at = value.get("expires_at")
            requested_scopes = value.get("requested_scopes", ("threads_basic",))
            if not isinstance(requested_scopes, list | tuple) or not all(
                isinstance(scope, str) for scope in requested_scopes
            ):
                raise ValueError
            return Credentials(
                access_token=_required_string(value, "access_token"),
                user_id=_required_string(value, "user_id"),
                token_type=_required_string(value, "token_type"),
                expires_at=datetime.fromisoformat(expires_at) if expires_at else None,
                requested_scopes=tuple(requested_scopes),
            )
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise CredentialStoreError(
                "Stored credentials are invalid. Disconnect the account and authorize again."
            ) from exc

    def delete(self, user_id: str) -> None:
        try:
            self._keyring.delete_password(self.SERVICE_NAME, user_id)
        except PasswordDeleteError:
            return
        except KeyringError as exc:
            raise CredentialStoreError("Could not remove credentials from the OS keyring.") from exc


def _required_string(payload: Mapping[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError
    return value


def _is_supported_secure_backend(backend: object) -> bool:
    backend_type = type(backend)
    identity = (backend_type.__module__, backend_type.__name__)
    supported: dict[str, set[tuple[str, str]]] = {
        "win32": {("keyring.backends.Windows", "WinVaultKeyring")},
        "linux": {
            ("keyring.backends.SecretService", "Keyring"),
            ("keyring.backends.libsecret", "Keyring"),
            ("keyring.backends.kwallet", "DBusKeyring"),
            ("keyring.backends.kwallet", "DBusKeyringKWallet4"),
        },
    }
    return (
        sys.platform in supported
        and identity in supported[sys.platform]
        and getattr(backend, "priority", 0) > 0
    )
