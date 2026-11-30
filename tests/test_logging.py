import logging
from pathlib import Path

import pytest

from cryptomus_ai.logging import configure_logging, redact_secrets


def test_secret_values_are_redacted() -> None:
    event = {"event": "adapter_called", "api_key": "abc123", "wallet": "public-key"}

    result = redact_secrets(None, "info", event)

    assert result["api_key"] == "***REDACTED***"
    assert result["wallet"] == "public-key"


def test_stdlib_records_are_rendered(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(tmp_path, "INFO")

    logging.getLogger("third-party").info("foreign_event")

    output = capsys.readouterr().out
    assert "foreign_event" in output
