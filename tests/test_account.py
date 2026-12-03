import json
from pathlib import Path

import pytest

from thread_tui.auth.account import (
    AccountStateError,
    load_active_user_id,
    save_active_user_id,
)


def test_active_user_id_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "account.json"

    save_active_user_id("1234567", path=path)

    assert json.loads(path.read_text(encoding="utf-8")) == {"user_id": "1234567"}
    assert load_active_user_id(path=path, environ={}) == "1234567"


def test_environment_override_takes_precedence(tmp_path: Path) -> None:
    path = tmp_path / "account.json"
    save_active_user_id("123", path=path)

    assert (
        load_active_user_id(
            path=path,
            environ={"THREAD_TUI_USER_ID": "987654"},
        )
        == "987654"
    )


def test_missing_account_file_returns_none(tmp_path: Path) -> None:
    assert load_active_user_id(path=tmp_path / "missing.json", environ={}) is None


def test_invalid_account_state_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "account.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(AccountStateError, match="unreadable"):
        load_active_user_id(path=path, environ={})

    path.write_text('{"user_id": "abc"}', encoding="utf-8")
    with pytest.raises(AccountStateError, match="only digits"):
        load_active_user_id(path=path, environ={})

    with pytest.raises(AccountStateError, match="only digits"):
        save_active_user_id("abc", path=path)

    with pytest.raises(AccountStateError, match="must not be empty"):
        load_active_user_id(path=path, environ={"THREAD_TUI_USER_ID": " "})
