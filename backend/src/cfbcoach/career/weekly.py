"""Home's to-do card (docs/SEASON.md, "The weekly flow"): what needs the user this week, each with
where to fix it. Worked out when asked, from the career as it stands; the one thing kept is which
game the user last set his game plan for (game_meta ``weekly_plan``), so "set your game plan"
goes away once he has looked at it for this opponent.

Items, most pressing first:

- a starting spot on the depth chart with no healthy player listed for it (a hole);
- an injured player still listed as a starter (the engine plays his backup, but the chart says
  otherwise);
- no game plan set for the coming opponent (once the game is ``plan_days`` away);
- recruiting: the board empty, hours unplanned, scouting points unused, official-visit places at
  a home game coming up, and the early signing period or Signing Day close with offers out to
  prospects still deciding. None while the recruiting assistant runs the board.

The numbers are weekly.yaml's ``todo``.
"""

import json
from datetime import date
from typing import Any

from sqlalchemy import Connection, or_, select

from cfbcoach.career.coach import read_coach
from cfbcoach.career.depth import CHART_KEYS, hurt_players, read_depth
from cfbcoach.career.meta import CareerMeta, read_career
from cfbcoach.defs.management import load_management
from cfbcoach.defs.weekly import TodoDef, load_weekly
from cfbcoach.persistence.schema import game, game_meta, player, team

PLAN_KEY = "weekly_plan"  # game_meta: {"game_id": the game the user last set his plan for}

DEPTH = {"to": "/roster", "search": {"view": "depth"}}
RECRUITING = {"to": "/recruiting"}
PLAYBOOK = {"to": "/playbook"}


def _item(key: str, kind: str, title: str, detail: str | None, link: dict[str, Any],
          action: str | None = None) -> dict[str, Any]:
    return {"key": key, "kind": kind, "title": title, "detail": detail, "link": link,
            "action": action}


def _days(meta: CareerMeta, day: str) -> int:
    return (date.fromisoformat(day) - date.fromisoformat(meta.game_date)).days


def _when(days: int) -> str:
    return "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"


def _user_id(conn: Connection, meta: CareerMeta) -> int:
    return int(conn.execute(select(team.c.id).where(team.c.key == meta.team)).scalar_one())


def _school(conn: Connection, team_id: int, fallback: str) -> str:
    """A team's school name (one row: the card is read on every Home)."""
    found = conn.execute(select(team.c.school).where(team.c.id == team_id)).scalar()
    return str(found) if found is not None else fallback


def next_user_game(conn: Connection, meta: CareerMeta, user_id: int) -> Any | None:
    """The user's next game still to play this season (its ``game`` row, or an NFL user's
    ``nfl_game`` row), if any."""
    if meta.league == "nfl":
        from cfbcoach.nfl.season import next_club_game

        return next_club_game(conn, meta, user_id)
    return conn.execute(select(game).where(
        game.c.season == meta.season, game.c.status == "scheduled",
        or_(game.c.home_id == user_id, game.c.away_id == user_id))
        .order_by(game.c.date, game.c.week, game.c.key).limit(1)).first()


# --- The game plan's marker ---------------------------------------------------------------------


def plan_checked(conn: Connection) -> int | None:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == PLAN_KEY)).scalar()
    if raw is None:
        return None
    found = json.loads(raw).get("game_id")
    return int(found) if isinstance(found, int) else None


def mark_plan_checked(conn: Connection) -> None:
    """The user has set (or kept) his game plan for his next game (a write)."""
    meta = read_career(conn)
    upcoming = next_user_game(conn, meta, _user_id(conn, meta))
    conn.execute(game_meta.delete().where(game_meta.c.key == PLAN_KEY))
    conn.execute(game_meta.insert(), [{"key": PLAN_KEY, "value": json.dumps(
        {"game_id": None if upcoming is None else int(upcoming.id)})}])


# --- The card -----------------------------------------------------------------------------------


