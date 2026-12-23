# Adapted from footsim backend/src/footsim/world/tactic_presets.py @124b08b
"""The user's saved game plans (docs/SEASON.md, "Saved game plans"): name the playbooks and sliders
he has now and bring them back later.

A saved plan is both playbooks and every game-plan slider (a slider left at the playbook's default
stays that way), and the depth chart too when saved with it. Loading one makes it the team's
(``scheme.set_scheme``, with the same checks); players in a saved depth chart who have left the
team since are dropped, and each position is filled up behind the rest the engine's own way.
The limits are management.yaml's ``saved_plans``.
"""

import json
from typing import Any

from sqlalchemy import Connection, select, text

from cfbcoach.career import depth, scheme
from cfbcoach.career.meta import CareerError, CareerMeta
from cfbcoach.career.sim import Simulator
from cfbcoach.career.teams import TeamRow
from cfbcoach.defs.management import load_management
from cfbcoach.persistence.schema import player, saved_plan, team_scheme


def saved_plans(conn: Connection) -> list[dict[str, Any]]:
    """docs/SEASON.md's SavedPlan list, by name."""
    return [{"id": int(r.id), "name": r.name, "offense": r.offense, "defense": r.defense,
             "sliders": len(json.loads(r.plan or "{}")), "with_depth": r.depth is not None,
             "saved": r.saved}
            for r in conn.execute(select(saved_plan).order_by(saved_plan.c.name))]


def save_plan(conn: Connection, meta: CareerMeta, user: TeamRow, name: str,
              with_depth: bool) -> None:
    """Save the team's playbooks and sliders now as ``name`` (a plan saved under that name is
    replaced). ``CareerError`` for a bad name or a full list."""
    cfg = load_management().saved_plans
    name = " ".join(name.split())
    if not name or len(name) > cfg.name_length:
        raise CareerError(f"give it a name of 1 to {cfg.name_length} characters")
    row = conn.execute(select(team_scheme).where(team_scheme.c.team_id == user.id)).first()
    if row is None:
        raise CareerError("the team has no playbooks")
    exists = conn.execute(select(saved_plan.c.id).where(saved_plan.c.name == name)).first()
    count = len(conn.execute(select(saved_plan.c.id)).all())
    if exists is None and count >= cfg.max:
        raise CareerError(f"you can keep {cfg.max} game plans: delete one first")
    stored = json.loads(row.plan or "{}")
    chart = depth.read_depth(conn, user.id) if with_depth else None
    conn.execute(text(
        "INSERT INTO saved_plan (name, offense, defense, plan, depth, team_id, saved) "
        "VALUES (:n, :o, :d, :p, :c, :t, :s) ON CONFLICT(name) DO UPDATE SET "
        "offense = excluded.offense, defense = excluded.defense, plan = excluded.plan, "
        "depth = excluded.depth, team_id = excluded.team_id, saved = excluded.saved"),
        {"n": name, "o": row.offense, "d": row.defense,
         "p": json.dumps({k: stored[k] for k in scheme.PLAN_FIELDS if k in stored}),
         "c": None if chart is None else json.dumps(chart, sort_keys=True), "t": user.id,
         "s": meta.game_date})


def load_plan(conn: Connection, meta: CareerMeta, user: TeamRow, sim: Simulator,
              plan_id: int) -> dict[str, int]:
    """Make a saved plan the team's. Returns what happened to a saved depth chart: the players
    ``kept`` from it and those ``dropped`` (no longer on the team)."""
    row = conn.execute(select(saved_plan).where(saved_plan.c.id == plan_id)).first()
    if row is None:
        raise CareerError("no such saved game plan")
    stored = json.loads(row.plan or "{}")
    try:
        scheme.set_scheme(conn, user.id, offense=row.offense, defense=row.defense,
                          plan={k: stored.get(k) for k in scheme.PLAN_FIELDS})
    except CareerError as exc:  # e.g. a playbook since taken out of the game
        raise CareerError(f"this plan can't be loaded: {exc}") from exc
    if row.depth is None:
        return {"kept": 0, "dropped": 0}
    return _restore_depth(conn, meta, user, sim, json.loads(row.depth))


def _restore_depth(conn: Connection, meta: CareerMeta, user: TeamRow, sim: Simulator,
                   saved: dict[str, list[int]]) -> dict[str, int]:
    if user.level == "NFL":  # only the men who can dress
        from cfbcoach.nfl import club

        roster = set(club.active_roster(conn, user.id))
        auto = club.auto_chart(conn, meta, sim, user.id)
    else:
        roster = {int(i) for (i,) in conn.execute(select(player.c.id).where(
            player.c.team_id == user.id, player.c.status == "active"))}
        auto = sim.auto_depth(conn, user.key, season=meta.season)
    sizes = depth.chart_sizes()
    chart: dict[str, list[int]] = {}
    kept = dropped = 0
    for position in depth.CHART_KEYS:
        mine = [int(i) for i in saved.get(position, [])]
        here = list(dict.fromkeys(i for i in mine if i in roster))
        kept += len(here)
        dropped += len(set(mine)) - len(here)
        fill = [int(i) for i in auto.get(position, []) if int(i) not in here]
        chart[position] = (here + fill)[:sizes[position]]
    depth.validate(conn, user.id, chart)
    depth.write_depth(conn, user.id, chart)
    return {"kept": kept, "dropped": dropped}


def delete_plan(conn: Connection, plan_id: int) -> None:
    conn.execute(saved_plan.delete().where(saved_plan.c.id == plan_id))
