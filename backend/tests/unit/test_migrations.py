"""Migrations: missing steps run once each, in order, and record the version as they go."""

from pathlib import Path

import pytest
from sqlalchemy import Connection, inspect, text

from cfbcoach.history.tables import HISTORY_M9_TABLES
from cfbcoach.nfl.tables import NFL_FRONT_TABLES
from cfbcoach.persistence import migrations
from cfbcoach.persistence.database import (
    SchemaMismatch,
    create_database,
    read_meta,
    write_meta,
)
from cfbcoach.persistence.schema import (
    CAREER_TABLES,
    HISTORY_TABLES,
    MANAGEMENT_TABLES,
    SCHEMA_VERSION,
    WORLD_TABLES,
)
from cfbcoach.recruiting.tables import RECRUITING_TABLES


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


def test_a_v2_world_gets_the_career_tables(tmp_path: Path) -> None:
    """v3 (M3) added games, stats, reports, polls, schemes, player state and news: an M1 world
    or career (v2) gains them empty, and its world is kept."""
    path = tmp_path / "m1.sqlite"
    engine = create_database(path)
    with engine.begin() as conn:
        for table in reversed(CAREER_TABLES):
            table.drop(conn)
        conn.execute(text("INSERT INTO season (year, label) VALUES (2026, '2026')"))
    write_meta(engine, {"schema_version": 2})
    assert migrations.migrate(engine) == 2
    assert read_meta(engine)["schema_version"] == SCHEMA_VERSION
    with engine.connect() as conn:
        names = set(inspect(conn).get_table_names())
        assert conn.execute(text("SELECT year FROM season")).scalar() == 2026
    assert {t.name for t in CAREER_TABLES} <= names
    assert migrations.migrate(engine) == SCHEMA_VERSION
    engine.dispose()


def test_a_v3_career_gets_the_history_tables(tmp_path: Path) -> None:
    """v4 (M5) added team seasons, champions and season totals."""
    engine = create_database(tmp_path / "m3.sqlite")
    with engine.begin() as conn:
        for table in reversed(HISTORY_TABLES):
            table.drop(conn)
    write_meta(engine, {"schema_version": 3})
    assert migrations.migrate(engine) == 3
    with engine.connect() as conn:
        names = set(inspect(conn).get_table_names())
    assert {t.name for t in HISTORY_TABLES} <= names
    assert read_meta(engine)["schema_version"] == SCHEMA_VERSION
    engine.dispose()


def test_a_v4_career_gets_the_management_tables(tmp_path: Path) -> None:
    """v5 (M6): depth charts, staff and team state, and three player_state columns."""
    engine = create_database(tmp_path / "m5.sqlite")
    with engine.begin() as conn:
        for table in reversed(MANAGEMENT_TABLES):
            table.drop(conn)
        conn.execute(text("DROP TABLE player_state"))
        conn.execute(text("CREATE TABLE player_state (player_id INTEGER PRIMARY KEY, "
                          "injury TEXT, injury_weeks SMALLINT NOT NULL DEFAULT 0)"))
        conn.execute(text("INSERT INTO player_state VALUES (1, 'knee', 2)"))
    write_meta(engine, {"schema_version": 4})
    assert migrations.migrate(engine) == 4
    with engine.connect() as conn:
        names = set(inspect(conn).get_table_names())
        row = conn.execute(text("SELECT injury, morale, season_ending, dev_points "
                                "FROM player_state")).one()
    assert {t.name for t in MANAGEMENT_TABLES} <= names
    assert tuple(row) == ("knee", 70, 0, 0)
    assert migrations.migrate(engine) == SCHEMA_VERSION  # again: nothing to do
    engine.dispose()


def test_a_v6_career_gets_the_recruiting_tables(tmp_path: Path) -> None:
    """v7 (M7): recruits, interest, offers, visits and the recruiting log, empty."""
    engine = create_database(tmp_path / "m8.sqlite")
    with engine.begin() as conn:
        for table in reversed(RECRUITING_TABLES):
            table.drop(conn)
        conn.execute(text("INSERT INTO season (year, label) VALUES (2026, '2026')"))
    write_meta(engine, {"schema_version": 6})
    assert migrations.migrate(engine) == 6
    with engine.connect() as conn:
        names = set(inspect(conn).get_table_names())
        assert conn.execute(text("SELECT year FROM season")).scalar() == 2026
        assert conn.execute(text("SELECT COUNT(*) FROM recruit")).scalar() == 0
    assert {t.name for t in RECRUITING_TABLES} <= names
    assert read_meta(engine)["schema_version"] == SCHEMA_VERSION
    assert migrations.migrate(engine) == SCHEMA_VERSION  # again: nothing to do
    engine.dispose()


def test_a_v7_career_gets_the_honours_tables(tmp_path: Path) -> None:
    """v8 (M9): awards, honour teams, the draft, records and the Hall of Fame, empty."""
    engine = create_database(tmp_path / "m9.sqlite")
    with engine.begin() as conn:
        for table in reversed(HISTORY_M9_TABLES):
            table.drop(conn)
        conn.execute(text("INSERT INTO season (year, label) VALUES (2026, '2026')"))
    write_meta(engine, {"schema_version": 7})
    assert migrations.migrate(engine) == 7
    with engine.connect() as conn:
        names = set(inspect(conn).get_table_names())
        assert conn.execute(text("SELECT year FROM season")).scalar() == 2026
        assert conn.execute(text("SELECT COUNT(*) FROM award")).scalar() == 0
    assert {t.name for t in HISTORY_M9_TABLES} <= names
    assert read_meta(engine)["schema_version"] == SCHEMA_VERSION
    assert migrations.migrate(engine) == SCHEMA_VERSION  # again: nothing to do
    engine.dispose()


