"""The user's playbooks and game plan (docs/SEASON.md, "M6: scheme"): ``team_scheme``'s offense,
defense and plan (engine.inputs.GamePlan's sliders, 0-100; a slider left out, or null, takes the
playbook's default), how well his roster fits each playbook, and his coordinators' favourites.
"""

import json
from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, select, update

from cfbcoach.career.meta import CareerError, CareerMeta
from cfbcoach.career.sim import Simulator
from cfbcoach.career.teams import TeamRow
from cfbcoach.persistence.schema import staff, team_scheme

PLAN_FIELDS = ("run_pass", "tempo", "deep_shots", "blitz_rate", "shell", "man_zone", "press",
               "fourth_down", "two_point")


def catalog() -> dict[str, list[dict[str, str]]]:
    from cfbcoach.engine import playbook_catalog

    return playbook_catalog()


def read_scheme(conn: Connection, meta: CareerMeta, user: TeamRow,
                sim: Simulator) -> dict[str, Any]:
    """docs/SEASON.md's SchemeOut."""
    row = conn.execute(select(team_scheme).where(team_scheme.c.team_id == user.id)).first()
    if row is None:
        raise CareerError("you have no club to coach now" if user.level == "NFL"
                          else "the team has no playbooks")
    stored = json.loads(row.plan or "{}")
    offense_fit, defense_fit = sim.playbook_scores(conn, [user.key], season=meta.season)[user.key]
    coaches = {r.role: r for r in conn.execute(
        select(staff.c.role, staff.c.first_name, staff.c.last_name, staff.c.offense,
               staff.c.defense).where(staff.c.team_id == user.id,
                                      staff.c.status == ("nfl" if user.level == "NFL"
                                                         else "active"),
                                      staff.c.role.in_(("OC", "DC"))))}

    def coordinator(role: str, side: str) -> dict[str, Any] | None:
        c = coaches.get(role)
        return None if c is None else {"name": f"{c.first_name} {c.last_name}",
                                       "prefers": getattr(c, side)}

    return {"offense": row.offense, "defense": row.defense,
            "plan": {k: stored.get(k) for k in PLAN_FIELDS},
            "fit": {"offense": {k: round(v, 2) for k, v in sorted(offense_fit.items())},
                    "defense": {k: round(v, 2) for k, v in sorted(defense_fit.items())}},
            "coordinators": {"offense": coordinator("OC", "offense"),
                             "defense": coordinator("DC", "defense")},
            "catalog": catalog(),
            "defaults": plan_defaults(row.offense, row.defense)}


def plan_defaults(offense: str, defense: str) -> dict[str, int]:
    """The two playbooks' own slider values (what a null slider plays at)."""
    from cfbcoach.engine.config import load_football

    fb = load_football()
    out: dict[str, int] = {}
    if offense in fb.offense_books:
        out.update(fb.offense_books[offense].plan.model_dump())
    if defense in fb.defense_books:
        out.update(fb.defense_books[defense].plan.model_dump())
    return {k: int(v) for k, v in out.items() if k in PLAN_FIELDS}


def set_scheme(conn: Connection, team_id: int, *, offense: str | None, defense: str | None,
               plan: Mapping[str, int | None] | None) -> None:
    """Change the user's playbooks and sliders (each left out stays as it is; a null slider
    goes back to the playbook's default). ``CareerError`` for an unknown playbook or slider."""
    books = catalog()
    problems = []
    if offense is not None and offense not in {b["key"] for b in books["offense"]}:
        problems.append(f"no offensive playbook {offense!r}")
    if defense is not None and defense not in {b["key"] for b in books["defense"]}:
        problems.append(f"no defensive playbook {defense!r}")
    for k, v in (plan or {}).items():
        if k not in PLAN_FIELDS:
            problems.append(f"no game-plan slider {k!r}")
        elif v is not None and not (isinstance(v, int) and 0 <= v <= 100):
            problems.append(f"{k}: {v!r} is not 0-100")
    if problems:
        raise CareerError("; ".join(problems))
    row = conn.execute(select(team_scheme).where(team_scheme.c.team_id == team_id)).one()
    stored = json.loads(row.plan or "{}")
    for k, v in (plan or {}).items():
        if v is None:
            stored.pop(k, None)
        else:
            stored[k] = v
    conn.execute(update(team_scheme).where(team_scheme.c.team_id == team_id).values(
        offense=offense or row.offense, defense=defense or row.defense,
        plan=json.dumps({k: stored[k] for k in PLAN_FIELDS if k in stored})))
    from cfbcoach.career.weekly import mark_plan_checked

    mark_plan_checked(conn)  # Home's to-do: the plan is set for the coming game
