"""Fail closed migration checks and the startup migration lock."""

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from cryptomus_ai.config import Settings
from cryptomus_ai.domain.data_model import MigrationError

LOCK_FILENAME = "migration.lock"
LOCK_TIMEOUT_SECONDS = 30.0
LOCK_POLL_SECONDS = 0.05


def build_migration_config(settings: Settings) -> Config:
    """Build an Alembic config bound to the configured database."""
    from cryptomus_ai.infrastructure.db import ALEMBIC_INI, MIGRATIONS_DIR

    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["database_url"] = settings.database_url
    return config


def _current_revisions(settings: Settings) -> set[str]:
    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            if not inspect(connection).has_table("alembic_version"):
                return set()
            rows = connection.execute(text("SELECT version_num FROM alembic_version"))
            return {row[0] for row in rows if row[0] is not None}
    finally:
        engine.dispose()


def assert_safe_migration_state(settings: Settings) -> str:
    """Require exactly one head, known revisions, and no pending revision."""
    script = ScriptDirectory.from_config(build_migration_config(settings))
    heads = script.get_heads()
    if len(heads) != 1:
        raise MigrationError(f"expected one migration head, found {len(heads)}")

    known = {revision.revision for revision in script.walk_revisions()}
    revisions = _current_revisions(settings)
    unknown = revisions - known
    if unknown:
        raise MigrationError(f"unknown migration revision: {sorted(unknown)[0]}")

    if revisions and revisions != {heads[0]}:
        raise MigrationError("database has a pending migration revision")
    return heads[0]


@contextmanager
def migration_lock(settings: Settings) -> Iterator[Path]:
    """Hold an exclusive startup lock or fail after the bounded timeout."""
    lock_path = settings.data_dir / LOCK_FILENAME
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
    while True:
        try:
            descriptor = os.open(
                lock_path,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            )
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise MigrationError("migration lock timeout") from None
            time.sleep(LOCK_POLL_SECONDS)
    try:
        os.write(descriptor, str(os.getpid()).encode("utf-8"))
        yield lock_path
    finally:
        os.close(descriptor)
        lock_path.unlink(missing_ok=True)
