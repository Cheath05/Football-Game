"""Positions thin next season: the depth chart's warnings (docs/SEASON.md, "Player information").

A position needs its starting slots on the depth chart (management.yaml's ``depth.slots``) and
``backups`` more (roster_tools.yaml). Next season it has the roster plan's count
(career/rosterplan.py): the returners it counts on (with eligibility left and not likely to leave
for the draft or the portal), the transfers committed to the team and the class's commitments.
Short of the need, the position is thin. The plan also says when no returner is good enough to
start (its starting places for the portal).
"""

from datetime import date
from typing import Any

from sqlalchemy import Connection

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.teams import Teams
from cfbcoach.defs.management import load_management
from cfbcoach.defs.roster_tools import load_roster_tools
from cfbcoach.domain.positions import BY_KEY as POSITIONS


def thin_positions(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """The roster plan's positions short of their starters and backups next season, in the
    plan's order."""
    slots = load_management().depth.slots
    backups = load_roster_tools().backups
    out = []
    for p in plan["positions"]:
        position = p["position"]
        starters = len(slots.get(position, ())) or int(p["starters"])
        needed = starters + backups.get(position, 0)
        have = int(p["projected"])
        if have >= needed:
            continue
        info = POSITIONS.get(position)
        out.append({
            "position": position, "label": info.label if info else position,
            "starters": starters, "backups": backups.get(position, 0), "needed": needed,
            "returning": sum(1 for x in p["returning"] if x["counted"]),
            "leaving": sum(1 for x in p["returning"] if not x["counted"]),
            "transfers": len(p["transfers"]), "commits": len(p["commits"]),
            "projected": have, "short": needed - have,
            "no_starter": int(p["from_portal"]) > 0})
    return out


def thin_view(conn: Connection, meta: CareerMeta, teams: Teams) -> dict[str, Any]:
    """ThinOut: next season's thin positions, and whether the transfer portal is open (the
    warnings link to it then)."""
    from cfbcoach.career.portal import window_state
    from cfbcoach.career.rosterplan import roster_plan

    plan = roster_plan(conn, meta, teams)
    window = window_state(conn, meta, date.fromisoformat(meta.game_date))
    return {"season": meta.season, "next_season": plan["next_season"],
            "portal_open": window["state"] == "open", "positions": thin_positions(plan)}
