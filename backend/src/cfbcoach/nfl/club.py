"""The user's NFL club as he coaches it (docs/NFL.md, N4a): what makes its games his.

Its playbooks and game plan (``team_scheme``), depth chart (``depth_chart``), practice focus
(``team_state``) and coordinators (``staff``, status "nfl": nfl/coaches.py) are kept in the tables a
college team's are, under the club's id. No other club has any: the AI's play as they always did.

A game is his the same way however it is played. ``tactics`` gives the engine his side of the ball
wherever the NFL's teams are loaded (nfl/season.py's ``load_day``, for the season loop and a watched
game alike); ``before_game`` runs once on his game's day, before it (the week's practice, his chart
tidied); ``finished`` scales his players' injuries and writes the game in the news.

Tactics change choices, never ability: practice moves his coordinators' play-calling for the week
and how long injuries last. Pros don't grow in practice (nfl/careers.py ages them)."""

import json
from collections.abc import Iterable
from dataclasses import replace
from datetime import date
from typing import Any

from sqlalchemy import Connection, select, update

from cfbcoach.career.depth import (
    CHART_KEYS,
    chart_sizes,
    eligible,
    read_depth,
    stored_depths,
    write_depth,
)
from cfbcoach.career.meta import CareerError, CareerMeta
from cfbcoach.career.practice import focus_of, recovered, with_focus
from cfbcoach.career.sim import Played, Simulator
from cfbcoach.core.rng import chance, derive_random, randint
from cfbcoach.defs.management import load_management
from cfbcoach.defs.nfl_coach import load_nfl_coach
from cfbcoach.nfl.tables import nfl_player_state, nfl_slot
from cfbcoach.nfl.teams import NflTeams
from cfbcoach.nfl.user import user_club
from cfbcoach.persistence.schema import (
    depth_chart,
    news,
    player,
    team,
    team_scheme,
    team_state,
)

PRACTICE_INJURY = "practice injury"


# --- Taking a club over, and leaving it -----------------------------------------------------------


def take_over(conn: Connection, meta: CareerMeta, sim: Simulator) -> None:
    """The user's first day at the club ``meta.team``: its playbooks (the AI's own to begin with),
    a depth chart, the practice focus and his coordinators."""
    from cfbcoach.nfl import coaches

    club = _id(conn, meta.team)
    books = sim.default_playbooks(conn, [meta.team], season=meta.season)[meta.team]
    conn.execute(team_scheme.delete().where(team_scheme.c.team_id == club))
    conn.execute(team_scheme.insert(), [{"team_id": club, "offense": books[0],
                                         "defense": books[1], "plan": "{}"}])
    conn.execute(team_state.delete().where(team_state.c.team_id == club))
    conn.execute(team_state.insert(), [{
        "team_id": club, "staff_budget": load_nfl_coach().staff.budget,
        "chemistry": load_management().morale.chemistry_new,
        "practice": load_management().practice.default}])
    coaches.start(conn, meta, club, sim)
    fill_depth(conn, meta, sim, club)


def leave(conn: Connection, club: int) -> None:
    """The user is gone: the club plays as the AI's again."""
    from cfbcoach.nfl import coaches

    for table in (depth_chart, team_scheme, team_state):
        conn.execute(table.delete().where(table.c.team_id == club))
    coaches.leave(conn, club)


def _id(conn: Connection, key: str) -> int:
    return int(conn.execute(select(team.c.id).where(team.c.key == key)).scalar_one())


# --- The depth chart ------------------------------------------------------------------------------


def active_roster(conn: Connection, club: int) -> dict[int, Any]:
    """The players who can dress for the club, by id: on its roster and not on the practice squad
    or injured reserve (the injured are among them: a chart may list them)."""
    off: set[int] = set(conn.execute(select(nfl_slot.c.player_id)).scalars())
    return {int(r.id): r for r in conn.execute(
        select(player.c.id, player.c.first_name, player.c.last_name, player.c.position,
               player.c.overall)
        .where(player.c.team_id == club, player.c.status == "active")
        .order_by(player.c.overall.desc(), player.c.id)) if int(r.id) not in off}