@pytest.mark.parametrize("version", [SCHEMA_VERSION + 1, "1", True, None])
def test_a_newer_or_unreadable_version_is_refused(tmp_path: Path, version: object) -> None:
    engine = create_database(tmp_path / "world.sqlite")
    write_meta(engine, {"schema_version": version})
    with pytest.raises(SchemaMismatch, match="newer than this build"):
        migrations.migrate(engine)
    engine.dispose()


def test_a_v8_career_gets_saved_plans_and_favourites(tmp_path: Path) -> None:
    """v9: the user's saved game plans and alumni favourites, empty."""
    from cfbcoach.persistence.schema import MANAGE_V9_TABLES

    engine = create_database(tmp_path / "v8.sqlite")
    with engine.begin() as conn:
        for table in reversed(MANAGE_V9_TABLES):
            table.drop(conn)
    write_meta(engine, {"schema_version": 8})
    assert migrations.migrate(engine) == 8
    with engine.connect() as conn:
        names = set(inspect(conn).get_table_names())
        assert conn.execute(text("SELECT COUNT(*) FROM saved_plan")).scalar() == 0
    assert {t.name for t in MANAGE_V9_TABLES} <= names
    assert read_meta(engine)["schema_version"] == SCHEMA_VERSION
    assert migrations.migrate(engine) == SCHEMA_VERSION  # again: nothing to do
    engine.dispose()


def test_a_v10_world_gets_the_leagues(tmp_path: Path) -> None:
    """v11 (docs/NFL.md): every team and conference is college football's ('ncaa'), players get
    the pro columns (empty: every player is a college player), and EA ids are unique per source
    and league rather than outright, so Madden's ids can't clash with College Football's."""
    from cfbcoach.persistence.schema import PLAYER_V11

    engine = create_database(tmp_path / "v10.sqlite")
    with engine.begin() as conn:
        conn.execute(text("DROP INDEX ux_player_ea"))
        conn.execute(text("DROP INDEX ux_team_ea"))
        for column in PLAYER_V11:
            conn.execute(text(f"ALTER TABLE player DROP COLUMN {column}"))
        for table in ("team", "conference"):
            conn.execute(text(f"ALTER TABLE {table} DROP COLUMN league"))
        conn.execute(text("INSERT INTO conference (id, key, name, short_name, level, tier) "
                          "VALUES (1, 'sec', 'SEC', 'SEC', 'FBS', 'P4')"))
        conn.execute(text(
            "INSERT INTO team (id, key, school, short_name, nickname, abbr, level, state, city, "
            "latitude, longitude, color_primary, color_secondary, prestige, ea_team_id) VALUES "
            "(1, 'georgia', 'Georgia', 'Georgia', 'Bulldogs', 'UGA', 'FBS', 'GA', 'Athens', 0, 0, "
            "'#ba0c2f', '#000000', 80, 13)"))
    write_meta(engine, {"schema_version": 10})
    assert migrations.migrate(engine) == 10
    with engine.connect() as conn:
        columns = {c["name"] for c in inspect(conn).get_columns("player")}
        assert set(PLAYER_V11) <= columns
        assert conn.execute(text("SELECT league FROM team")).scalar() == "ncaa"
        assert conn.execute(text("SELECT league FROM conference")).scalar() == "ncaa"
        indexes = {i["name"]: i for i in inspect(conn).get_indexes("player")}
        assert indexes["ux_player_ea"]["unique"]
        assert indexes["ux_player_ea"]["column_names"] == ["source", "ea_id"]
        team_indexes = {i["name"]: i for i in inspect(conn).get_indexes("team")}
        assert team_indexes["ux_team_ea"]["column_names"] == ["league", "ea_team_id"]
    assert read_meta(engine)["schema_version"] == SCHEMA_VERSION
    assert migrations.migrate(engine) == SCHEMA_VERSION  # again: nothing to do
    engine.dispose()


def test_a_v12_career_gets_the_nfls_front_offices(tmp_path: Path) -> None:
    """v13 (N3): contracts, dead money, caps, picks, transactions, squads and past seasons' stats;
    run twice, it changes nothing."""
    engine = create_database(tmp_path / "n2.sqlite")
    with engine.begin() as conn:
        for table in reversed(NFL_FRONT_TABLES):
            table.drop(conn)
    write_meta(engine, {"schema_version": 12})
    assert migrations.migrate(engine) == 12
    with engine.connect() as conn:
        names = set(inspect(conn).get_table_names())
    assert {t.name for t in NFL_FRONT_TABLES} <= names
    write_meta(engine, {"schema_version": 12})
    assert migrations.migrate(engine) == 12
    assert read_meta(engine)["schema_version"] == SCHEMA_VERSION
    engine.dispose()
