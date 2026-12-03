import logging
import re
from logging.handlers import RotatingFileHandler

from platformdirs import user_log_path

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(access_token|refresh_token|client_secret|authorization_code|password)"
    r"(\s*[=:]\s*)([^&\s,;]+)"
)
_BEARER_TOKEN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")


class SecretRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        message = _SECRET_ASSIGNMENT.sub(r"\1\2[REDACTED]", message)
        message = _BEARER_TOKEN.sub("Bearer [REDACTED]", message)
        record.msg = message
        record.args = ()
        return True


def setup_logging() -> None:
    log_path = user_log_path("thread_tui", appauthor=False) / "thread_tui.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("thread_tui")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    handler = RotatingFileHandler(
        log_path,
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    handler.addFilter(SecretRedactionFilter())
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(handler)
