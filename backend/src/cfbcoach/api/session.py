# Adapted from footsim backend/src/footsim/api/session.py @124b08b
"""The career open on this server. One player, one session per process (kept on
``app.state.session``): no accounts."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Connection, Engine

from cfbcoach.core.paths import data_dir, saves_dir
from cfbcoach.persistence.database import check_schema, open_database
from cfbcoach.persistence.migrations import migrate
from cfbcoach.persistence.saves import SaveManager


class NoCareer(Exception):
    pass


class CareerSession:
    """Starting a career (``new_career``) arrives in M3, when there is a world to pick a school
    from; until then a career can only be loaded from a slot that already has one."""

    def __init__(self, saves_root: Path, base_world: Path, keep_backups: int = 5) -> None:
        self.saves = SaveManager(saves_root, keep_backups=keep_backups)
        self.base_world = base_world
        self.slot: int | None = None
        self._engine: Engine | None = None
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


def default_session() -> CareerSession:
    return CareerSession(saves_dir(), default_base_world())


def default_base_world() -> Path:
    return data_dir() / "worlds" / "base-2026.sqlite"
