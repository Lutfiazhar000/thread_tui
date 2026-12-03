import logging

from thread_tui.utils.logging import SecretRedactionFilter


def test_redacts_sensitive_assignments_and_bearer_tokens() -> None:
    record = logging.LogRecord(
        name="thread_tui",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=(
            "access_token=secret client_secret:private "
            "Authorization: Bearer abc.def_123 Authorization: Basic credentials"
        ),
        args=(),
        exc_info=None,
    )

    assert SecretRedactionFilter().filter(record)
    assert record.getMessage() == (
        "access_token=[REDACTED] client_secret:[REDACTED] "
        "Authorization: Bearer [REDACTED] Authorization: Basic [REDACTED]"
    )
