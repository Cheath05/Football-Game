"""Depth charts (docs/SEASON.md, "M6: depth chart"): the ``depth_chart`` table, a team's players
best first per engine position, plus "KR" and "PR" (the returners).

- The user's chart is filled the engine's own way (``Simulator.auto_depth``, so the two agree)
  when the career starts and at every rollover; the user edits it. AI teams have none: the
  engine orders them itself, the same way.
- An edit is validated: known positions, players on the team, nobody twice at a position, no
  more than the engine's chart holds. A player listed away from his own position (or one of
  management.yaml's ``depth.eligible``) is allowed but flagged.
- Injured players move down: the engine never sees them (``load_teams`` leaves them out), and the
  view lists them after the healthy ones; when they're back they're where the user put them.
- ``engine.load_teams`` plays any team with a stored chart from it, filling what it leaves out.
"""

import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.potential import class_of, potentials
from cfbcoach.career.season_start import start_overalls
from cfbcoach.career.sim import Simulator
from cfbcoach.defs.management import load_management
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.persistence.schema import depth_chart, player, player_state, team

CHART_KEYS = (*POSITION_KEYS, "KR", "PR")
RETURNERS = ("KR", "PR")


@cache
def chart_sizes() -> dict[str, int]:
    """How many players the engine charts at each position (football/composites.yaml)."""
    from cfbcoach.engine.config import load_football
    from cfbcoach.engine.game import composite_spec

    sizes = dict(composite_spec(load_football()).chart)
    return {**{p: int(sizes[p]) for p in POSITION_KEYS}, "KR": 1, "PR": 1}


def read_depth(conn: Connection, team_id: int) -> dict[str, list[int]]:
    """The team's stored chart (empty: none)."""
    return {r.position: [int(i) for i in json.loads(r.players)]
            for r in conn.execute(select(depth_chart).where(depth_chart.c.team_id == team_id))}


def write_depth(conn: Connection, team_id: int, chart: Mapping[str, Sequence[int]]) -> None:
    """Store ``chart``'s positions (others stay as they were)."""
    positions = sorted(chart)
    conn.execute(depth_chart.delete().where(depth_chart.c.team_id == team_id,
                                            depth_chart.c.position.in_(positions)))
    if positions:
        conn.execute(depth_chart.insert(), [
            {"team_id": team_id, "position": p, "players": json.dumps([int(i) for i in chart[p]])}
            for p in positions])


def fill_depth(conn: Connection, sim: Simulator, key: str, *, season: int) -> dict[str, list[int]]:
    """Replace ``key``'s chart with the engine's own ordering of its roster."""
    team_id = int(conn.execute(select(team.c.id).where(team.c.key == key)).scalar_one())
    auto = sim.auto_depth(conn, key, season=season)
    chart = {p: list(auto.get(p, [])) for p in CHART_KEYS}
    conn.execute(depth_chart.delete().where(depth_chart.c.team_id == team_id))
    write_depth(conn, team_id, chart)
    return chart


def stored_depths(conn: Connection, keys: Iterable[str]) -> dict[str, dict[str, list[int]]]:
    """Every stored chart among teams ``keys``, for ``load_teams``."""
    ids = {int(r.id): r.key for r in conn.execute(select(team.c.id, team.c.key)
                                                  .where(team.c.key.in_(sorted(set(keys)))))}
    out: dict[str, dict[str, list[int]]] = {}
    for r in conn.execute(select(depth_chart).where(depth_chart.c.team_id.in_(list(ids)))
                          .order_by(depth_chart.c.team_id, depth_chart.c.position)):
        out.setdefault(ids[int(r.team_id)], {})[r.position] = [int(i) for i in
                                                               json.loads(r.players)]
    return out


def eligible(chart_position: str, position: str) -> bool:
    """Whether a ``position`` player belongs at ``chart_position`` without a flag."""
    if chart_position in RETURNERS:
        return True
    allowed = load_management().depth.eligible.get(chart_position, ())
    return position == chart_position or position in allowed


