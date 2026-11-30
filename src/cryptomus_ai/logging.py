"""JSON structured logging with secret redaction."""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import structlog

REDACTED_KEYS = (
    "api_key",
    "authorization",
    "mnemonic",
    "password",
    "private_key",
    "secret",
    "token",
)


def redact_secrets(
    _logger: Any,
    _method: str,
    event_dict: dict[str, Any],
) -> dict[str, Any]:
    """Replace values of secret-looking fields before anything is rendered."""
    for key in event_dict:
        if any(marker in key.lower() for marker in REDACTED_KEYS):
            event_dict[key] = "***REDACTED***"
    return event_dict


def _shared_processors() -> list[Any]:
    """Processors safe for both structlog events and foreign stdlib records."""
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        redact_secrets,
    ]


def configure_logging(log_dir: Path, level: str) -> None:
    """Write JSON logs to a rotating file and mirror them to stdout."""
    log_dir.mkdir(parents=True, exist_ok=True)
    shared = _shared_processors()
    formatter = structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(),
        ],
        foreign_pre_chain=shared,
    )

    file_handler = RotatingFileHandler(
        log_dir / "bot.jsonl",
        maxBytes=5_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers = [file_handler, console_handler]
    root_logger.setLevel(level)

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *shared,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
