# Adapted from footsim backend/src/footsim/world/college/coach.py @124b08b
"""The user's chances with a prospect (docs/SEASON.md, "Recruiting chances"): Good fit, Reach,
Long shot or Out of reach, the label every prospect shows and the Prospects list's "Realistic for
you" filter keeps (good fits and reaches).

A cheap per-row score, recruiting.yaml's ``chances``: the program's prestige against what a
prospect of his rank expects (interest.py's prestige factor), how close the campus is (its
proximity factor), and where the user stands with him (his interest rank among the programs
recruiting him, as the board counts it), weighted and summed. It reads only the prospect's row,
the user's program and one grouped query for the standings: no board.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from typing import Any

from sqlalchemy import Connection, select, text

from cfbcoach.defs.recruiting import RecruitingDefs, load_recruiting
from cfbcoach.persistence.schema import team
from cfbcoach.recruiting import interest as model
from cfbcoach.recruiting.prospects import along
from cfbcoach.recruiting.tables import COMMITTED, OPEN

REALISTIC = ("good", "reach")


@dataclass(frozen=True)
class Program:
    """The user's program as the chances read it."""

    id: int
    prestige: int
    latitude: float
    longitude: float
    region: str


def program(conn: Connection, team_id: int, defs: RecruitingDefs | None = None) -> Program:
    defs = defs or load_recruiting()
    r = conn.execute(select(team.c.prestige, team.c.state, team.c.latitude, team.c.longitude)
                     .where(team.c.id == team_id)).one()
    home = defs.states.get(r.state)
    return Program(team_id, int(r.prestige), float(r.latitude), float(r.longitude),
                   home.region if home is not None else "")


def standings(conn: Connection, team_id: int, class_year: int,
              recruit_ids: Iterable[int] | None = None) -> dict[int, int]:
    """Where the user stands with each prospect he has interest from: 1 + the other programs
    keener than him (as the board's ``standing``)."""
    ids = None if recruit_ids is None else sorted({int(i) for i in recruit_ids})
    if ids is not None and not ids:
        return {}
    sql = ("SELECT m.recruit_id, COUNT(o.team_id) FROM recruit_interest m "
           "JOIN recruit r ON r.id = m.recruit_id "
           "LEFT JOIN recruit_interest o ON o.recruit_id = m.recruit_id "
           "AND o.team_id != m.team_id AND o.interest > m.interest "
           "WHERE m.team_id = :me AND r.class_year = :year")
    if ids is not None:
        sql += f" AND m.recruit_id IN ({', '.join(str(i) for i in ids)})"
    rows = conn.execute(text(sql + " GROUP BY m.recruit_id"), {"me": team_id, "year": class_year})
    return {int(rid): 1 + int(n) for rid, n in rows}


@cache
def _miles(state: str, lat: float, lon: float) -> tuple[float, bool, str]:
    home = load_recruiting().states.get(state)
    if home is None:
        return 1000.0, False, ""
    return model.miles(home.lat, home.lon, lat, lon), True, home.region


def chance(me: Program, *, national_rank: int, state: str, status: str, team_id: int | None,
           standing: int | None, defs: RecruitingDefs | None = None) -> dict[str, Any] | None:
    """docs/SEASON.md's Chance; null once his recruitment is over (signed, enrolled, gone)."""
    if status not in (OPEN, COMMITTED):
        return None
    defs = defs or load_recruiting()
    cfg, icfg = defs.rules.chances, defs.rules.interest
    expects = along(icfg.expected_prestige, national_rank)
    distance, known, region = _miles(state, me.latitude, me.longitude)
    out = {"expects": round(expects), "prestige": me.prestige, "miles": round(distance),
           "standing": standing}
    if status == COMMITTED and team_id == me.id:
        return {**out, "label": "good"}
    near = model.proximity_factor(icfg, distance, known and region == me.region)
    score = (cfg.prestige_weight * model.prestige_factor(icfg, me.prestige, national_rank)
             + cfg.proximity_weight * near)
    if standing is None:
        score += cfg.not_recruiting
    else:
        score += next((bonus for top, bonus in cfg.standing if standing <= top),
                      cfg.standing[-1][1])
    if status == COMMITTED:
        score -= cfg.committed_elsewhere
    label = next((name for cut, name in cfg.labels if score >= cut), "out_of_reach")
    return {**out, "label": label}