def validate(conn: Connection, team_id: int, chart: Mapping[str, Sequence[int]],
             off: Collection[int] = ()) -> list[dict[str, Any]]:
    """Check an edit; ``CareerError`` lists what's wrong. Returns its flags: each player listed
    out of position, {"position", "player", "plays"}. ``off``: players of the team who can't be
    on the chart (an NFL club's practice squad and injured reserve)."""
    sizes = chart_sizes()
    roster = {int(r.id): r.position for r in conn.execute(
        select(player.c.id, player.c.position).where(player.c.team_id == team_id,
                                                     player.c.status == "active"))}
    problems: list[str] = []
    flags: list[dict[str, Any]] = []
    for position in sorted(chart, key=lambda p: (CHART_KEYS.index(p) if p in CHART_KEYS
                                                 else len(CHART_KEYS), p)):
        ids = list(chart[position])
        if position not in sizes:
            problems.append(f"{position!r} isn't a depth chart position")
            continue
        if len(ids) > sizes[position]:
            problems.append(f"{position}: {len(ids)} players, but the chart holds "
                            f"{sizes[position]}")
        twice = sorted({i for i in ids if ids.count(i) > 1})
        if twice:
            problems.append(f"{position}: listed twice: {twice}")
        strangers = [i for i in ids if i not in roster]
        if strangers:
            problems.append(f"{position}: not on the team: {strangers}")
        elif any(i in off for i in ids):
            problems.append(f"{position}: practice squad and injured reserve players can't play")
        for i in ids:
            if i in roster and not eligible(position, roster[i]):
                flags.append({"position": position, "player": i, "plays": roster[i]})
    if problems:
        raise CareerError("; ".join(problems))
    return flags


@dataclass(frozen=True)
class Hurt:
    injury: str | None
    injury_weeks: int
    season_ending: bool


def hurt_players(conn: Connection, ids: Iterable[int], league: str) -> dict[int, Hurt]:
    """The injured among players ``ids`` of a ``league`` team."""
    wanted = sorted(set(ids))
    if league == "nfl":
        from cfbcoach.nfl.tables import nfl_player_state as pros

        return {int(r.player_id): Hurt(r.injury, int(r.injury_weeks), False)
                for r in conn.execute(select(pros).where(pros.c.player_id.in_(wanted),
                                                         pros.c.injury_weeks > 0))}
    return {int(r.player_id): Hurt(r.injury, int(r.injury_weeks), bool(r.season_ending))
            for r in conn.execute(
                select(player_state.c.player_id, player_state.c.injury,
                       player_state.c.injury_weeks, player_state.c.season_ending)
                .where(player_state.c.player_id.in_(wanted), player_state.c.injury_weeks > 0))}


def depth_view(conn: Connection, team_id: int) -> dict[str, Any]:
    """docs/SEASON.md's DepthChartOut: each position's chart as it will play (the injured moved
    down), its starters' slots, and the out-of-position flags."""
    stored = read_depth(conn, team_id)
    sizes = chart_sizes()
    slots = load_management().depth.slots
    ids = sorted({i for v in stored.values() for i in v})
    people = {int(r.id): r for r in conn.execute(
        select(player.c.id, player.c.first_name, player.c.last_name, player.c.position,
               player.c.overall, player.c.jersey, player.c.team_id, player.c.enrolled_season,
               player.c.last_season, player.c.years_pro)
        .where(player.c.id.in_(ids)))}
    meta = read_career(conn)
    seen = potentials(conn, meta, ids)  # every row shows his class and potential
    starts = start_overalls(conn, meta.season, ids)  # and his change since the season began
    hurt = hurt_players(conn, ids, meta.league)
    positions = []
    for position in CHART_KEYS:
        listed = [i for i in stored.get(position, []) if i in people
                  and people[i].team_id == team_id]
        healthy = [i for i in listed if i not in hurt]
        order = healthy + [i for i in listed if i in hurt]
        rows = []
        for n, i in enumerate(order):
            p, h = people[i], hurt.get(i)
            rows.append({
                "id": i, "first_name": p.first_name, "last_name": p.last_name,
                "position": p.position, "jersey": p.jersey, "overall": int(p.overall),
                "depth": listed.index(i) + 1,
                "slot": slots[position][n] if h is None and n < len(slots[position]) else None,
                "out_of_position": not eligible(position, p.position),
                "injury": None if h is None else h.injury,
                "injury_weeks": 0 if h is None else h.injury_weeks,
                "season_ending": False if h is None else h.season_ending,
                **(class_of(int(p.enrolled_season), int(p.last_season), meta.season)
                   if p.years_pro is None else
                   {"class_year": 0, "class_label": "Pro", "seasons_left": 0,
                    "years_pro": int(p.years_pro)}),
                "potential": seen.get(i), "overall_start": starts.get(i)})
        positions.append({"position": position, "slots": list(slots[position]),
                          "size": sizes[position], "players": rows})
    return {"stored": bool(stored), "positions": positions}
