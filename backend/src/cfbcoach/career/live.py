"""The user's career game watched live (docs/LIVE.md, "Starting"): checking it's the one he can
watch, loading the teams as the season loop would for that day, and storing it when it ends as
the loop stores a game it plays, with its news and the record.

The loop's game day (career/loop.py, ``play_day``) runs the week's practice before the user's
game and loads the teams after it. Watching does the same, in a transaction it rolls back, so a
game left unfinished changes nothing; the practice is run again, the same way, when the game is
stored. The rest of the day's games are left for ``advance``, which plays only games still
scheduled, so the user's isn't played twice (the day is marked to be played, even with no game
left on it, for its polls, money and brackets). A new injury is stored one week longer when the
week's injury clocks haven't dropped yet: the loop drops them when it plays the week's first
game day, after this game.
"""

from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from sqlalchemy import Connection, and_, select

from cfbcoach.career.depth import stored_depths
from cfbcoach.career.loop import career_calendar, record_of
from cfbcoach.career.meta import read_career, write_career
from cfbcoach.career.news import FinishedGame, NewsDesk, injury_story, ranks_of, result_story
from cfbcoach.career.polls import latest_before, season_results
from cfbcoach.career.postseason import read_state, write_state
from cfbcoach.career.practice import (
    focus_of,
    practice_week,
    recovered,
    update_morale,
    with_focus,
)
from cfbcoach.career.sim import Played, Simulator
from cfbcoach.career.staff import coordinators
from cfbcoach.career.store import injured, mark_season_ending, record_injuries, store_result
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.management import load_management
from cfbcoach.engine.inputs import GameSetup, TeamInput
from cfbcoach.persistence.schema import game, team_scheme


class LiveCareerError(ValueError):
    """A game that can't be watched live (or stored as watched): the message says why."""


@dataclass(frozen=True)
class LiveStart:
    game_id: int
    setup: GameSetup
    home_id: int
    away_id: int
    day: str  # ISO date
    week: int
    user_side: str  # "home" or "away"
    name: str | None  # a named game's name (a title game, a bowl)


def _load(conn: Connection, meta: Any, keys: list[str], sim: Simulator) -> dict[str, Any]:
    """The two teams as ``play_day`` loads them: injured players out, stored playbooks, depth
    charts, plans and coordinators (the user's with his practice focus)."""
    import json

    teams = load_teams_info(conn, meta.season)
    schemes, plans = {}, {}
    for r in conn.execute(select(team_scheme)):
        key = teams.by_id[r.team_id].key
        if key not in keys:
            continue
        schemes[key] = (r.offense, r.defense)
        plan = {k: v for k, v in json.loads(r.plan or "{}").items() if v is not None}
        if plan:
            plans[key] = plan
    calls = coordinators(conn, keys)
    if meta.team in calls:
        focus = load_management().practice.options[focus_of(conn, teams.by_key[meta.team].id)]
        calls[meta.team] = with_focus(calls[meta.team], focus)
    loaded = sim.load_teams(conn, keys, season=meta.season, unavailable=injured(conn),
                            playbooks=schemes, depth=stored_depths(conn, keys), plans=plans,
                            coordinators=calls)
    return dict(loaded)