def auto_chart(conn: Connection, meta: CareerMeta, sim: Simulator, club: int
               ) -> dict[str, list[int]]:
    """The engine's own chart of the active roster."""
    key = str(conn.execute(select(team.c.key).where(team.c.id == club)).scalar_one())
    active = active_roster(conn, club)
    auto = sim.auto_depth(conn, key, season=meta.season)
    sizes = chart_sizes()
    out: dict[str, list[int]] = {}
    for position in CHART_KEYS:
        listed = [int(i) for i in auto.get(position, []) if int(i) in active]
        more = [i for i, r in active.items() if r.position == position and i not in listed]
        out[position] = (listed + more)[:sizes[position]]
        if position in ("KR", "PR") and not out[position]:
            out[position] = next(([i] for i, r in active.items()
                                  if r.position in ("WR", "CB", "RB")), [])
    return out


def fill_depth(conn: Connection, meta: CareerMeta, sim: Simulator, club: int
               ) -> dict[str, list[int]]:
    """Replace the chart with the engine's own ordering of the active roster."""
    chart = auto_chart(conn, meta, sim, club)
    conn.execute(depth_chart.delete().where(depth_chart.c.team_id == club))
    write_depth(conn, club, chart)
    return chart


def tidy_depth(conn: Connection, meta: CareerMeta, club: int) -> None:
    """Keep the stored chart to who is there: men who left, or went to the practice squad or
    injured reserve, come off it, and each spot left empty goes to the best man at the position not
    already listed there, or when nobody is left at it to one who can fill in (a back or a tight end
    at fullback) and is on no chart. The rest of the order is the user's."""
    stored = read_depth(conn, club)
    if not stored:
        return
    active = active_roster(conn, club)
    sizes = chart_sizes()
    changed: dict[str, list[int]] = {}
    for position in CHART_KEYS:
        was = stored.get(position, [])
        kept = [i for i in was if i in active]
        if len(kept) == len(was) and len(kept) >= sizes[position]:
            continue
        more = [i for i, r in active.items() if i not in kept and (
            r.position == position or position in ("KR", "PR") and r.position in ("WR", "CB"))]
        now = (kept + more)[:sizes[position]]
        if not now:
            listed = {i for ids in (stored | changed).values() for i in ids}
            now = [i for i, r in active.items()
                   if i not in listed and eligible(position, r.position)][:1]
        if now != was:
            changed[position] = now
    if changed:
        write_depth(conn, club, changed)


# --- The engine's side of it ----------------------------------------------------------------------


def focus(conn: Connection, club: int) -> Any:
    return load_management().practice.options[focus_of(conn, club)]


def tactics(conn: Connection, meta: CareerMeta, keys: Iterable[str]) -> dict[str, Any]:
    """What ``Simulator.load_teams`` gets besides the rosters when the user's club is among
    ``keys``: his playbooks, plan, chart and coordinators. Empty otherwise."""
    from cfbcoach.nfl import coaches

    if meta.team not in keys or (club := user_club(conn, meta)) is None:
        return {}
    row = conn.execute(select(team_scheme).where(team_scheme.c.team_id == club)).first()
    if row is None:
        return {}
    plan = {k: v for k, v in json.loads(row.plan or "{}").items() if v is not None}
    calls = with_focus(coaches.calls(conn, club), focus(conn, club))
    return {"playbooks": {meta.team: (row.offense, row.defense)},
            "plans": {meta.team: plan} if plan else {},
            "depth": stored_depths(conn, [meta.team]),
            "coordinators": {meta.team: calls}}


