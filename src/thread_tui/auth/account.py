from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

from platformdirs import user_config_path

ACCOUNT_FILENAME = "account.json"
ACCOUNT_ENVIRONMENT_VARIABLE = "THREAD_TUI_USER_ID"


class AccountStateError(RuntimeError):
    """Raised when the active-account pointer cannot be read or written."""


def account_state_path() -> Path:
    return user_config_path("thread_tui", appauthor=False) / ACCOUNT_FILENAME


def save_active_user_id(user_id: str, *, path: Path | None = None) -> None:
    validated = _validated_user_id(user_id)
    target = path or account_state_path()
    temporary = target.with_name(f"{target.name}.tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps({"user_id": validated}, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(temporary, target)
    except OSError as exc:
        raise AccountStateError(
            "Could not save the active account ID. Set THREAD_TUI_USER_ID instead."
        ) from exc


def load_active_user_id(
    *,
    path: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> str | None:
    environment = os.environ if environ is None else environ
    override = environment.get(ACCOUNT_ENVIRONMENT_VARIABLE)
    if override is not None:
        if not override.strip():
            raise AccountStateError(f"{ACCOUNT_ENVIRONMENT_VARIABLE} must not be empty.")
        return _validated_user_id(override)

    source = path or account_state_path()
    try:
        payload: object = json.loads(source.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise AccountStateError(
            "The active account file is unreadable. Run `thread-tui login` again."
        ) from exc
    if not isinstance(payload, dict):
        raise AccountStateError("The active account file is invalid. Run `thread-tui login` again.")
    value = payload.get("user_id")
    if not isinstance(value, str):
        raise AccountStateError("The active account file is invalid. Run `thread-tui login` again.")
    return _validated_user_id(value)


def _validated_user_id(user_id: str) -> str:
    value = user_id.strip()
    if not value.isascii() or not value.isdigit():
        raise AccountStateError("A Threads user ID must contain only digits.")
    return value
