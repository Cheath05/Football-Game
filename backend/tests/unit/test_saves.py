# Adapted from footsim backend/tests/unit/test_saves.py @124b08b
"""Save slots: saving, autosaving and loading, backups, damage, deleting and the slot list."""

from pathlib import Path
from typing import Any

import pytest

from cfbcoach.persistence.database import compact, open_database, read_meta, write_meta
from cfbcoach.persistence.saves import NoSave, SaveError, SaveManager
from cfbcoach.persistence.schema import SCHEMA_VERSION


def _set(db: Path, **values: Any) -> None:
    engine = open_database(db)
    write_meta(engine, values)
    engine.dispose()


def _meta(db: Path) -> dict[str, Any]:
    engine = open_database(db)
    meta = read_meta(engine)
    engine.dispose()
    return meta


def test_save_autosave_and_load(tmp_path: Path, base_world: Path) -> None:
    saves = SaveManager(tmp_path / "saves")
    working = saves.new_career(1, base_world)
    assert _meta(working) == {"schema_version": SCHEMA_VERSION, "game_date": "2026-07-01"}
    _set(working, week=1)
    saves.save(1)
    _set(working, week=2)
    saves.autosave(1)
    _set(working, week=3)  # progress never saved
    assert saves.load(1) == working
    assert _meta(working)["week"] == 1
    saves.load(1, autosave=True)
    assert _meta(working)["week"] == 2


def test_the_slot_list_summarises_each_slot(tmp_path: Path, base_world: Path) -> None:
    saves = SaveManager(tmp_path / "saves")
    assert [(s.slot, s.has_save, s.has_autosave, s.saved_at, s.meta)
            for s in saves.list_slots()] == [(n, False, False, None, {}) for n in (1, 2, 3)]
    working = saves.new_career(2, base_world)
    _set(working, school="Michigan")
    saves.save(2)
    saves.autosave(2)
    first, second, _third = saves.list_slots()
    assert not first.has_save
    assert second.has_save and second.has_autosave and second.saved_at is not None
    assert second.meta["school"] == "Michigan"


def test_backups_are_rotated(tmp_path: Path, base_world: Path) -> None:
    saves = SaveManager(tmp_path / "saves", keep_backups=2)
    saves.new_career(1, base_world)
    for _ in range(5):
        saves.save(1)
    assert len(list((saves.slot_dir(1) / "backups").glob("*.sqlite"))) == 2


def test_a_damaged_save_falls_back_to_the_newest_intact_backup(tmp_path: Path,
                                                               base_world: Path) -> None:
    saves = SaveManager(tmp_path / "saves")
    working = saves.new_career(1, base_world)
    _set(working, week=1)
    saves.save(1)
    _set(working, week=2)
    saves.save(1)
    _set(working, week=3)
    saves.save(1)  # the saves of weeks 1 and 2 are now backups
    backups = sorted((saves.slot_dir(1) / "backups").glob("career-*.sqlite"))
    assert len(backups) == 2
    career = saves.slot_dir(1) / "career.sqlite"
    data = bytearray(career.read_bytes())
    data[100:4000] = b"\x00" * 3900
    career.write_bytes(bytes(data))
    saves.load(1)
    assert _meta(working)["week"] == 2
    backups[-1].write_bytes(b"not a database")  # the newest backup damaged too
    saves.load(1)
    assert _meta(working)["week"] == 1
    backups[0].write_bytes(b"not a database")  # and the last one
    with pytest.raises(NoSave, match="no intact save or backup"):
        saves.load(1)


def test_loading_an_empty_slot_is_refused(tmp_path: Path) -> None:
    saves = SaveManager(tmp_path / "saves")
    with pytest.raises(NoSave, match="slot 1 is empty"):
        saves.load(1)
    with pytest.raises(NoSave, match="slot 1 is empty"):
        saves.load(1, autosave=True)
    assert not saves.slot_dir(1).exists()  # nothing was created


def test_new_career_refuses_to_overwrite(tmp_path: Path, base_world: Path) -> None:
    saves = SaveManager(tmp_path / "saves")
    saves.new_career(1, base_world)
    saves.save(1)
    with pytest.raises(SaveError, match="already has a career"):
        saves.new_career(1, base_world)
    saves.new_career(1, base_world, overwrite=True)


def test_slot_bounds(tmp_path: Path) -> None:
    saves = SaveManager(tmp_path, slots=3)
    for slot in (0, 4):
        with pytest.raises(SaveError, match="between 1 and 3"):
            saves.slot_dir(slot)


def test_delete_clears_the_slot(tmp_path: Path, base_world: Path) -> None:
    saves = SaveManager(tmp_path / "saves")
    saves.new_career(2, base_world)
    saves.save(2)
    saves.save(2)  # a backup too
    saves.autosave(2)
    saves.delete(2)
    slot = saves.list_slots()[1]
    assert not slot.has_save and not slot.has_autosave and slot.saved_at is None
    assert not saves.slot_dir(2).exists()
    saves.delete(2)  # an empty slot: nothing to do
    with pytest.raises(SaveError):
        saves.delete(4)


def test_a_save_gives_the_free_pages_of_a_rollover_back(tmp_path: Path, base_world: Path) -> None:
    saves = SaveManager(tmp_path / "saves")
    working = saves.new_career(1, base_world)
    engine = open_database(working)  # open as the game has it
    with engine.connect() as conn:
        conn.exec_driver_sql("CREATE TABLE lines (id INTEGER PRIMARY KEY, body TEXT)")
        conn.exec_driver_sql("INSERT INTO lines (body) WITH RECURSIVE n(i) AS (SELECT 1 UNION "
                             "ALL SELECT i + 1 FROM n WHERE i < 9000) "
                             "SELECT hex(zeroblob(1500)) FROM n")
        conn.commit()
        saves.autosave(1)
        full = working.stat().st_size
        conn.exec_driver_sql("DELETE FROM lines WHERE id > 1")
        conn.commit()
        saves.autosave(1)
        assert working.stat().st_size < full / 2
        assert (working.parent / "autosave.sqlite").stat().st_size < full / 2
        assert conn.exec_driver_sql("SELECT count(*) FROM lines").scalar() == 1
        conn.exec_driver_sql("DELETE FROM lines")
        conn.commit()
    assert not compact(working)  # not worth it
    engine.dispose()