def before_game(conn: Connection, meta: CareerMeta, club: int, day: date) -> None:
    """Once, before the club's game on ``day``: the chart tidied and the week's practice, which
    now and then costs a man."""
    cfg = load_management().practice
    f = focus(conn, club)
    rng = derive_random(meta.seed, "nfl-practice", meta.season, meta.team, day.isoformat())
    hurt: set[int] = set(conn.execute(select(nfl_player_state.c.player_id).where(
        nfl_player_state.c.injury_weeks > 0)).scalars())
    healthy = [r for i, r in sorted(active_roster(conn, club).items()) if i not in hurt]
    if healthy and chance(rng, min(1.0, cfg.practice_injury_chance * f.injury)):
        man = healthy[randint(rng, 0, len(healthy) - 1)]
        weeks = randint(rng, *cfg.practice_injury_weeks)
        conn.execute(nfl_player_state.delete().where(nfl_player_state.c.player_id == man.id))
        conn.execute(nfl_player_state.insert(), [{"player_id": int(man.id),
                                                  "injury": PRACTICE_INJURY,
                                                  "injury_weeks": weeks}])
        post(conn, meta, club, day.isoformat(), f"{man.first_name} {man.last_name} hurt in "
             "practice", f"Your {man.position} {man.first_name} {man.last_name} was hurt in "
             f"practice and will miss {weeks} game{'s' if weeks != 1 else ''}.")
    tidy_depth(conn, meta, club)


# --- After a game ---------------------------------------------------------------------------------


def side_of(row: Any, club: int | None) -> str | None:
    """Which side of the ``nfl_game`` row the club is on."""
    if club is None:
        return None
    return "home" if row.home_id == club else "away" if row.away_id == club else None


def heal(conn: Connection, club: int, side: str, played: Played) -> Played:
    """The game with his players' injuries lasting as his practice focus allows."""
    return replace(played, injuries=tuple(recovered(played.injuries, side, focus(conn, club))))


def post(conn: Connection, meta: CareerMeta, club: int, day: str, headline: str,
         body: str) -> None:
    """News about the user's club (an NFL item that names it: Home puts it under his team)."""
    conn.execute(news.insert(), [{"date": day, "season": meta.season, "kind": "nfl",
                                  "team_id": club, "headline": headline, "body": body}])


def finished(conn: Connection, meta: CareerMeta, teams: NflTeams, club: int, row: Any,
             played: Played) -> str:
    """The user's game in the news, and his injured. Returns its headline."""
    from cfbcoach.nfl.season import records

    side = side_of(row, club)
    me, them = teams.by_id[club], teams.by_id[row.away_id if side == "home" else row.home_id]
    ours, theirs = (played.home, played.away) if side == "home" else (played.away, played.home)
    record = records(conn, meta.season, teams).get(me.key, "0-0")
    where = "" if not row.name else f" in the {row.name}"
    late = " in overtime" if played.overtimes else ""
    verb = "beat" if ours > theirs else "lose to" if ours < theirs else "tie"
    headline = (f"{me.nickname} {verb} the {them.nickname} "
                f"{max(ours, theirs)}-{min(ours, theirs)}{where}{late}")
    body = (f"{me.name} {verb} the {them.name}. " if not row.name else
            f"{me.name} {verb} the {them.name}{where}. ")
    body += f"You are {record}." if row.kind == "regular" else \
        ("Your season goes on." if ours > theirs and row.round != "super-bowl" else
         "You are champions." if ours > theirs else "Your season is over.")
    post(conn, meta, club, str(row.date), headline, body)
    for injury in played.injuries:
        weeks = int(injury["weeks"])
        if injury["team"] == side and weeks > 0:
            who = injury["player"]
            post(conn, meta, club, str(row.date),
                 f"{who['name']} hurt: out {weeks} week{'s' if weeks != 1 else ''}",
                 f"Your {who.get('pos', 'player')} {who['name']} has a "
                 f"{injury.get('kind', 'injury')} and will miss about {weeks} "
                 f"game{'s' if weeks != 1 else ''}.")
    return headline


# --- What the pages change ------------------------------------------------------------------------


def set_focus(conn: Connection, club: int, key: str) -> None:
    allowed = load_nfl_coach().practice
    if key not in allowed:
        raise CareerError(f"no practice focus {key!r}: one of {', '.join(allowed)}")
    conn.execute(update(team_state).where(team_state.c.team_id == club).values(practice=key))


def practice_view(conn: Connection, club: int) -> dict[str, Any]:
    """PracticeOut with the club's focuses."""
    options = load_management().practice.options
    return {"focus": focus_of(conn, club),
            "options": [{"key": k, **options[k].model_dump()} for k in load_nfl_coach().practice]}

