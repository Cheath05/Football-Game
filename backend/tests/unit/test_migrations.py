"""Migrations: missing steps run once each, in order, and record the version as they go."""

from pathlib import Path

import pytest
from sqlalchemy import Connection, inspect, text

from cfbcoach.persistence import migrations
from cfbcoach.persistence.database import (
    SchemaMismatch,
    create_database,
    read_meta,
    write_meta,
)
from cfbcoach.persistence.schema import SCHEMA_VERSION, WORLD_TABLES


def test_a_new_database_needs_nothing(tmp_path: Path) -> None:
    engine = create_database(tmp_path / "world.sqlite")
    assert migrations.migrate(engine) == SCHEMA_VERSION
    assert read_meta(engine)["schema_version"] == SCHEMA_VERSION
    engine.dispose()


def test_steps_run_once_in_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[int] = []
    base = SCHEMA_VERSION  # what create_database writes: the fake steps go beyond it

    def first(conn: Connection) -> None:
        ran.append(base + 1)
        conn.execute(text("CREATE TABLE IF NOT EXISTS fake_table (id INTEGER PRIMARY KEY)"))

    def second(conn: Connection) -> None:
        ran.append(base + 2)
        conn.execute(text("INSERT INTO fake_table (id) VALUES (1)"))

    engine = create_database(tmp_path / "world.sqlite")
    monkeypatch.setattr(migrations, "SCHEMA_VERSION", base + 2)
    monkeypatch.setattr(migrations, "MIGRATIONS", {base + 1: first, base + 2: second})
    assert migrations.migrate(engine) == base
    assert ran == [base + 1, base + 2]
    assert read_meta(engine)["schema_version"] == base + 2
    assert migrations.migrate(engine) == base + 2  # again: nothing to do
    assert ran == [base + 1, base + 2]
    engine.dispose()


def test_a_failed_step_keeps_the_version_before_it(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    base = SCHEMA_VERSION

    def crashes(conn: Connection) -> None:
        conn.execute(text("INSERT INTO game_meta (key, value) VALUES ('backfilled', 'true')"))
        raise RuntimeError("crashed half way")

    engine = create_database(tmp_path / "world.sqlite")
    monkeypatch.setattr(migrations, "SCHEMA_VERSION", base + 1)
    monkeypatch.setattr(migrations, "MIGRATIONS", {base + 1: crashes})
    with pytest.raises(RuntimeError):
        migrations.migrate(engine)
    assert read_meta(engine) == {"schema_version": base}  # the data change went with it
    engine.dispose()


def test_a_database_that_cant_be_upgraded_is_refused(tmp_path: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_database(tmp_path / "world.sqlite")
    monkeypatch.setattr(migrations, "SCHEMA_VERSION", SCHEMA_VERSION + 1)  # but no step to it
    monkeypatch.setattr(migrations, "MIGRATIONS", {})
    with pytest.raises(SchemaMismatch, match="can't be upgraded"):
        migrations.migrate(engine)
    engine.dispose()


def test_a_v1_save_gets_the_world_tables(tmp_path: Path) -> None:
    """v2 (M1) added the world's tables: an M0 database (game_meta only, v1) gains them empty."""
    path = tmp_path / "old.sqlite"
    engine = create_database(path)
    with engine.begin() as conn:
        for table in reversed(WORLD_TABLES):
            table.drop(conn)
    write_meta(engine, {"schema_version": 1})
    assert migrations.migrate(engine) == 1
    assert read_meta(engine)["schema_version"] == SCHEMA_VERSION
    with engine.connect() as conn:
        names = set(inspect(conn).get_table_names())
    assert {t.name for t in WORLD_TABLES} <= names
    assert migrations.migrate(engine) == SCHEMA_VERSION  # and again does nothing
    engine.dispose()


@pytest.mark.parametrize("version", [SCHEMA_VERSION + 1, "1", True, None])
def test_a_newer_or_unreadable_version_is_refused(tmp_path: Path, version: object) -> None:
    engine = create_database(tmp_path / "world.sqlite")
    write_meta(engine, {"schema_version": version})
    with pytest.raises(SchemaMismatch, match="newer than this build"):
        migrations.migrate(engine)
    engine.dispose()
