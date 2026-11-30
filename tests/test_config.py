from pathlib import Path

import pytest
from pydantic import ValidationError

from cryptomus_ai.config import Settings


def test_defaults_are_paper_only(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")

    assert settings.trading_mode == "paper"
    assert settings.host == "127.0.0.1"
    assert settings.http_timeout_seconds == 3.0
    assert settings.db_path == tmp_path / "data" / "bot.db"
    assert settings.database_url.startswith("sqlite:///")


def test_live_mode_is_rejected_without_approval() -> None:
    with pytest.raises(ValidationError, match="requires approval"):
        Settings(trading_mode="live")


def test_invalid_mode_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(trading_mode="sandbox")
