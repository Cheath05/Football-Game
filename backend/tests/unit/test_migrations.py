"""Migrations: missing steps run once each, in order, and record the version as they go."""

from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from cfbcoach.persistence import migrations
from cfbcoach.persistence.database import (
    SchemaMismatch,
    create_database,
    read_meta,
    write_meta,
)
from cfbcoach.persistence.schema import SCHEMA_VERSION


def test_a_new_database_needs_nothing(tmp_path: Path) -> None:
    engine = create_database(tmp_path / "world.sqlite")
    assert migrations.migrate(engine) == SCHEMA_VERSION
    assert read_meta(engine)["schema_version"] == SCHEMA_VERSION
    engine.dispose()


def test_steps_run_once_in_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[int] = []

    def to_v2(conn: Connection) -> None:
        ran.append(2)
        conn.execute(text("CREATE TABLE IF NOT EXISTS team (id INTEGER PRIMARY KEY)"))

    def to_v3(conn: Connection) -> None:
        ran.append(3)
        conn.execute(text("INSERT INTO team (id) VALUES (1)"))

    engine = create_database(tmp_path / "world.sqlite")  # written at v1
    monkeypatch.setattr(migrations, "SCHEMA_VERSION", 3)
    monkeypatch.setattr(migrations, "MIGRATIONS", {2: to_v2, 3: to_v3})
    assert migrations.migrate(engine) == 1
    assert ran == [2, 3]
    assert read_meta(engine)["schema_version"] == 3
    assert migrations.migrate(engine) == 3  # again: nothing to do
    assert ran == [2, 3]
    engine.dispose()


def test_a_failed_step_keeps_the_version_before_it(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    def to_v2(conn: Connection) -> None:
        conn.execute(text("INSERT INTO game_meta (key, value) VALUES ('backfilled', 'true')"))
        raise RuntimeError("crashed half way")

    engine = create_database(tmp_path / "world.sqlite")
    monkeypatch.setattr(migrations, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(migrations, "MIGRATIONS", {2: to_v2})
    with pytest.raises(RuntimeError):
        migrations.migrate(engine)
    assert read_meta(engine) == {"schema_version": 1}  # the data change went with it
    engine.dispose()


def test_a_database_that_cant_be_upgraded_is_refused(tmp_path: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_database(tmp_path / "world.sqlite")
    monkeypatch.setattr(migrations, "SCHEMA_VERSION", 2)  # but no step to v2
    with pytest.raises(SchemaMismatch, match="can't be upgraded"):
        migrations.migrate(engine)
    engine.dispose()


@pytest.mark.parametrize("version", [SCHEMA_VERSION + 1, "1", True, None])
def test_a_newer_or_unreadable_version_is_refused(tmp_path: Path, version: object) -> None:
    engine = create_database(tmp_path / "world.sqlite")
    write_meta(engine, {"schema_version": version})
    with pytest.raises(SchemaMismatch, match="newer than this build"):
        migrations.migrate(engine)
    engine.dispose()