def todo(conn: Connection) -> dict[str, Any]:
    """docs/SEASON.md's TodoOut: the items, most pressing first (``max_items`` of them), and how
    many there were in all."""
    cfg = load_weekly().todo
    meta = read_career(conn)
    coach = read_coach(conn)
    if coach is not None and coach.status != "employed":
        return {"items": [], "total": 0}
    user_id = _user_id(conn, meta)
    # The depth chart matters while a game is to come: not in the offseason, nor once the
    # postseason has nothing left for the team (an injury "out for the season" then is old news).
    playing = meta.phase in ("preseason", "regular") or (
        meta.phase == "postseason" and next_user_game(conn, meta, user_id) is not None)
    items = [*(_depth_items(conn, user_id, meta.league) if playing else []),
             *_plan_items(conn, meta, user_id, cfg)]
    if meta.league == "nfl":
        items = [*_office_items(conn, meta), *items, *_staff_items(conn, user_id)]
    else:
        items += _recruiting_items(conn, meta, user_id, cfg)
    return {"items": items[:cfg.max_items], "total": len(items)}


def _office_items(conn: Connection, meta: CareerMeta) -> list[dict[str, Any]]:
    """What an NFL user's front office has to decide by today (nfl/user_stops.py)."""
    from cfbcoach.nfl import user_stops

    return [_item(f"office-{s.key}", "office", s.label, getattr(s, "detail", "") or None,
                  {"to": s.page})
            for s in user_stops.pending(conn, meta, date.fromisoformat(meta.game_date))]


def _staff_items(conn: Connection, user_id: int) -> list[dict[str, Any]]:
    """The open coordinator jobs of an NFL user's club."""
    from cfbcoach.nfl import coaches

    names = load_management().staff.roles
    have = coaches.by_role(conn, user_id)
    return [_item(f"staff-{r}", "staff", f"You have no {names[r].name.lower()}",
                  "Your play-calling suffers while the job is open.", {"to": "/staff"})
            for r in coaches.ROLES if r not in have]


NO_NEED = ("FB",)  # positions a pro roster may leave empty


def _depth_items(conn: Connection, user_id: int, league: str = "ncaa") -> list[dict[str, Any]]:
    stored = read_depth(conn, user_id)
    if not stored:
        return []
    slots = load_management().depth.slots
    ids = sorted({i for v in stored.values() for i in v})
    people = {int(r.id): r for r in conn.execute(
        select(player.c.id, player.c.first_name, player.c.last_name, player.c.position)
        .where(player.c.id.in_(ids), player.c.team_id == user_id,
               player.c.status == "active"))}
    hurt = hurt_players(conn, ids, league)
    holes, injured = [], []
    for position in CHART_KEYS:
        starting = len(slots.get(position, ()))
        if not starting:
            continue
        listed = [i for i in stored.get(position, []) if i in people]
        healthy = [i for i in listed if i not in hurt]
        if league == "nfl" and position in NO_NEED and not listed:
            continue  # a club without one: a back or a tight end fills in
        if len(healthy) < starting:
            short = starting - len(healthy)
            spots = "the starting spot" if starting == 1 else \
                f"{short} of the {starting} starting spots"
            holes.append(_item(
                f"hole-{position}", "depth", f"{position}: no healthy player for {spots}",
                "The game picks someone from the roster: set who plays.", DEPTH))
            continue
        for i in listed[:starting]:
            h = hurt.get(i)
            if h is None:
                continue
            p = people[i]
            out = "out for the season" if h.season_ending else \
                f"out {int(h.injury_weeks)} week{'s' if int(h.injury_weeks) != 1 else ''}"
            injured.append(_item(
                f"injured-{position}-{i}", "injury",
                f"{p.first_name} {p.last_name} ({position}) is hurt but listed as a starter",
                f"{(h.injury or 'Injured').capitalize()}, {out}: his backup plays.", DEPTH))
    return holes + injured


