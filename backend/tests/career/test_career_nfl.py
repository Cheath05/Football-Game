"""The NFL in a career's world (docs/NFL.md, N0): the college season can't see it. A career on
the world with the NFL plays exactly the college season a career on the same world without it
does, through the offseason and the rollover: whether a player is drafted is the same too, though
which NFL club takes him, and when, is the NFL's own (N3). Those who turn pro leave the college
game alike in both, and stay in the first as pros. The draft board never lists an NFL player. On
the fake simulator."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from sqlalchemy import Connection, Engine, select, text

from cfbcoach.career.loop import advance
from cfbcoach.career.meta import read_career
from cfbcoach.career.new import start_career
from cfbcoach.career.teams import load_teams_info
from cfbcoach.history.draft import board
from cfbcoach.history.tables import draft_pick
from cfbcoach.persistence.schema import player, team
from cfbcoach.world.leagues import NFL_PLAYER_BASE


def _start(world: Path, folder: Path) -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        conn.commit()
    return engine


# Each table's rows that belong to college football: the NFL's rows are left out (and every
# other table must be the same in full).
COLLEGE_ONLY = {
    "conference": "league = 'ncaa'",
    "team": "league = 'ncaa'",
    "membership": "team_id IN (SELECT id FROM team WHERE league = 'ncaa')",
    "player": "years_pro IS NULL",
    "player_attr": "player_id IN (SELECT id FROM player WHERE years_pro IS NULL)",
    "champion": "kind != 'nfl'",  # the Super Bowl's
    # the NFL's news section, and draft night's stories (they name the NFL's clubs)
    "news": "kind != 'nfl' AND NOT (kind = 'draft' AND date >= '2027-04-01')",
}
# The players who turned pro (N3), left out of both worlds' tables: {name: their id's column}.
TURNED_PRO = {"player": "id", "player_attr": "player_id", "player_state": "player_id"}
# Columns left out: news ids (the NFL's items are numbered among college football's).
# A draft's order is the NFL's (the players drafted must be the same).
SKIP_COLUMNS = {"news": ("id",), "draft_pick": ("overall", "round", "round_pick")}


def _turned_pro(engine: Engine) -> set[int]:
    """The college players who are now pros."""
    with engine.connect() as conn:
        return set(conn.execute(select(player.c.id).where(
            player.c.years_pro.is_not(None), player.c.id < NFL_PLAYER_BASE)).scalars())


def _college_dump(engine: Engine, gone: set[int]) -> dict[str, list[tuple[object, ...]]]:
    with engine.connect() as conn:
        names = [r[0] for r in conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"))]
        out = {}
        for name in names:
            if name.startswith("nfl_"):  # the NFL season's own tables
                continue
            where = COLLEGE_ONLY.get(name)
            if name == "game_meta":
                # the build's record (it counts the NFL too) and the NFL seasons' progress
                where = "key != 'world' AND key NOT LIKE 'nfl-%'"
            columns = "*"
            if name in SKIP_COLUMNS:
                have = [r[1] for r in conn.execute(text(f'PRAGMA table_info("{name}")'))]
                columns = ", ".join(c for c in have if c not in SKIP_COLUMNS[name])
            if name in TURNED_PRO:
                ids = ",".join(map(str, sorted(gone))) or "0"
                where = f"({where or '1'}) AND {TURNED_PRO[name]} NOT IN ({ids})"
            query = f'SELECT {columns} FROM "{name}"' + (f" WHERE {where}" if where else "")
            out[name] = sorted((tuple(r) for r in conn.execute(text(query))), key=repr)
        return out


def _pros(conn: Connection) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in conn.execute(
        select(player).where(player.c.years_pro.is_not(None)).order_by(player.c.id))]


@pytest.fixture(scope="module")
def seasons(generated_world: Path, college_world: Path,
            tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """A season and its rollover in both worlds, the NFL's players before and after, and the
    draft board on the morning of the draft."""
    folder = tmp_path_factory.mktemp("nfl-careers")
    with_nfl, without = _start(generated_world, folder / "nfl"), _start(college_world,
                                                                       folder / "college")
    out: dict[str, Any] = {}
    with with_nfl.connect() as conn:
        out["pros_before"] = _pros(conn)
        nfl_ids = {int(r) for r in conn.execute(
            select(team.c.id).where(team.c.league == "nfl")).scalars()}
        out["nfl_team_ids"] = nfl_ids
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        out["teams_seen"] = set(teams.by_key)
        out["board"] = board(conn, teams, meta.season)
    for engine in (with_nfl, without):
        with engine.connect() as conn:
            advance(conn, "season_end", sim=FakeSim())
            advance(conn, "next_season", sim=FakeSim())
            assert read_career(conn).season == 2027
    with with_nfl.connect() as conn:
        out["pros_after"] = _pros(conn)
    gone = _turned_pro(with_nfl)
    out["gone"] = gone
    with without.connect() as conn:
        out["gone_there"] = {int(r.id): (r.status, r.team_id) for r in conn.execute(
            select(player.c.id, player.c.status, player.c.team_id).where(
                player.c.id.in_(sorted(gone))))}
        out["drafted_there"] = set(conn.execute(select(draft_pick.c.player_id)).scalars())
    with with_nfl.connect() as conn:  # the row of a user who coaches in the NFL (N4a)
        out["user_row"] = conn.execute(text(
            "SELECT count(*) FROM game_meta WHERE key = 'nfl-user'")).scalar()
    out["dumps"] = (_college_dump(with_nfl, gone), _college_dump(without, gone))
    with_nfl.dispose()
    without.dispose()
    yield out


def test_the_college_season_is_the_same_with_the_nfl(seasons: dict[str, Any]) -> None:
    with_nfl, without = seasons["dumps"]
    assert with_nfl.keys() == without.keys()
    differ = [name for name in with_nfl if with_nfl[name] != without[name]]
    assert differ == [], differ


def test_a_college_coach_has_no_nfl_job(seasons: dict[str, Any]) -> None:
    """Coaching a club (N4a) leaves a college career as it was: nothing of it is stored."""
    assert seasons["user_row"] == 0


def test_only_players_done_with_college_turn_pro(seasons: dict[str, Any]) -> None:
    gone, there = seasons["gone"], seasons["gone_there"]
    assert seasons["drafted_there"] <= gone  # everyone drafted, and undrafted free agents
    assert len(gone) > len(seasons["drafted_there"]) == 257
    assert all(status != "active" and club is None for status, club in there.values())


def test_the_rollover_ages_the_pros(seasons: dict[str, Any]) -> None:
    columns = [c.name for c in player.c]
    before = {r[0]: dict(zip(columns, r, strict=True)) for r in seasons["pros_before"]}
    after = {r[0]: dict(zip(columns, r, strict=True)) for r in seasons["pros_after"]}
    assert len(before) > 2000
    stayed = [i for i in before if after[i]["status"] == "active"]
    assert len(stayed) > 1500
    assert all(after[i]["years_pro"] == before[i]["years_pro"] + 1 for i in stayed)
    assert any(after[i]["status"] == "retired" for i in before)


def test_the_draft_board_has_no_nfl_players(seasons: dict[str, Any]) -> None:
    prospects = seasons["board"]
    assert prospects
    assert all(row.id < min(p[0] for p in seasons["pros_before"]) for _grade, row in prospects)
    assert not {row.team_id for _grade, row in prospects} & seasons["nfl_team_ids"]


def test_the_career_loop_sees_college_teams_only(seasons: dict[str, Any]) -> None:
    seen = seasons["teams_seen"]
    assert USER in seen
    assert not {k for k in seen if k.endswith(("-chiefs", "-49ers", "-patriots"))}
