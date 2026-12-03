from __future__ import annotations

import json
import platform
import re
from dataclasses import asdict, dataclass

from thread_tui import __version__

_URL = re.compile(r"(?i)\bhttps?://[^\s<>\"']+")
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(access_token|refresh_token|client_secret|authorization_code|code|"
    r"password|secret|token)\b(\s*[=:]\s*)(?:\"[^\"]*\"|'[^']*'|[^&\s,;]+)"
)
_PRIVATE_ASSIGNMENT = re.compile(
    r"(?i)\b(post_text|reply_text|text|caption|content|private_content|message)\b"
    r"(\s*[=:]\s*)(?:\"[^\"]*\"|'[^']*'|[^\r\n]+)"
)
_AUTHORIZATION = re.compile(r"(?i)\b(Bearer|Basic)\s+\S+")
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")
_QUOTED_VALUE = re.compile(r"(['\"])[^'\"]{2,}\1")
MAX_ERROR_DETAIL_LENGTH = 1000


@dataclass(frozen=True, slots=True)
class DiagnosticReport:
    app_version: str
    python_version: str
    operating_system: str
    error_detail: str | None


def sanitize_diagnostic_error(error: str) -> str:
    value = _CONTROL_CHARACTERS.sub(" ", error)
    value = _URL.sub("[URL REDACTED]", value)
    value = _SECRET_ASSIGNMENT.sub(r"\1\2[REDACTED]", value)
    value = _PRIVATE_ASSIGNMENT.sub(r"\1\2[REDACTED]", value)
    value = _AUTHORIZATION.sub(r"\1 [REDACTED]", value)
    value = _QUOTED_VALUE.sub("[REDACTED]", value)
    return value[:MAX_ERROR_DETAIL_LENGTH]


def create_diagnostic_report(error: str | None = None) -> DiagnosticReport:
    return DiagnosticReport(
        app_version=__version__,
        python_version=platform.python_version(),
        operating_system=platform.platform(),
        error_detail=None if error is None else sanitize_diagnostic_error(error),
    )


def diagnostic_report_json(error: str | None = None) -> str:
    return json.dumps(asdict(create_diagnostic_report(error)), indent=2) + "\n"
