from pathlib import Path

import pytest

from thread_tui.config.settings import Settings, SettingsError, load_settings


def test_loads_default_settings_when_config_is_missing(tmp_path: Path) -> None:
    settings = load_settings(tmp_path / "missing.toml", environ={})

    assert settings == Settings(page_size=20, cache_ttl_seconds=300)


def test_loads_toml_and_applies_environment_overrides(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text("page_size = 10\ncache_ttl_seconds = 60\n", encoding="utf-8")

    settings = load_settings(
        config_path,
        environ={"THREAD_TUI_PAGE_SIZE": "35"},
    )

    assert settings == Settings(page_size=35, cache_ttl_seconds=60)


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        ("page_size = true\n", "page_size must be an integer"),
        ("page_size = 101\n", "page_size must be between 1 and 100"),
        ("unknown = 1\n", "Unknown setting"),
        ("page_size = [\n", "Invalid TOML"),
    ],
)
def test_rejects_invalid_toml_settings(
    tmp_path: Path,
    contents: str,
    message: str,
) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(contents, encoding="utf-8")

    with pytest.raises(SettingsError, match=message):
        load_settings(config_path, environ={})


def test_rejects_non_utf8_toml(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_bytes(b"\xff")

    with pytest.raises(SettingsError, match="Invalid TOML"):
        load_settings(config_path, environ={})


def test_rejects_invalid_environment_override() -> None:
    with pytest.raises(SettingsError, match="THREAD_TUI_PAGE_SIZE must be an integer"):
        load_settings(environ={"THREAD_TUI_PAGE_SIZE": "many"})


def test_loads_api_base_url_from_config_and_environment(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text('api_base_url = "https://graph.threads.com/v1.0/"\n', encoding="utf-8")

    settings = load_settings(config_path, environ={})
    assert settings.api_base_url == "https://graph.threads.com/v1.0"

    overridden = load_settings(
        config_path,
        environ={"THREAD_TUI_API_BASE_URL": "https://proxy.example.test/threads/"},
    )
    assert overridden.api_base_url == "https://proxy.example.test/threads"


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("http://graph.threads.com/v1.0", "HTTPS URL"),
        ("https://user:pass@graph.threads.com/v1.0", "without credentials"),
        ("https://graph.threads.com/v1.0?x=1", "without credentials"),
        ("https://graph.threads.com/v1.0#fragment", "without credentials"),
        ("", "non-empty HTTPS URL"),
    ],
)
def test_rejects_invalid_api_base_url(value: str, message: str) -> None:
    with pytest.raises(SettingsError, match=message):
        load_settings(environ={"THREAD_TUI_API_BASE_URL": value})
