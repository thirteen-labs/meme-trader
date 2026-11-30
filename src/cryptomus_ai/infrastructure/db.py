"""SQLite engine setup and startup migration runner."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine

from cryptomus_ai.config import Settings

PROJECT_DIR = Path(__file__).resolve().parents[3]
ALEMBIC_INI = PROJECT_DIR / "alembic.ini"
MIGRATIONS_DIR = PROJECT_DIR / "migrations"


def create_database_engine(database_url: str) -> Engine:
    """Create an engine with WAL and foreign keys enabled for SQLite."""
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine, "connect")
    def set_pragmas(dbapi_connection: object, _record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    return engine


def run_migrations(settings: Settings) -> None:
    """Apply committed migrations to the configured database."""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["database_url"] = settings.database_url
    command.upgrade(config, "head")
