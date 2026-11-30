"""SQLite engine setup and startup migration runner."""

from pathlib import Path

from alembic import command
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
        cursor.execute("PRAGMA synchronous=FULL")
        cursor.close()

    return engine


def run_migrations(settings: Settings) -> None:
    """Apply committed migrations under a lock and fail closed on unsafe state."""
    from cryptomus_ai.infrastructure.migration_guard import (
        assert_safe_migration_state,
        build_migration_config,
        migration_lock,
    )
    from cryptomus_ai.infrastructure.repair import repair_current_state

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    with migration_lock(settings):
        assert_safe_migration_state(settings)
        command.upgrade(build_migration_config(settings), "head")
        assert_safe_migration_state(settings)
        repair_current_state(settings)
