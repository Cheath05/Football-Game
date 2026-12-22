"""A career saved before the NFL (docs/NFL.md "What's built", N2b): on loading it, after its
migrations, the NFL comes in once from the current base world: its conferences and divisions, its
32 teams, their players and the free agents (renumbered after the save's own rows where they
would clash), as members for the career's season. The NFL's season is then set up by the career
loop (``nfl.season.ensure``): scheduled when the date allows, else from the next season, with a
note."""

import json
from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, Engine, func, select

from cfbcoach.career.meta import read_career
from cfbcoach.nfl.teams import has_nfl
from cfbcoach.persistence.schema import (
    conference,
    game_meta,
    membership,
    player,
    player_attr,
    team,
)
from cfbcoach.world.leagues import NFL


def _rows(conn: Connection, table: Any, where: Any) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in conn.execute(select(table).where(where)
                                                   .order_by(*table.primary_key.columns))]


def _next_id(conn: Connection, column: Any, at_least: int = 1) -> int:
    return max(int(conn.execute(select(func.max(column))).scalar() or 0) + 1, at_least)


def _columns(table: Any, row: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k in table.c}


def _without_clashes(conn: Connection, column: Any,
                     rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``rows`` with the EA ids the save already uses left out: Madden's ids overlap College
    Football's, and a save from before v11 still has its column UNIQUE on them (migrations.py,
    v11). Nothing in a career reads them; they only say where a world's row came from."""
    used: set[int] = set(conn.execute(select(column).where(column.is_not(None))).scalars())
    return [{**r, column.name: None} if r[column.name] in used else r for r in rows]


def add_nfl(save: Engine, base: Engine) -> bool:
    """Bring the NFL into ``save`` from ``base`` when the save has no NFL and the base world has
    one. True when it did (committed)."""
    with base.connect() as src:
        if not has_nfl(src):
            return False
        confs = _rows(src, conference, conference.c.league == NFL)
        teams = _rows(src, team, team.c.league == NFL)
        team_ids = {int(t["id"]) for t in teams}
        members = [m for m in _rows(src, membership, membership.c.team_id.in_(team_ids))]
        pros = _rows(src, player, player.c.years_pro.is_not(None))
        attrs = _rows(src, player_attr, player_attr.c.player_id.in_([p["id"] for p in pros]))
        world = src.execute(select(game_meta.c.value).where(game_meta.c.key == "world")).scalar()
    with save.connect() as conn:
        if has_nfl(conn) or not teams:
            return False
        season = read_career(conn).season
        teams = _without_clashes(conn, team.c.ea_team_id, teams)
        pros = _without_clashes(conn, player.c.ea_id, pros)
        start = _next_id(conn, conference.c.id)
        conf_map = {int(c["id"]): start + i for i, c in enumerate(confs)}
        start = _next_id(conn, team.c.id)
        team_map = {int(t["id"]): start + i for i, t in enumerate(teams)}
        taken = _next_id(conn, player.c.id)
        offset = 0 if not pros or taken <= min(int(p["id"]) for p in pros) \
            else taken - min(int(p["id"]) for p in pros)
        conn.execute(conference.insert(), [_columns(conference, {**c, "id": conf_map[c["id"]]})
                                           for c in confs])
        conn.execute(team.insert(), [_columns(team, {**t, "id": team_map[t["id"]]})
                                     for t in teams])
        latest = max(int(m["season"]) for m in members)
        conn.execute(membership.insert(), [
            _columns(membership, {**m, "season": season, "team_id": team_map[m["team_id"]],
                                  "conference_id": conf_map[m["conference_id"]]})
            for m in members if int(m["season"]) == latest])
        shift = season - latest  # the pros' college years, as of the career's season
        conn.execute(player.insert(), [_columns(player, {
            **p, "id": int(p["id"]) + offset,
            "team_id": None if p["team_id"] is None else team_map[p["team_id"]],
            "enrolled_season": None if p["enrolled_season"] is None
            else int(p["enrolled_season"]) + shift,
            "last_season": None if p["last_season"] is None else int(p["last_season"]) + shift,
        }) for p in pros])
        conn.execute(player_attr.insert(), [_columns(player_attr, {
            **a, "player_id": int(a["player_id"]) + offset}) for a in attrs])
        if world is not None:  # the NFL's build record (and the real schedule, when it has it)
            raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == "world")).scalar()
            try:
                mine = json.loads(raw) if raw else {}
                theirs = json.loads(world)
            except ValueError:
                mine, theirs = {}, {}
            if isinstance(mine, dict) and isinstance(theirs, dict) and "nfl" in theirs:
                mine["nfl"] = theirs["nfl"]
                conn.execute(game_meta.update().where(game_meta.c.key == "world")
                             .values(value=json.dumps(mine)))
        conn.commit()
    return True
