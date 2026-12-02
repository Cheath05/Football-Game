# Adapted from footsim backend/src/footsim/api/session.py @124b08b
"""The career open on this server. One player, one session per process (kept on
``app.state.session``): no accounts."""

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import ConnectionPoolEntry, QueuePool

from cfbcoach.core.paths import data_dir, saves_dir
from cfbcoach.persistence.database import check_schema, open_database
from cfbcoach.persistence.migrations import migrate
from cfbcoach.persistence.saves import SaveManager


class NoCareer(Exception):
    pass


class NoWorld(Exception):
    """There's no world to browse: no career is loaded and the base world isn't built (or can't
    be read)."""


NOT_BUILT = "the world isn't built yet: run cfbcoach build-world"

# What identifies a version of the base world on disk: its inode, size and modification time,
# and the size of a write-ahead log beside it (a writer that hasn't finished, or crashed).
_Signature = tuple[int, int, int, int]


def _signature(path: Path) -> _Signature:
    """``FileNotFoundError`` when the world itself isn't there; a log that comes and goes is 0."""
    stat = path.stat()
    try:
        wal = Path(f"{path}-wal").stat().st_size
    except FileNotFoundError:
        wal = 0
    return (stat.st_ino, stat.st_size, stat.st_mtime_ns, wal)


def _read_only_pragmas(dbapi_conn: DBAPIConnection, _record: ConnectionPoolEntry) -> None:
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA query_only = ON")
    cursor.execute("PRAGMA trusted_schema = OFF")  # never run SQL embedded in a shared file
    cursor.close()


def open_read_only(path: Path, immutable: bool = True) -> Engine:
    """A read-only view of a database that never writes to it or beside it. ``immutable``
    also tells SQLite the file won't change, so it takes no locks and makes no -wal or -shm
    files (a read-only connection could never clean them up); the session reopens the file when
    it does change. Without it (a write-ahead log is beside the file, so a writer is at work or
    left one behind), SQLite reads through the log and its locks as usual."""
    uri = f"{path.resolve().as_uri()}?mode=ro{'&immutable=1' if immutable else ''}"
    engine = create_engine(
        "sqlite://",
        creator=lambda: sqlite3.connect(uri, uri=True, check_same_thread=False),
        poolclass=QueuePool,  # a file, shared by the API's threads (not an in-memory database)
    )
    event.listen(engine, "connect", _read_only_pragmas)
    return engine


class CareerSession:
    """Starting a career (``new_career``) arrives in M3, when there is a world to pick a school
    from; until then a career can only be loaded from a slot that already has one.

    The pages browse the world either way: the loaded career's, else the base world, opened read
    only and kept open until the file changes (``read_world``)."""

    def __init__(self, saves_root: Path, base_world: Path, keep_backups: int = 5) -> None:
        self.saves = SaveManager(saves_root, keep_backups=keep_backups)
        self.base_world = base_world
        self.slot: int | None = None
        self._engine: Engine | None = None
        self._base: Engine | None = None
        self._base_signature: _Signature | None = None
        # Writes are serialised; SQLite has one writer anyway.
        self.lock = threading.RLock()

    @property
    def busy(self) -> bool:
        """A game is being watched or simulated, so the career mustn't be swapped out. Nothing
        runs in the background yet."""
        return False

    @property
    def active(self) -> bool:
        return self._engine is not None

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            raise NoCareer("no career loaded")
        return self._engine

    def _open(self, slot: int, working: Path) -> None:
        engine = open_database(working)
        try:
            migrate(engine)  # the working copy only; the save file changes on the next save
            check_schema(engine)
        except Exception:
            engine.dispose()
            raise
        self.close()  # only now: a career that fails to open leaves the open one be
        self._engine = engine
        self.slot = slot

    def load(self, slot: int, autosave: bool = False) -> None:
        """Load the save (or autosave) in ``slot``. If that fails, a career open in another
        slot stays open."""
        with self.lock:
            if self.slot == slot:
                self.close()  # its working copy is about to be replaced
            working = self.saves.load(slot, autosave=autosave)
            self._open(slot, working)

    def delete(self, slot: int) -> None:
        """Delete the career in ``slot``; if it's the one being played, it's closed first."""
        with self.lock:
            if self.slot == slot:
                self.close()
            self.saves.delete(slot)

    def save(self) -> None:
        with self.lock:
            if self.slot is None:
                raise NoCareer("no career loaded")
            self.saves.save(self.slot)

    def autosave(self) -> None:
        with self.lock:
            if self.slot is not None:
                self.saves.autosave(self.slot)

    def close(self) -> None:
        with self.lock:
            if self._engine is not None:
                self._engine.dispose()
            self._engine = None
            self.slot = None

    @contextmanager
    def read(self) -> Iterator[Connection]:
        with self.engine.connect() as conn:
            yield conn

    @contextmanager
    def write(self) -> Iterator[Connection]:
        with self.lock, self.engine.begin() as conn:
            yield conn

    # --- The world the pages browse ---------------------------------------------------------

    def base_world_engine(self) -> Engine:
        """The base world, read only. Opened on first use and again whenever the file changes
        (rebuilt, or replaced by an update). ``NoWorld`` when it isn't built or can't be read;
        ``SchemaMismatch`` when it was built by another schema version."""
        with self.lock:
            try:
                signature = _signature(self.base_world)
            except FileNotFoundError:
                self._close_base()
                raise NoWorld(NOT_BUILT) from None
            if self._base is not None and signature == self._base_signature:
                return self._base
            self._close_base()
            engine = open_read_only(self.base_world, immutable=signature[3] == 0)
            try:
                check_schema(engine)
            except DBAPIError as exc:  # not a database, or no game tables yet
                engine.dispose()
                raise NoWorld(f"the world can't be read ({exc.orig}): rebuild it with "
                              "cfbcoach build-world") from exc
            except Exception:
                engine.dispose()
                raise
            self._base, self._base_signature = engine, signature
            return engine

    def world_engine(self) -> Engine:
        """The world the pages browse: the loaded career's, else the base world (read only)."""
        with self.lock:
            if self._engine is not None:
                return self._engine
            return self.base_world_engine()

    @contextmanager
    def read_world(self) -> Iterator[Connection]:
        with self.world_engine().connect() as conn:
            yield conn

    @contextmanager
    def read_base_world(self) -> Iterator[Connection]:
        with self.base_world_engine().connect() as conn:
            yield conn

    def _close_base(self) -> None:
        if self._base is not None:
            self._base.dispose()
        self._base, self._base_signature = None, None

    def close_all(self) -> None:
        """Close the career and the base world's read-only view (shutting down, tests)."""
        with self.lock:
            self.close()
            self._close_base()


def default_session() -> CareerSession:
    return CareerSession(saves_dir(), default_base_world())


def default_base_world() -> Path:
    return data_dir() / "worlds" / "base-2026.sqlite"
