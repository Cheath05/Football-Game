"""A career saved before the NFL (docs/NFL.md "What's built", N2b): on loading it, after its
migrations, the NFL comes in once from the current base world: its conferences and divisions, its
32 teams, their players and the free agents (renumbered after the save's own rows where they
would clash), as members for the career's season. The NFL's season is then set up by the career
loop (``nfl.season.ensure``): scheduled when the date allows, else from the next season, with a
note.

**The pros' years.** The base world's pros are as of its season (2026). In a career that meets them
in 2029 they are the same players at the same ages, so everything tied to the year moves with the
career: birth dates, college years. Versions 1.37 to 1.39 left the birth dates behind, and carried
the pros from season to season without a year of aging (the front offices came in 1.40), so a
career's pros could be years too old for their experience and ratings. ``right_years`` puts such a
career right when it opens."""

import json
from collections import Counter
from collections.abc import Mapping
from datetime import date
from typing import Any

from sqlalchemy import Connection, Engine, bindparam, func, select, update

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
from cfbcoach.world.nfl import FREE_AGENT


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


def years_later(born: str | None, years: int) -> str | None:
    """An ISO birth date ``years`` later (29 February becomes the 28th in a common year)."""
    if born is None or not years:
        return born
    day = date.fromisoformat(born)
    try:
        return day.replace(year=day.year + years).isoformat()
    except ValueError:
        return day.replace(year=day.year + years, day=28).isoformat()


def _latest(src: Connection) -> int:
    """The season the base world's NFL is as of."""
    return int(src.execute(select(func.max(membership.c.season)).join(
        team, team.c.id == membership.c.team_id).where(team.c.league == NFL)).scalar_one())


def right_years(conn: Connection, src: Connection) -> int:
    """Put the birth dates and college years of a career's pros right where they are out of step
    with the career (see the module's docstring). Returns how many players changed (not
    committed): none the next time, and none in a career that never went wrong.

    Only the pros the base world brought in are looked at, matched by key: rookies who came out of
    a college in the career are never touched. A pro still playing has aged once for every season
    added to his ``years_pro``; the seasons before that, the career's league stood still, so his
    dates belong that many years later than the base world's. The whole league is judged together,
    by what most players show, so a base world with corrected players changes nothing."""
    base = {r.key: r for r in src.execute(select(
        player.c.key, player.c.birth_date, player.c.enrolled_season, player.c.years_pro)
        .where(player.c.years_pro.is_not(None)))}
    pros = [r for r in conn.execute(select(
        player.c.id, player.c.key, player.c.birth_date, player.c.enrolled_season,
        player.c.last_season, player.c.years_pro, player.c.status)
        .where(player.c.years_pro.is_not(None)))
        if r.key in base and r.birth_date and base[r.key].birth_date]
    playing = [r for r in pros if r.status in ("active", FREE_AGENT)]
    if not playing:
        return 0
    since = read_career(conn).season - _latest(src)
    still = Counter(since - (int(r.years_pro) - int(base[r.key].years_pro)) for r in playing)
    born = Counter(int(r.birth_date[:4]) - int(base[r.key].birth_date[:4]) for r in playing)
    college = Counter(int(r.enrolled_season) - int(base[r.key].enrolled_season) for r in playing)
    shift = still.most_common(1)[0][0]
    ages, schools = shift - born.most_common(1)[0][0], shift - college.most_common(1)[0][0]
    if shift < 0 or (ages == 0 and schools == 0):
        return 0
    conn.execute(update(player).where(player.c.id == bindparam("pid")).values(
        birth_date=bindparam("bd"), enrolled_season=bindparam("en"), last_season=bindparam("la")),
        [{"pid": r.id, "bd": years_later(r.birth_date, ages),
          "en": int(r.enrolled_season) + schools, "la": int(r.last_season) + schools}
         for r in pros])
    return len(pros)


def add_nfl(save: Engine, base: Engine) -> bool:
    """Bring the NFL into ``save`` from ``base`` when the save has no NFL and the base world has
    one; when the save has it, put its pros' years right (``right_years``). True when it wrote
    something (committed)."""
    with base.connect() as src, save.connect() as conn:
        if not has_nfl(src):
            return False
        if has_nfl(conn):
            changed = right_years(conn, src)
            conn.commit()
            return changed > 0
    with base.connect() as src:
        confs = _rows(src, conference, conference.c.league == NFL)
        teams = _rows(src, team, team.c.league == NFL)
        team_ids = {int(t["id"]) for t in teams}
        members = [m for m in _rows(src, membership, membership.c.team_id.in_(team_ids))]
        pros = _rows(src, player, player.c.years_pro.is_not(None))
        attrs = _rows(src, player_attr, player_attr.c.player_id.in_([p["id"] for p in pros]))
        world = src.execute(select(game_meta.c.value).where(game_meta.c.key == "world")).scalar()
    with save.connect() as conn:
        if not teams:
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
        shift = season - latest  # the pros as they are, as of the career's season
        conn.execute(player.insert(), [_columns(player, {
            **p, "id": int(p["id"]) + offset,
            "team_id": None if p["team_id"] is None else team_map[p["team_id"]],
            "birth_date": years_later(p["birth_date"], shift),
            "enrolled_season": int(p["enrolled_season"]) + shift,
            "last_season": int(p["last_season"]) + shift,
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