def _plan_items(conn: Connection, meta: CareerMeta, user_id: int,
                cfg: TodoDef) -> list[dict[str, Any]]:
    if meta.phase not in ("regular", "postseason"):
        return []
    upcoming = next_user_game(conn, meta, user_id)
    if upcoming is None or _days(meta, upcoming.date) > cfg.plan_days:
        return []
    if plan_checked(conn) == int(upcoming.id):
        return []
    other = upcoming.away_id if upcoming.home_id == user_id else upcoming.home_id
    school = _school(conn, int(other), "your opponent")
    return [_item("plan", "plan", f"Set your game plan for {school}",
                  "Read the scouting report, then adjust your sliders or load a saved plan.",
                  PLAYBOOK, action="plan_checked")]


def _recruiting_items(conn: Connection, meta: CareerMeta, user_id: int,
                      cfg: TodoDef) -> list[dict[str, Any]]:
    from cfbcoach.recruiting import cycle
    from cfbcoach.recruiting.actions import planned_hours
    from cfbcoach.recruiting.hooks import calendar_of, read_state
    from cfbcoach.recruiting.programs import user_home_games

    state = read_state(conn)
    if state is None or state.class_year != meta.season + 1 or state.signing_done or state.auto:
        return []
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=state.auto, user_only=True)
    rules = board.defs.rules
    mine = {rid: row for rid, row in board.by_team.get(board.user_id, {}).items()
            if row.on_board and board.prospects[rid].status not in cycle.FINAL}
    items: list[dict[str, Any]] = []
    cal = calendar_of(meta)
    deciding = [rid for (rid, tid), o in board.offers.items()
                if tid == board.user_id and o.status == cycle.OFFERED
                and board.prospects[rid].status == "open"]
    for key, label, day, done in (
            ("early", "The early signing period ends", cal.early_signing.end, state.early_done),
            ("signing", "National Signing Day is", cal.signing_day, False)):
        days = _days(meta, day.isoformat())
        if done or not 0 <= days <= cfg.signing_days or not deciding:
            continue
        n = len(deciding)
        items.append(_item(
            f"deadline-{key}", "deadline", f"{label} {_when(days)}",
            f"{n} prospect{'s' if n != 1 else ''} you've offered {'is' if n == 1 else 'are'} "
            "still deciding: call, text or bring them in for a visit.", RECRUITING))
        break  # the nearer deadline says it
    if not mine:
        items.append(_item("board-empty", "recruiting", "Your recruiting board is empty",
                           "Add prospects to recruit them each week.",
                           {"to": "/recruiting", "search": {"tab": "prospects"}}))
    else:
        budget, planned = cycle.user_budget(board), planned_hours(board)
        if budget > 0 and (budget - planned) / budget >= cfg.recruiting_unused:
            items.append(_item(
                "recruiting-hours", "recruiting",
                f"{budget - planned:.1f} of {budget:.1f} recruiting hours unplanned",
                "Plan calls, texts and visits before the week's recruiting step, or tap "
                "Contact top targets.", RECRUITING))
    if cfg.scouting_unused and state.scouting_left >= rules.scouting.cost:
        items.append(_item("scouting", "recruiting",
                           f"{state.scouting_left} scouting points left this week",
                           "They don't carry over: scout prospects you're unsure of.",
                           {"to": "/recruiting", "search": {"tab": "prospects"}}))
    if mine:
        home = user_home_games(conn, meta.season, user_id, meta.game_date,
                               cal.signing_day.isoformat())
        visits = [v for v in board.visits if v.team_id == board.user_id
                  and v.status != cycle.CANCELLED]
        for game_id, when, opponent in home[:1]:
            days = _days(meta, when)
            room = rules.visits.official.per_game - sum(1 for v in visits if v.game_id == game_id)
            if 0 <= days <= cfg.visit_days and room > 0:
                school = _school(conn, int(opponent), "a visitor")
                items.append(_item(
                    f"visits-{game_id}", "recruiting",
                    f"Room for {room} official visitor{'s' if room != 1 else ''} vs {school}",
                    f"Your home game {_when(days)}: a visit there sways a prospect.",
                    RECRUITING))
    return items
