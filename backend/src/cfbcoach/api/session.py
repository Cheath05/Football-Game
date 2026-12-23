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

from cfbcoach.career.meta import (
    CareerError,
    CareerMeta,
    CareerMode,
    CareerSettings,
    League,
    read_career,
)
from cfbcoach.career.new import START_STAGES, start_career
from cfbcoach.career.sim import Simulator
from cfbcoach.core.paths import data_dir, saves_dir
from cfbcoach.nfl.season import ensure as nfl_ensure
from cfbcoach.nfl.upgrade import add_nfl
from cfbcoach.persistence.database import (
    SchemaMismatch,
    check_schema,
    open_database,
    read_meta,
)
from cfbcoach.persistence.migrations import migrate
from cfbcoach.persistence.saves import CAREER, WORKING, NoSave, SaveError, SaveManager
from cfbcoach.persistence.schema import SCHEMA_VERSION

OLDEST_WORLD = 2  # the oldest schema whose world tables the pages can browse (v2: M1)


class NoCareer(Exception):
    pass


class LiveOpen(Exception):
    """The career's game is being watched live: it can't be advanced, swapped or deleted until
    the game ends (or is left)."""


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
    """The career being played: started in an empty slot (``new_career``) or loaded from one.

    The pages browse the world either way: the loaded career's, else the base world, opened read
    only and kept open until the file changes (``read_world``)."""

    def __init__(self, saves_root: Path, base_world: Path, keep_backups: int = 5,
                 sim: Simulator | None = None) -> None:
        self.saves = SaveManager(saves_root, keep_backups=keep_backups)
        self.base_world = base_world
        self.sim = sim  # what plays the games (None: the engine; tests pass a fake)
        self.slot: int | None = None
        self._engine: Engine | None = None
        self._base: Engine | None = None
        self._base_signature: _Signature | None = None
        # Writes are serialised; SQLite has one writer anyway.
        self.lock = threading.RLock()
        self._busy = False
        self._live: str | None = None  # the live game (api/live.py) holding the career
        # The career being started: its stage in START_STAGES (None: none is). Read without the
        # lock, by the start page's polling, while ``new_career`` holds it.
        self.starting: int | None = None

    @property
    def busy(self) -> bool:
        """A game is being watched or simulated, so the career mustn't be swapped out."""
        return self._busy or self._live is not None

    @property
    def live(self) -> str | None:
        """The live game holding the career, if any."""
        return self._live

    def hold_live(self, live_id: str) -> None:
        """The career's game is being watched (docs/LIVE.md): advancing, loading, starting and
        deleting careers are refused (``LiveOpen``) until ``release_live``. Unlike
        ``simulating`` this takes no lock for the game's life, so the pages keep reading."""
        with self.lock:
            self._live = live_id

    def release_live(self, live_id: str | None = None) -> None:
        """The watched game ended or was left (``live_id``: only if it's the one holding)."""
        with self.lock:
            if live_id is None or self._live == live_id:
                self._live = None

    def refuse_live(self) -> None:
        if self._live is not None:
            raise LiveOpen("a game is being watched live: finish it or leave it first")

    @contextmanager
    def simulating(self, backup: bool = False) -> Iterator[None]:
        """Hold the career while the season is played forward: the lock (one writer), and
        ``busy`` for the routes that would swap or delete it. ``backup``: first copy the career
        aside, so the sim can be undone (``undo_sim``)."""
        with self.lock:
            self.refuse_live()
            if backup:
                self.presim_backup()
            self._busy = True
            try:
                yield
            finally:
                self._busy = False

    def presim_backup(self) -> None:
        """The career as it is, kept to undo the coming sim (weekly.yaml's ``undo.keep``). A
        backup that fails never stops the sim: the older ones are dropped instead, so an undo
        can't jump back past it."""
        from cfbcoach.defs.weekly import load_weekly

        with self.lock:
            if self.slot is None:
                return
            try:
                self.saves.presim_backup(self.slot, keep=load_weekly().undo.keep)
            except (OSError, sqlite3.Error, SaveError):
                self.saves.clear_presim(self.slot)

    def undo_sim(self) -> None:
        """Put the career back as it was before its last sim: close it, restore the backup and
        open it again (and autosave it, so the autosave agrees). Refused while a game is watched
        live; ``NoSave`` when there's nothing to undo."""
        with self.lock:
            self.refuse_live()
            slot = self.slot
            if slot is None:
                raise NoCareer("no career loaded")
            if self.saves.latest_presim(slot) is None:
                raise NoSave("there's no sim to undo")
            working = self.saves.working_path(slot)
            self.close()
            try:
                self.saves.restore_presim(slot)
            finally:
                self._open(slot, working)  # restored, or as it was if the backup was damaged
            self.saves.autosave(slot)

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
            self._add_nfl(engine)
        except Exception:
            engine.dispose()
            raise
        self.close()  # only now: a career that fails to open leaves the open one be
        self._engine = engine
        self.slot = slot

    def _add_nfl(self, engine: Engine) -> None:
        """A career saved before the NFL gains it from the base world (nfl/upgrade.py), once;
        the career loop sets its season up on the next advance."""
        try:
            base = self.base_world_engine()
        except (NoWorld, SchemaMismatch):
            return
        try:
            add_nfl(engine, base)
            with engine.connect() as conn:
                if nfl_ensure(conn, read_career(conn)):
                    conn.commit()
        except CareerError:  # not a career's save: left to the checks that refuse it
            return

    def new_career(self, slot: int, *, mode: CareerMode, team: str, coach: str, seed: int,
                   settings: CareerSettings | None = None,
                   sim: Simulator | None = None, league: League = "ncaa",
                   assistant: bool = False) -> CareerMeta:
        """Start a career in the empty ``slot`` from the base world, open it and save it.
        ``seed`` is drawn by the caller (the API), never by the simulation. On any failure the
        slot stays empty and a career open in another slot stays open."""
        with self.lock:
            self.refuse_live()
            if not self.base_world.exists():
                raise NoWorld(NOT_BUILT)
            if (self.saves.slot_dir(slot) / CAREER).exists():  # before closing anything
                raise SaveError(f"slot {slot} already has a career")
            self.starting = 0
            try:
                return self._new_career(slot, mode=mode, team=team, coach=coach, seed=seed,
                                        settings=settings, sim=sim, league=league,
                                        assistant=assistant)
            finally:
                self.starting = None

    def _new_career(self, slot: int, *, mode: CareerMode, team: str, coach: str, seed: int,
                    settings: CareerSettings | None, sim: Simulator | None,
                    league: League, assistant: bool) -> CareerMeta:
        if self.slot == slot:
            self.close()
        working = self.saves.new_career(slot, self.base_world)
        engine = open_database(working)
        try:
            migrate(engine)  # a base world from an older build gains the career tables
            check_schema(engine)
            with engine.connect() as conn:
                meta = start_career(conn, mode=mode, team=team, coach=coach, seed=seed,
                                    settings=settings, sim=sim or self.sim,
                                    progress=self._started, league=league,
                                    assistant=assistant)
                conn.commit()
        except Exception:
            engine.dispose()
            for suffix in ("", "-wal", "-shm"):
                Path(f"{self.saves.slot_dir(slot) / WORKING}{suffix}").unlink(missing_ok=True)
            raise
        self.close()
        self._engine = engine
        self.slot = slot
        self._started(len(START_STAGES) - 1)
        self.saves.save(slot)
        return meta

    def _started(self, stage: int) -> None:
        self.starting = stage

    def load(self, slot: int, autosave: bool = False) -> None:
        """Load the save (or autosave) in ``slot``. If that fails, a career open in another
        slot stays open."""
        with self.lock:
            self.refuse_live()
            if self.slot == slot:
                self.close()  # its working copy is about to be replaced
            working = self.saves.load(slot, autosave=autosave)
            self._open(slot, working)

    def delete(self, slot: int) -> None:
        """Delete the career in ``slot``; if it's the one being played, it's closed first."""
        with self.lock:
            self.refuse_live()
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
                _check_world_schema(engine)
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


def _check_world_schema(engine: Engine) -> None:
    """The base world is browsed read only, so it can't be migrated; its world tables have been
    the same since v2, so a world from v2 on is read as it is (careers copied from it are
    migrated when they start)."""
    version = read_meta(engine).get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) \
            or not OLDEST_WORLD <= version <= SCHEMA_VERSION:
        raise SchemaMismatch(
            f"the world has schema v{version}, this build reads v{OLDEST_WORLD} to "
            f"v{SCHEMA_VERSION}: rebuild the world (cfbcoach build-world --force)")


def default_session() -> CareerSession:
    return CareerSession(saves_dir(), default_base_world())


def default_base_world() -> Path:
    return data_dir() / "worlds" / "base-2026.sqlite"
