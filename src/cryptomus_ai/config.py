"""Local settings for the bot. Secrets are never stored here."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment driven configuration with safe local defaults."""

    model_config = SettingsConfigDict(
        env_prefix="BOT_",
        env_file=".env",
        extra="ignore",
        frozen=True,
    )

    app_name: str = "cryptomus-ai-bot"
    host: str = "127.0.0.1"
    port: Annotated[int, Field(ge=1, le=65535)] = 8765
    trading_mode: Literal["paper", "live"] = "paper"
    http_timeout_seconds: Annotated[float, Field(gt=0)] = 3.0
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    data_dir: Path = PROJECT_DIR / "data"
    log_dir: Path = PROJECT_DIR / "logs"

    @field_validator("trading_mode", mode="after")
    @classmethod
    def reject_live_without_approval(
        cls, value: Literal["paper", "live"]
    ) -> Literal["paper", "live"]:
        # Live approval is a later feature. Fail closed until it exists.
        if value == "live":
            raise ValueError("live mode requires approval and is not wired in this scaffold")
        return value

    @field_validator("data_dir", "log_dir", mode="after")
    @classmethod
    def resolve_path(cls, value: Path) -> Path:
        return value.expanduser().resolve()

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bot.db"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