def start(conn: Connection, game_id: int, sim: Simulator) -> LiveStart:
    """The user's game ``game_id``, ready to watch: it must be his next game, still scheduled,
    in the coming week. Leaves ``conn`` rolled back: it changes nothing."""
    meta = read_career(conn)
    if meta.phase not in ("regular", "postseason"):
        raise LiveCareerError("there's no game to watch until the season is under way: "
                              "advance to the first week")
    teams = load_teams_info(conn, meta.season)
    user = teams.by_key[meta.team]
    row = conn.execute(select(game).where(game.c.id == game_id)).first()
    if row is None or row.season != meta.season:
        raise LiveCareerError(f"no game {game_id} this season")
    if user.id not in (row.home_id, row.away_id):
        raise LiveCareerError(f"game {game_id} isn't {user.school}'s")
    if row.status != "scheduled":
        raise LiveCareerError(f"game {game_id} has been played")
    first = conn.execute(select(game.c.id).where(and_(
        game.c.season == meta.season, game.c.status == "scheduled",
        (game.c.home_id == user.id) | (game.c.away_id == user.id)))
        .order_by(game.c.date, game.c.key).limit(1)).scalar()
    if first != game_id:
        raise LiveCareerError(f"game {game_id} isn't {user.school}'s next game")
    calendar = career_calendar(meta)
    day = date.fromisoformat(row.date)
    week = calendar.week_number(day)
    if meta.week is not None and week != meta.week:
        raise LiveCareerError(f"game {game_id} is in week {week}, not the coming week "
                              f"({meta.week})")
    home, away = teams.by_id[row.home_id], teams.by_id[row.away_id]
    try:  # practice first, as on the game day; then undone
        practice_week(conn, meta, user, row.date, NewsDesk(conn, meta.season))
        loaded = _load(conn, meta, sorted({home.key, away.key}), sim)
    finally:
        conn.rollback()
    h, a = loaded[home.key], loaded[away.key]
    if not isinstance(h, TeamInput) or not isinstance(a, TeamInput):
        raise LiveCareerError("live games need the game engine")
    setup = GameSetup(h, a, row.key, meta.seed, neutral=bool(row.neutral), season=meta.season)
    return LiveStart(game_id, setup, int(row.home_id), int(row.away_id), str(row.date), week,
                     "home" if home.key == meta.team else "away", row.name)


def finish(conn: Connection, s: LiveStart, report: dict[str, Any]) -> None:
    """Store the watched game as the loop stores the user's game, with its report (and the
    commands and setup in it), its injuries, morale, the result's news and the record. ``conn``
    must not be in a transaction."""
    with conn.begin():
        row = conn.execute(select(game.c.status).where(game.c.id == s.game_id)).first()
        if row is None or row.status != "scheduled":
            raise LiveCareerError("this game was played while you watched it: the watched "
                                  "game isn't stored")
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        user = teams.by_key[meta.team]
        home, away = teams.by_id[s.home_id], teams.by_id[s.away_id]
        desk = NewsDesk(conn, meta.season)
        practice_week(conn, meta, user, s.day, desk)  # as the game day runs it, before the game
        h, a = report["home"], report["away"]
        played = Played(home=h["score"], away=a["score"], overtimes=report["overtimes"],
                        periods=(tuple(h["periods"]), tuple(a["periods"])),
                        team_stats=(report["team_stats"]["home"], report["team_stats"]["away"]),
                        players=(report["players"]["home"], report["players"]["away"]),
                        injuries=tuple(report["injuries"]), report=report)
        focus = load_management().practice.options[focus_of(conn, user.id)]
        played = replace(played, injuries=tuple(recovered(played.injuries, s.user_side, focus)))
        going_in = ranks_of(latest_before(conn, meta.season, "ap", s.week + 1, teams))
        store_result(conn, s.game_id, s.home_id, s.away_id, played)
        state = read_state(conn, meta.season)
        pending = state.tick_week is None or s.week > state.tick_week
        injuries = [dict(i, weeks=int(i["weeks"]) + 1) if pending and int(i["weeks"]) > 0
                    else i for i in played.injuries]
        record_injuries(conn, injuries)
        state.extra["user_played"] = s.day  # the rest of the day comes with the next advance
        state.extra.pop("game_day", None)
        write_state(conn, state)
        season_ending = set(mark_season_ending(conn, meta.season))
        update_morale(conn, {t.id: won for t, won in ((home, played.home > played.away),
                                                      (away, played.away > played.home))
                             if t.level == "FBS"}, user.id)
        results = season_results(conn, meta.season, teams)
        record = record_of(results, meta.team)
        done = FinishedGame(home, away, played.home, played.away, played.overtimes,
                            s.setup.neutral, s.name, s.week)
        headline, body = result_story(done, meta.team, going_in, record)
        desk.post(s.day, "result", user, headline, body)
        for injury in played.injuries:
            if injury["team"] == s.user_side and int(injury["weeks"]) > 0:
                headline, body = injury_story(user, injury)
                if int(injury["player"]["id"]) in season_ending:
                    body += " The injury ends his season."
                desk.post(s.day, "injury", user, headline, body)
        write_career(conn, meta.model_copy(update={"record": record}))
