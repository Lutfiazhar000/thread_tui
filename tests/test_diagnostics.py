import json

from thread_tui.cli import export_diagnostics
from thread_tui.diagnostics import (
    MAX_ERROR_DETAIL_LENGTH,
    create_diagnostic_report,
    diagnostic_report_json,
    sanitize_diagnostic_error,
)


def test_sanitizer_redacts_credentials_urls_and_private_content() -> None:
    raw_error = (
        "access_token=top-secret client_secret:client-secret "
        "Authorization: Bearer bearer-secret code=auth-code "
        "text=private post content with spaces"
    )

    sanitized = sanitize_diagnostic_error(raw_error)

    assert "top-secret" not in sanitized
    assert "client-secret" not in sanitized
    assert "bearer-secret" not in sanitized
    assert "auth-code" not in sanitized
    assert "private post content" not in sanitized
    assert "[REDACTED]" in sanitized


def test_sanitizer_redacts_urls_and_query_parameters() -> None:
    sanitized = sanitize_diagnostic_error(
        "Request failed: https://example.test/threads/123?token=url-secret"
    )

    assert "url-secret" not in sanitized
    assert "[URL REDACTED]" in sanitized


def test_sanitizer_limits_length_and_removes_control_characters() -> None:
    sanitized = sanitize_diagnostic_error("line\n" + ("x" * (MAX_ERROR_DETAIL_LENGTH + 10)))

    assert "\n" not in sanitized
    assert len(sanitized) == MAX_ERROR_DETAIL_LENGTH


def test_diagnostics_export_contains_environment_and_sanitized_error(tmp_path) -> None:
    output = tmp_path / "diagnostics.json"

    assert export_diagnostics(output, "access_token=secret text=private text") == 0

    report = json.loads(output.read_text(encoding="utf-8"))
    assert set(report) == {
        "app_version",
        "python_version",
        "operating_system",
        "error_detail",
    }
    assert report["error_detail"] is not None
    assert "secret" not in report["error_detail"]
    assert "private text" not in report["error_detail"]


def test_diagnostics_output_never_overwrites_existing_file(tmp_path) -> None:
    output = tmp_path / "diagnostics.json"
    output.write_text("existing", encoding="utf-8")

    assert export_diagnostics(output, None) == 2
    assert output.read_text(encoding="utf-8") == "existing"


def test_diagnostic_report_json_without_error_has_no_error_detail() -> None:
    report = json.loads(diagnostic_report_json())

    assert report["error_detail"] is None
    assert create_diagnostic_report().error_detail is None
