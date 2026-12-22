# Adapted from footsim backend/src/footsim/persistence/database.py @124b08b
"""SQLite engine creation with the pragmas every connection needs, and the game's metadata."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.pool import ConnectionPoolEntry

from cfbcoach.persistence.schema import BULK, SCHEMA_VERSION, game_meta, metadata

# A database is compacted when its free pages are at least this share of it, and this many.
FREE_SHARE = 0.20
FREE_PAGES = 1000  # 4 MB


def _set_pragmas(dbapi_conn: DBAPIConnection, _record: ConnectionPoolEntry) -> None:
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.execute("PRAGMA synchronous = NORMAL")
    # Never run SQL functions embedded in schema objects of a possibly shared save.
    cursor.execute("PRAGMA trusted_schema = OFF")
    cursor.close()


def open_database(path: Path) -> Engine:
    # The API serves requests from a thread pool; SQLAlchemy's pool hands each connection to
    # one thread at a time, so sqlite3's same-thread check can be relaxed.
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    event.listen(engine, "connect", _set_pragmas)
    return engine


def compact(path: Path) -> bool:
    """Give a database's free pages back (``VACUUM``) when they are worth it: a rollover deletes
    a season's game lines, and SQLite keeps their room in the file, which every save, autosave and
    undo backup then copies. The game may have the database open (it is in WAL mode, so readers
    carry on); if it can't be done now it is left for the next save. True when it was."""
    with closing(sqlite3.connect(path, isolation_level=None, timeout=1.0)) as db:
        try:
            pages = int(db.execute("PRAGMA page_count").fetchone()[0])
            free = int(db.execute("PRAGMA freelist_count").fetchone()[0])
            if free < FREE_PAGES or free < FREE_SHARE * pages:
                return False
            db.execute("PRAGMA temp_store = MEMORY")  # no temporary file: a phone may refuse one
            db.execute("VACUUM")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # the file itself shrinks now
        except sqlite3.Error:
            return False
    return True


def create_database(path: Path) -> Engine:
    """Create a new, empty database file with the current schema."""
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = open_database(path)
    metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(game_meta.insert(), [{"key": "schema_version", "value": str(SCHEMA_VERSION)}])
    return engine


class SchemaMismatch(Exception):
    pass


def check_schema(engine: Engine) -> None:
    """Refuse databases written by a different schema version (after migrating, there should
    be none)."""
    version = read_meta(engine).get("schema_version")
    if version != SCHEMA_VERSION:
        raise SchemaMismatch(
            f"database schema v{version}, this build needs v{SCHEMA_VERSION}: "
            "rebuild the world and start a new career"
        )


def write_meta(engine: Engine, values: dict[str, Any]) -> None:
    with engine.begin() as conn:
        for key, value in values.items():
            conn.execute(game_meta.delete().where(game_meta.c.key == key))
            conn.execute(game_meta.insert(), [{"key": key, "value": json.dumps(value)}])


def read_meta(engine: Engine) -> dict[str, Any]:
    with engine.connect() as conn:
        rows = conn.execute(select(game_meta.c.key, game_meta.c.value)
                            .where(game_meta.c.key.not_like(f"{BULK}%"))).all()
    return {key: json.loads(value) for key, value in rows}
