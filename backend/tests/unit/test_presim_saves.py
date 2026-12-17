"""The backups taken before each sim (Undo last sim): kept, rotated, restored, forgotten."""

from pathlib import Path
from typing import Any

import pytest

from cfbcoach.persistence.database import open_database, read_meta, write_meta
from cfbcoach.persistence.saves import NoSave, SaveError, SaveManager


def _set(db: Path, **values: Any) -> None:
    engine = open_database(db)
    write_meta(engine, values)
    engine.dispose()


def _week(db: Path) -> Any:
    engine = open_database(db)
    week = read_meta(engine).get("week")
    engine.dispose()
    return week


def test_backups_are_kept_restored_and_rotated(tmp_path: Path, base_world: Path) -> None:
    saves = SaveManager(tmp_path / "saves")
    working = saves.new_career(1, base_world)
    assert saves.latest_presim(1) is None
    for week in (1, 2, 3):
        _set(working, week=week)
        saves.presim_backup(1, keep=2)
    _set(working, week=4)  # the sim after the last backup
    assert saves.latest_presim(1)["meta"]["week"] == 3  # type: ignore[index]
    assert len(list((tmp_path / "saves" / "slot_1" / "presim").glob("*.sqlite"))) == 2
    saves.restore_presim(1)
    assert _week(working) == 3
    saves.restore_presim(1)
    assert _week(working) == 2
    with pytest.raises(NoSave):
        saves.restore_presim(1)  # the oldest was rotated out


def test_a_damaged_backup_leaves_the_game_alone(tmp_path: Path, base_world: Path) -> None:
    saves = SaveManager(tmp_path / "saves")
    working = saves.new_career(1, base_world)
    _set(working, week=1)
    saves.presim_backup(1, keep=1)
    _set(working, week=2)
    [backup] = (tmp_path / "saves" / "slot_1" / "presim").glob("*.sqlite")
    backup.write_bytes(b"not a database")
    with pytest.raises(SaveError):
        saves.restore_presim(1)
    assert _week(working) == 2 and saves.latest_presim(1) is None


def test_a_new_career_or_a_manual_load_forgets_them(tmp_path: Path, base_world: Path) -> None:
    saves = SaveManager(tmp_path / "saves")
    working = saves.new_career(1, base_world)
    saves.save(1)
    saves.presim_backup(1, keep=1)
    saves.autosave(1)
    saves.load(1, autosave=True)  # the autosave comes after the backups: they stay
    assert saves.latest_presim(1) is not None
    saves.load(1)
    assert saves.latest_presim(1) is None
    saves.presim_backup(1, keep=1)
    saves.new_career(1, base_world, overwrite=True)
    assert saves.latest_presim(1) is None and working.exists()
