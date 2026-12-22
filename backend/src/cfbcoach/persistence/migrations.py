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

from sqlalchemy import Connection, Engine, inspect, text

from cfbcoach.history.tables import HISTORY_M9_TABLES
from cfbcoach.nfl.tables import NFL_FRONT_TABLES, NFL_TABLES
from cfbcoach.persistence.database import SchemaMismatch, read_meta
from cfbcoach.persistence.schema import (
    CAREER_TABLES,
    HISTORY_TABLES,
    MANAGE_V9_TABLES,
    MANAGEMENT_TABLES,
    MONEY_TABLES,
    PLAYER_STATE_V5,
    PLAYER_V10_TABLES,
    PLAYER_V11,
    SCHEMA_VERSION,
    WORLD_TABLES,
    game_meta,
)
from cfbcoach.recruiting.tables import RECRUITING_TABLES


def _v2_world_tables(conn: Connection) -> None:
    """v2 (M1): the world's tables. A v1 database had none, so they start empty."""
    for table in WORLD_TABLES:
        table.create(conn, checkfirst=True)


def _v3_career_tables(conn: Connection) -> None:
    """v3 (M3): games, their stats and reports, polls, team schemes, player state and news. A
    v2 world (or a career started from one) had none, so they start empty."""
    for table in CAREER_TABLES:
        table.create(conn, checkfirst=True)


def _v4_history_tables(conn: Connection) -> None:
    """v4 (M5): team seasons, champions and players' season totals, empty to start."""
    for table in HISTORY_TABLES:
        table.create(conn, checkfirst=True)


def _v5_management(conn: Connection) -> None:
    """v5 (M6): depth charts, staff, team state, and player morale, development points and
    season-ending injuries (columns added only if missing)."""
    for table in MANAGEMENT_TABLES:
        table.create(conn, checkfirst=True)
    have = {c["name"] for c in inspect(conn).get_columns("player_state")}
    for name, kind in PLAYER_STATE_V5.items():
        if name not in have:
            conn.execute(text(f"ALTER TABLE player_state ADD COLUMN {name} {kind}"))


def _v6_money(conn: Connection) -> None:
    """v6 (M8): finances, the ledger, facilities, players' pay and the transfer portal, empty
    to start (a career gets its money set up the first time it advances)."""
    for table in MONEY_TABLES:
        table.create(conn, checkfirst=True)


def _v7_recruiting(conn: Connection) -> None:
    """v7 (M7): recruits, their interest, offers, visits and the recruiting log, empty to
    start (a career gets its first class the next time it advances)."""
    for table in RECRUITING_TABLES:
        table.create(conn, checkfirst=True)


def _v8_honours(conn: Connection) -> None:
    """v8 (M9): awards, All-America and all-conference teams, the NFL Draft, records and the
    Hall of Fame, empty to start (they fill at the next season's end and rollover)."""
    for table in HISTORY_M9_TABLES:
        table.create(conn, checkfirst=True)


def _v9_saved_plans(conn: Connection) -> None:
    """v9: the user's saved game plans and his alumni favourites, empty to start."""
    for table in MANAGE_V9_TABLES:
        table.create(conn, checkfirst=True)


def _v10_season_start(conn: Connection) -> None:
    """v10: players' overalls as the season began, and the user asking players to stay for
    another season. A career under way starts its season's row from today's overalls (the
    change since shows from now; the next rollover takes them as the season begins)."""
    for table in PLAYER_V10_TABLES:
        table.create(conn, checkfirst=True)
    raw = conn.execute(text("SELECT value FROM game_meta WHERE key = 'career'")).scalar()
    career = json.loads(raw) if raw is not None else None
    if isinstance(career, dict) and isinstance(career.get("season"), int):
        conn.execute(text(
            "INSERT OR IGNORE INTO player_season_start (season, player_id, overall) "
            "SELECT :season, id, overall FROM player WHERE status = 'active' "
            "AND team_id IS NOT NULL"), {"season": career["season"]})


def _v11_leagues(conn: Connection) -> None:
    """v11 (N0, docs/NFL.md): a league on every team and conference (all of a save's so far are
    college football's, "ncaa"); a pro's birth date, years in the NFL and college on players (NULL
    for college players); and EA's ids unique within one of its games, (source, ea_id), so a
    Madden id can't clash with a College Football one, and the same for teams, (league,
    ea_team_id). The save's old UNIQUEs on ea_id and ea_team_id alone stay (SQLite can't drop them
    without rebuilding the tables): its players and teams are all College Football's.
    """
    for table in ("conference", "team"):
        have = {c["name"] for c in inspect(conn).get_columns(table)}
        if "league" not in have:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN league TEXT NOT NULL "
                              "DEFAULT 'ncaa'"))
    have = {c["name"] for c in inspect(conn).get_columns("player")}
    for name, kind in PLAYER_V11.items():
        if name not in have:
            conn.execute(text(f"ALTER TABLE player ADD COLUMN {name} {kind}"))
    conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_player_ea ON player (source, ea_id)"))
    conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_team_ea ON team (league, ea_team_id)"))


def _v12_nfl_season(conn: Connection) -> None:
    """v12 (N2b, docs/NFL.md): the NFL season's games, box scores, players' lines, injuries and
    awards, empty to start. (A career gains its NFL season, and a save from before the NFL its
    league, when it is next opened: nfl/upgrade.py.)"""
    for table in NFL_TABLES:
        table.create(conn, checkfirst=True)


def _v13_nfl_front_office(conn: Connection) -> None:
    """v13 (N3, docs/NFL.md): the NFL's contracts, cap, draft picks, transactions, practice squads
    and injured reserve, and pros' season totals, empty to start. (A career's league gets its
    contracts, picks and squads when it is next opened: nfl/setup.py.)"""
    for table in NFL_FRONT_TABLES:
        table.create(conn, checkfirst=True)


# Target version -> the step that upgrades from the version before it.
MIGRATIONS: dict[int, Callable[[Connection], None]] = {
    2: _v2_world_tables,
    3: _v3_career_tables,
    4: _v4_history_tables,
    5: _v5_management,
    6: _v6_money,
    7: _v7_recruiting,
    8: _v8_honours,
    9: _v9_saved_plans,
    10: _v10_season_start,
    11: _v11_leagues,
    12: _v12_nfl_season,
    13: _v13_nfl_front_office,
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
