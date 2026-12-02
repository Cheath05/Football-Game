# Adapted from footsim backend/src/footsim/persistence/migrations.py @124b08b
"""Forward migrations for save databases.

Each step upgrades a database from one schema version to the next. Loading a save runs the
missing steps on its working copy (the saved file itself is untouched until the next save), so
careers survive upgrades.

Steps must be idempotent (create tables with ``checkfirst``, add a column only if it is
missing): sqlite3 commits schema changes as they run, as it opens a transaction only before a
data change, so a step that half-ran before a crash has to be safe to run again. The new
version is recorded in the transaction of the step's data changes, so those can't be applied
twice.
"""

import json
from collections.abc import Callable

from sqlalchemy import Connection, Engine

from cfbcoach.persistence.database import SchemaMismatch, read_meta
from cfbcoach.persistence.schema import SCHEMA_VERSION, WORLD_TABLES, game_meta


def _v2_world_tables(conn: Connection) -> None:
    """v2 (M1): the world's tables. A v1 database had none, so they start empty."""
    for table in WORLD_TABLES:
        table.create(conn, checkfirst=True)


# Target version -> the step that upgrades from the version before it.
MIGRATIONS: dict[int, Callable[[Connection], None]] = {
    2: _v2_world_tables,
}


def _record_version(conn: Connection, version: int) -> None:
    conn.execute(game_meta.delete().where(game_meta.c.key == "schema_version"))
    conn.execute(game_meta.insert(), [{"key": "schema_version", "value": json.dumps(version)}])


def migrate(engine: Engine) -> int:
    """Bring a database up to SCHEMA_VERSION; returns the version it started at. Running it
    again does nothing."""
    version = read_meta(engine).get("schema_version")
    # bool is an int to Python, but never a schema version
    if isinstance(version, bool) or not isinstance(version, int) or version > SCHEMA_VERSION:
        raise SchemaMismatch(
            f"database schema v{version} is newer than this build (v{SCHEMA_VERSION}) "
            "or unreadable")
    start = version
    while version < SCHEMA_VERSION:
        step = MIGRATIONS.get(version + 1)
        if step is None:
            raise SchemaMismatch(
                f"database schema v{version} can't be upgraded to v{SCHEMA_VERSION}: rebuild "
                "the world and start a new career")
        with engine.begin() as conn:
            step(conn)
            _record_version(conn, version + 1)
        version += 1
    return start
