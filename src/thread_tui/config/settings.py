import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from platformdirs import user_config_path

DEFAULT_PAGE_SIZE = 20
DEFAULT_CACHE_TTL_SECONDS = 300
DEFAULT_API_BASE_URL = "https://graph.threads.com/v1.0"
MAX_PAGE_SIZE = 100
MAX_CACHE_TTL_SECONDS = 86400


class SettingsError(ValueError):
    """Raised when a configuration value is invalid."""


@dataclass(frozen=True, slots=True)
class Settings:
    page_size: int = DEFAULT_PAGE_SIZE
    cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS
    api_base_url: str = DEFAULT_API_BASE_URL


def load_settings(
    config_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Settings:
    environment = os.environ if environ is None else environ
    selected_path = config_path or _environment_config_path(environment)
    if selected_path is None:
        selected_path = user_config_path("thread_tui", appauthor=False) / "config.toml"

    values = _read_config(selected_path)
    _reject_unknown_keys(values, selected_path)

    page_size = _setting_value(
        "page_size",
        values,
        environment,
        default=DEFAULT_PAGE_SIZE,
        minimum=1,
        maximum=MAX_PAGE_SIZE,
    )
    cache_ttl_seconds = _setting_value(
        "cache_ttl_seconds",
        values,
        environment,
        default=DEFAULT_CACHE_TTL_SECONDS,
        minimum=0,
        maximum=MAX_CACHE_TTL_SECONDS,
    )
    api_base_url = _api_base_url_setting(values, environment)
    return Settings(
        page_size=page_size,
        cache_ttl_seconds=cache_ttl_seconds,
        api_base_url=api_base_url,
    )


def _environment_config_path(environ: Mapping[str, str]) -> Path | None:
    raw_path = environ.get("THREAD_TUI_CONFIG")
    if raw_path is None:
        return None
    if not raw_path.strip():
        raise SettingsError("THREAD_TUI_CONFIG must not be empty.")
    return Path(raw_path).expanduser()


def _read_config(config_path: Path) -> dict[str, object]:
    try:
        with config_path.open("rb") as config_file:
            values = tomllib.load(config_file)
    except FileNotFoundError:
        return {}
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise SettingsError(f"Invalid TOML in {config_path}: {exc}") from exc

    if not isinstance(values, dict):
        raise SettingsError(f"Configuration in {config_path} must be a TOML table.")
    return values


def _reject_unknown_keys(values: dict[str, object], config_path: Path) -> None:
    unknown_keys = values.keys() - {"page_size", "cache_ttl_seconds", "api_base_url"}
    if unknown_keys:
        names = ", ".join(sorted(unknown_keys))
        raise SettingsError(f"Unknown setting(s) in {config_path}: {names}.")


def _setting_value(
    name: str,
    values: dict[str, object],
    environ: Mapping[str, str],
    *,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    environment_name = f"THREAD_TUI_{name.upper()}"
    if environment_name in environ:
        raw_value: object = environ[environment_name]
        try:
            parsed_value = int(str(raw_value))
        except ValueError as exc:
            raise SettingsError(f"{environment_name} must be an integer.") from exc
    else:
        config_value = values.get(name, default)
        if isinstance(config_value, bool) or not isinstance(config_value, int):
            raise SettingsError(f"{name} must be an integer.")
        parsed_value = config_value

    if not minimum <= parsed_value <= maximum:
        raise SettingsError(f"{name} must be between {minimum} and {maximum}.")
    return parsed_value


def _api_base_url_setting(
    values: dict[str, object],
    environ: Mapping[str, str],
) -> str:
    environment_name = "THREAD_TUI_API_BASE_URL"
    if environment_name in environ:
        raw_value: object = environ[environment_name]
    else:
        raw_value = values.get("api_base_url", DEFAULT_API_BASE_URL)
    if not isinstance(raw_value, str) or not raw_value.strip():
        raise SettingsError("api_base_url must be a non-empty HTTPS URL.")
    return _validated_api_base_url(raw_value)


def _validated_api_base_url(value: str) -> str:
    try:
        parsed = urlsplit(value.strip())
    except ValueError as exc:
        raise SettingsError("api_base_url must be a valid HTTPS URL.") from exc
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise SettingsError(
            "api_base_url must be an HTTPS URL without credentials, query, or fragment."
        )
    return value.strip().rstrip("/")
