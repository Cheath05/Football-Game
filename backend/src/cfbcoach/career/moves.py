# Adapted from footsim backend/src/footsim/api/routes.py (a club's recent transfers) @124b08b
"""A team's recent moves (docs/SEASON.md, "A team's recent moves"): its transfers in and out
through the portal, its signed recruits, its underclassmen who declared early for the draft and
its coaching changes, newest first.

The portal and signings carry their dates. Declarations and coaching changes are kept by season
only, so they take the day they happen on in that season's calendar (or today, if that is still
to come): the national championship (declarations, at the season's end) and the day after the
regular season (the coaching carousel; a hire or firing in the season shows on today's date).
"""

from datetime import date
from typing import Any

from sqlalchemy import Connection, or_, select

from cfbcoach.career.meta import read_career
from cfbcoach.career.postseason import title_setup_date
from cfbcoach.career.queries import NotFound
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.management import load_management
from cfbcoach.history.tables import draft_entry
from cfbcoach.persistence.schema import player, portal_entry, staff, staff_history
from cfbcoach.recruiting.hooks import calendar_of
from cfbcoach.recruiting.tables import ENROLLED, SIGNED, recruit

LIMIT = 60  # moves listed, newest first
STAFF_EVENTS = ("hired", "fired", "retired", "left", "replaced", "poached")


def team_moves(conn: Connection, key: str) -> dict[str, Any]:
    """docs/SEASON.md's MovesOut."""
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    t = teams.by_key.get(key)
    if t is None:
        raise NotFound(f"no team {key!r}")
    seasons: dict[int, tuple[str, str]] = {}

    def season_days(season: int) -> tuple[str, str]:
        """(the carousel's day, the season's last day) of ``season``."""
        if season not in seasons:
            cal = calendar_of(meta, season)
            final = max((d for r in cal.cfp_rounds for d in r.days), default=cal.bowls.end)
            seasons[season] = (title_setup_date(cal).isoformat(), final.isoformat())
        return seasons[season]

    def brief(team_id: int | None) -> dict[str, Any] | None:
        return None if team_id is None or team_id not in teams.by_id else \
            teams.by_id[team_id].brief()

    moves: list[dict[str, Any]] = []
    people = {}
    entries = list(conn.execute(select(portal_entry).where(or_(
        portal_entry.c.from_team_id == t.id, portal_entry.c.to_team_id == t.id))))
    declared = list(conn.execute(select(draft_entry).where(draft_entry.c.team_id == t.id,
                                                           draft_entry.c.declared)))
    ids = {int(e.player_id) for e in entries} | {int(d.player_id) for d in declared}
    if ids:
        people = {int(r.id): r for r in conn.execute(select(
            player.c.id, player.c.first_name, player.c.last_name, player.c.position)
            .where(player.c.id.in_(sorted(ids))))}

    def who(pid: int) -> dict[str, Any]:
        p = people.get(pid)
        return {"id": pid, "name": f"{p.first_name} {p.last_name}" if p else "Unknown",
                "position": p.position if p else ""}

    for e in entries:
        pid = int(e.player_id)
        landed = e.status in ("committed", "signed") and e.to_team_id is not None
        if int(e.from_team_id) == t.id:
            moves.append({"date": e.committed if landed and e.committed else e.entered,
                          "kind": "transfer_out", "player": who(pid), "recruit_id": None,
                          "stars": None, "team": brief(int(e.to_team_id)) if landed else None,
                          "text": "Left through the transfer portal" if landed
                          else "Unsigned in the transfer portal" if e.status == "unsigned"
                          else "Entered the transfer portal"})
        elif landed and int(e.to_team_id) == t.id:
            moves.append({"date": e.committed or e.entered, "kind": "transfer_in",
                          "player": who(pid), "recruit_id": None, "stars": None,
                          "team": brief(int(e.from_team_id)),
                          "text": "Transferred in through the portal"})
    for r in conn.execute(select(recruit.c.id, recruit.c.first_name, recruit.c.last_name,
                                 recruit.c.position, recruit.c.stars, recruit.c.signed_on,
                                 recruit.c.class_year, recruit.c.player_id).where(
            recruit.c.team_id == t.id, recruit.c.status.in_((SIGNED, ENROLLED)))):
        moves.append({"date": r.signed_on or f"{int(r.class_year) - 1}-12-31",
                      "kind": "signed", "recruit_id": int(r.id), "stars": int(r.stars),
                      "player": {"id": int(r.player_id) if r.player_id is not None else None,
                                 "name": f"{r.first_name} {r.last_name}",
                                 "position": r.position},
                      "team": None, "text": f"Signed with the {r.class_year} class"})
    for d in declared:
        moves.append({"date": season_days(int(d.season))[1], "kind": "declared",
                      "player": who(int(d.player_id)), "recruit_id": None, "stars": None,
                      "team": None, "text": "Declared early for the NFL Draft"})
    roles = load_management().staff.roles
    for h in conn.execute(select(staff_history.c.season, staff_history.c.role,
                                 staff_history.c.event, staff_history.c.note,
                                 staff.c.first_name, staff.c.last_name)
                          .join(staff, staff.c.id == staff_history.c.staff_id)
                          .where(staff_history.c.team_id == t.id,
                                 staff_history.c.event.in_(STAFF_EVENTS))):
        role = roles[h.role].name if h.role in roles else h.role
        moves.append({"date": season_days(int(h.season))[0], "kind": "coach",
                      "player": None, "recruit_id": None, "stars": None,
                      "team": brief(teams.by_key[h.note].id) if h.event == "poached"
                      and h.note in teams.by_key else None,
                      "coach": f"{h.first_name} {h.last_name}",
                      "text": _coach_text(h.event, role)})
    for m in moves:
        m.setdefault("coach", None)
    today = date.fromisoformat(meta.game_date).isoformat()
    for m in moves:  # a season's dated-by-calendar moves that happened before that day
        m["date"] = min(m["date"], today)
    moves.sort(key=lambda m: (m["date"], m["kind"], m["coach"] or "",
                              (m["player"] or {}).get("name", "")), reverse=True)
    return {"team": t.brief(), "moves": moves[:LIMIT]}


def _coach_text(event: str, role: str) -> str:
    return {"hired": f"Hired as {role.lower()}", "fired": f"Fired as {role.lower()}",
            "retired": f"Retired as {role.lower()}", "left": f"Left as {role.lower()}",
            "replaced": f"Replaced as {role.lower()}",
            "poached": f"Hired away as {role.lower()}"}.get(event, f"{event} ({role})")
