"""The career loop (docs/SEASON.md, "Advancing"): play a career forward, event by event, in date
order through the whole season.

The events:
- **Game days:** every scheduled game on a date, of any kind (regular, title, cfp, bowl,
  fcs_playoff). FBS teams play on the snap engine and two FCS teams on the score model; rosters
  are loaded once a day for the teams playing, injured players left out. A game's key names its
  random streams; its seed is the career's.
- **FCS selection** (the day after the FCS's last regular week): its playoff field, bracket and the
  Celebration Bowl.
- **Title games** (the day after the regular season's last week): drawn from the final standings.
- **Selection day:** the committee's final ranking, the CFP field and bracket, and the bowls.
- **The awards** (the season calendar's ``awards_show`` and ``heisman`` days in December): the
  national awards, All-Americans and conference honours, then the Heisman (history/awards.py).
- **The season's end**, after the CFP final: final polls, champions and team seasons; the career
  goes to the offseason, and ``next_season`` rolls it over (career/rollover.py).
- **The NFL's events** (nfl/season.py): its game days, All-Pro day and NFL Honors, in date order
  with the rest (after a day's college games), through the offseason too until the Super Bowl;
  ``next_season`` plays what is left of the NFL season before the rollover. They touch nothing of
  college football's and never stop an advance: they run whenever they come first and fall
  inside the advance's reach.

A game day stores every result (career/store.py); injury clocks drop once a calendar week; the
polls come after regular weeks and title games (the committee's until selection day); bracket
rounds are created as their teams become known; news is written. Each event is committed, and
``on_week`` runs after a game day (the API autosaves).

Results never depend on how the season is advanced: each depends only on the seed, the game's
key and the state earlier events left.

An NFL user's career (``meta.league`` "nfl") advances around his club's season instead:
``advance`` hands over to career/pro_loop.py, which runs these same college events
(``run_college_event``) with nobody in charge of a college team.
"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import Connection, and_, func, select

from cfbcoach.career import quick
from cfbcoach.career.coach import (
    employed,
    evaluate,
    expire_offers,
    make_offers,
    open_offers,
    read_coach,
    season_end_coach,
)
from cfbcoach.career.depth import stored_depths
from cfbcoach.career.meta import (
    CareerError,
    CareerMeta,
    calendar_format_season,
    read_career,
    write_career,
)
from cfbcoach.career.new import ensure_management, ensure_money
from cfbcoach.career.news import (
    FinishedGame,
    NewsDesk,
    injury_story,
    ranking_story,
    ranks_of,
    result_story,
    upset_stories,
)
from cfbcoach.career.polls import latest_before, season_results, weekly_polls
from cfbcoach.career.portal import bid_round, decide_round, open_window, round_dates
from cfbcoach.career.postseason import (
    PostseasonState,
    cfp_bracket,
    cfp_selection,
    cfp_selection_date,
    fcs_selection,
    fcs_selection_date,
    finished,
    mark_ticked,
    progress_brackets,
    read_state,
    season_end,
    title_setup,
    title_setup_date,
    write_state,
)
from cfbcoach.career.practice import focus_of, practice_week, recovered, update_morale, with_focus
from cfbcoach.career.sim import Played, Simulator, default_sim
from cfbcoach.career.staff import book_lists, carousel, choose_schemes, coordinators
from cfbcoach.career.stay import watch_news
from cfbcoach.career.store import (
    injured,
    mark_season_ending,
    record_injuries,
    store_result,
    tick_injuries,
)
from cfbcoach.career.teams import Teams, load_teams_info
from cfbcoach.defs.management import load_management
from cfbcoach.defs.season import load_season_config
from cfbcoach.history import hooks as history_hooks
from cfbcoach.money.finance import post_months, post_payouts, post_tickets
from cfbcoach.nfl import season as nfl_season
from cfbcoach.persistence.schema import game, team_scheme
from cfbcoach.recruiting import hooks as recruiting_hooks
from cfbcoach.season.calendar import SeasonCalendar, season_calendar
from cfbcoach.season.results import GameResult

AdvanceTo = Literal["week", "next_event", "user_game", "regular_season_end", "postseason_end",
                    "season_end", "next_season", "date"]
# Events on the same day run in this order, setting up before playing.
_ORDER = {"fcs": 0, "titles": 1, "selection": 2, "carousel": 3, "offers": 3, "portal": 3,
          "round": 4, "awards": 4, "heisman": 4, "games": 5, "end": 9}
# Next event stops after these (the user sees what they decided)...
_RESULT_STOPS = ("selection", "awards", "heisman", "portal")


@dataclass(frozen=True)
class AdvanceResult:
    date: str
    phase: str
    week: int | None
    weeks_played: tuple[int, ...]  # the calendar weeks of the game days played
    user_game_ids: tuple[int, ...]  # the user's games played, in order
    headlines: tuple[str, ...]  # what happened, newest last


def career_calendar(meta: CareerMeta) -> SeasonCalendar:
    return season_calendar(load_season_config().calendar, meta.season,
                           format_season=calendar_format_season(meta))


def advance(conn: Connection, to: AdvanceTo, *, sim: Simulator | None = None,
            on_week: Callable[[int], None] | None = None,
            until: date | None = None) -> AdvanceResult:
    """Play the career forward:
    - ``week`` (Continue): to the next stop. The user's game day is one: it stops on that day
      before any of its games are played, for him to watch or sim his game (the Home's game-day
      card). Continue from there plays the day, his game too if he hasn't. A week without a game
      of his stops at its end (its game days, Sunday to Saturday, and the steps before them);
    - ``next_event``: up to and including the next game day (stopping before it, as ``week``
      does, when it's the user's), or the next key date if that comes first: after selection
      day, the awards' days and the portal's opening have happened, on the morning of the early
      signing period and National Signing Day (``morning_stops``);
    - ``user_game``: to the user's next game, and only that game played (Sim): the rest of its
      day is played by the next advance;
    - ``regular_season_end``: through the regular season's last week;
    - ``postseason_end`` and ``season_end``: through the CFP final, the season's end;
    - ``next_season``: to the season's end, then over to the next season's preseason;
    - ``date`` (the calendar, and Continue's "Sim to" dates): to the morning of ``until``, every
      day before it played as Continue would. When the user plays on ``until`` its set-up steps
      run and it stops on his game day as ``week`` does; otherwise nothing of that day happens
      and the career's date moves to it. Continue's other stops (fired, job offers) stop it too.
      ``until`` must be after today and no later than ``last_stop``: National Signing Day, or
      the Super Bowl while the NFL's season is on (the draft and the rollover come with
      ``next_season``).

    From the preseason, the first step moves the date to the first game week (``week`` and
    ``next_event`` stop there). ``conn`` must not be inside a transaction: every event is
    committed as it finishes."""
    meta = read_career(conn)
    coached = read_coach(conn)
    if coached is not None and coached.status == "retired":
        raise CareerError("this career is over: the coach has retired")
    if meta.league == "nfl":
        from cfbcoach.career import pro_loop

        return pro_loop.advance(conn, meta, to, sim=sim or default_sim(), on_week=on_week,
                                until=until)
    if to == "date":
        until = check_until(conn, meta, until)
    simulator = sim or default_sim()
    if ensure_management(conn, meta, simulator) | ensure_money(conn, meta):  # saved before M6/M8
        conn.commit()
    if nfl_season.ensure(conn, meta):  # saved before the NFL season (N2b)
        conn.commit()
    desk = NewsDesk(conn, meta.season)
    weeks: list[int] = []
    user_games: list[int] = []
    extra: list[str] = []

    def result() -> AdvanceResult:
        return AdvanceResult(date=meta.game_date, phase=meta.phase, week=meta.week,
                             weeks_played=tuple(weeks), user_game_ids=tuple(user_games),
                             headlines=tuple(extra + desk.headlines))

    if to == "next_season":
        if meta.phase != "offseason":
            done = advance(conn, "season_end", sim=simulator, on_week=on_week)
            weeks.extend(done.weeks_played)
            user_games.extend(done.user_game_ids)
            extra.extend(done.headlines)
            meta = read_career(conn)
            if meta.phase != "offseason":
                return result()
        from cfbcoach.career.rollover import rollover

        offseason(conn, meta, simulator, desk, to)
        extra.extend(desk.headlines)
        desk.headlines.clear()
        extra.extend(nfl_season.finish_season(conn, read_career(conn), simulator))
        meta = rollover(conn, meta, simulator, NewsDesk(conn, meta.season + 1), extra)
        nfl_season.new_season(conn, meta)
        conn.commit()
        if on_week is not None:
            on_week(-1)
        return result()

    calendar = career_calendar(meta)
    if meta.phase == "preseason":
        first = meta.week if meta.week is not None else calendar.weeks[0].number
        start = calendar.week(first).saturday - timedelta(days=5)  # game week's Monday
        if until is not None and until < start:  # a preseason day: only the date moves
            meta = arrive(conn, meta, until)
            return result()
        meta = meta.model_copy(update={"phase": "regular", "week": first,
                                       "game_date": start.isoformat()})
        desk.post(meta.game_date, "season", None, f"The {meta.season} season kicks off",
                  f"Week {first} games are on {calendar.week(first).saturday:%A, %B} "
                  f"{calendar.week(first).saturday.day}.")
        post_months(conn, meta.season, date.fromisoformat(meta.game_date))
        write_career(conn, meta)
        conn.commit()
        if to in ("week", "next_event"):
            return result()
    if meta.phase == "offseason":
        if to == "date":
            offseason(conn, meta, simulator, desk, to, until=until)
            meta = read_career(conn)
            return result()
        if offseason(conn, meta, simulator, desk, to):
            meta = read_career(conn)
            return result()
        extra.append(f"The {meta.season} season is over: next comes the {meta.season + 1} season")
        return result()

    teams = load_teams_info(conn, meta.season)
    state = read_state(conn, meta.season)
    week_ends: date | None = None
    halted = False  # stopped for the user (fired, job offers) or on a game day
    while True:
        event = next_event(conn, meta, teams, state, calendar)
        if event is None:
            break
        day, kind = event
        pro = nfl_season.next_event(conn, meta)
        if pro is not None and (pro[0], nfl_season.EVENT_ORDER) < (day, _ORDER[kind]) \
                and _in_reach(pro[0], to, until, calendar, week_ends, meta):
            # The NFL's event comes first (it never stops the advance).
            extra.extend(nfl_season.run_event(conn, meta, simulator, *pro))
            meta = _nfl_moved_on(conn, meta, pro[0])
            if _job_news(conn, pro[1]):
                halted = True
                break
            continue
        if until is not None and day >= until and (
                day > until or _user_game_on(conn, meta, teams, day) is None):
            # The target's morning. (When the user plays that day, its set-up steps run and
            # the game-day stop below ends the advance.)
            meta = arrive(conn, meta, until)
            return result()
        if to == "regular_season_end" and day > calendar.last_week.saturday:
            break
        if to == "week" and week_ends is not None and day > week_ends:
            break
        if to == "next_event":
            morning = next_morning(meta, calendar)
            if morning is not None and day >= morning:
                meta = arrive(conn, meta, morning)
                return result()
        only: int | None = None
        if kind == "games":
            waiting = _user_game_on(conn, meta, teams, day)
            if waiting is not None and to in ("week", "next_event", "date") \
                    and state.extra.get("game_day") != day.isoformat() \
                    and (until is None or day == until):
                # The user's game day: stop on it, before its games (Watch or Sim on Home).
                state.extra["game_day"] = day.isoformat()
                write_state(conn, state)
                meta = meta.model_copy(update={
                    "game_date": max(date.fromisoformat(meta.game_date), day).isoformat(),
                    "week": calendar.week_number(day)})
                write_career(conn, meta)
                conn.commit()
                halted = True
                break
            if waiting is not None and to == "user_game":
                only = waiting
        meta, mine, stop = run_college_event(conn, meta, simulator, teams, state, calendar, desk,
                                             day, kind, only=only)
        if kind == "games":
            user_games.extend(mine)
            if calendar.week_number(day) not in weeks:
                weeks.append(calendar.week_number(day))
            if week_ends is None and not _user_week(conn, meta, teams, calendar, day):
                week_ends = day + timedelta(days=(5 - day.weekday()) % 7)
        write_career(conn, meta)
        conn.commit()
        if kind == "games" and on_week is not None:
            on_week(calendar.week_number(day))
        halted = halted or stop
        if (kind == "end" or stop
                or (to == "next_event" and (kind == "games" or kind in _RESULT_STOPS))
                or (to == "user_game" and mine)):
            break
    if until is not None and not halted:
        # The season ended on the way (or nothing is left of it): the offseason's steps up to
        # the target, then its morning.
        meta = read_career(conn)
        if meta.phase == "offseason":
            offseason(conn, meta, simulator, desk, to, until=until)
        else:
            arrive(conn, meta, until)
        meta = read_career(conn)
    return result()


def run_college_event(conn: Connection, meta: CareerMeta, sim: Simulator, teams: Teams,
                      state: PostseasonState, calendar: SeasonCalendar, desk: NewsDesk, day: date,
                      kind: str, *, only: int | None = None
                      ) -> tuple[CareerMeta, list[int], bool]:
    """Run one of college football's events (``next_event``'s). The state is written; the meta
    it leaves is the caller's to write, and to commit. Returns it, the user's games played and
    whether the advance stops for him."""
    mine: list[int] = []
    stop = False
    recruiting_hooks.before_event(conn, meta, day, desk.headlines)  # M7: recruiting weeks
    if kind == "games":
        mine = play_day(conn, meta, day, sim, teams, calendar, desk, state, only=only)
        stop = only is not None
    elif kind == "fcs":
        fcs_selection(conn, meta, teams, state, calendar, desk)
    elif kind == "titles":
        title_setup(conn, meta, teams, state, calendar, desk)
    elif kind == "selection":
        cfp_selection(conn, meta, teams, state, calendar, desk)
    elif kind == "awards":
        history_hooks.at_awards_show(conn, meta, teams, desk, day.isoformat())
        state.extra["awards"] = True
    elif kind == "heisman":
        history_hooks.at_heisman(conn, meta, teams, desk, day.isoformat())
        state.extra["heisman"] = True
    elif kind in ("carousel", "offers", "portal", "round"):
        stop = offseason_step(conn, meta, sim, teams, state, calendar, desk, kind, day)
        if meta.league == "ncaa":
            meta = read_career(conn)
    else:
        results = season_results(conn, meta.season, teams)
        playoff = cfp_bracket(conn, meta.season, teams, state)
        weekly_polls(conn, seed=meta.seed, season=meta.season,
                     played=calendar.week_number(day), teams=teams, results=results,
                     calendar=calendar, committee=False,
                     champion=playoff[1].champion if playoff is not None else None)
        season_end(conn, meta, teams, state, desk)
        post_payouts(conn, meta.season, day)
        if meta.league == "ncaa":
            season_end_coach(conn, meta, teams)
    post_months(conn, meta.season, day)
    meta = _moved_on(conn, meta, teams, state, calendar, day)
    write_state(conn, state)
    return meta, mine, stop


def _job_news(conn: Connection, kind: str) -> bool:
    """Whether the NFL event ``kind`` brought the user a job to decide on (nfl/job.py)."""
    from cfbcoach.nfl import job

    return kind == job.VERDICT and job.waiting(conn)


def _in_reach(day: date, to: AdvanceTo, until: date | None, calendar: SeasonCalendar,
              week_ends: date | None, meta: CareerMeta) -> bool:
    """Whether an NFL event on ``day`` falls inside this advance (as a college event there
    would, before its own stops)."""
    if until is not None and day >= until:
        return False
    if to == "regular_season_end" and day > calendar.last_week.saturday:
        return False
    if to == "week" and week_ends is not None and day > week_ends:
        return False
    if to == "next_event":
        morning = next_morning(meta, calendar)
        if morning is not None and day >= morning:
            return False
    return True


def _nfl_moved_on(conn: Connection, meta: CareerMeta, day: date) -> CareerMeta:
    """After an NFL event: the career's date moves to its day, committed."""
    meta = meta.model_copy(update={
        "game_date": max(date.fromisoformat(meta.game_date), day).isoformat()})
    write_career(conn, meta)
    conn.commit()
    return meta


def last_stop(conn: Connection, meta: CareerMeta) -> tuple[date, str]:
    """The latest day a ``date`` advance reaches this season, and its name: National Signing Day,
    or the Super Bowl (which comes after it) while the NFL's season is on."""
    signing = career_calendar(meta).signing_day
    final = nfl_season.super_bowl_day(conn, meta)
    if final is not None and final[0] > signing:
        return final
    return signing, "National Signing Day"


def check_until(conn: Connection, meta: CareerMeta, until: date | None) -> date:
    """A ``date`` advance's target, checked: after today, by ``last_stop``."""
    if until is None:
        raise CareerError("pick a day to sim to")
    if until <= date.fromisoformat(meta.game_date):
        raise CareerError("pick a day after today")
    last, name = last_stop(conn, meta)
    if until > last:
        raise CareerError(f"this season's last day to sim to is {name}, "
                          f"{last:%B} {last.day}: the draft and the next season come with "
                          f"Next season")
    return until


def morning_stops(calendar: SeasonCalendar) -> list[date]:
    """The key dates Next event stops on the morning of, before anything of the day happens:
    the early signing period and National Signing Day (the days the user acts by). The portal's
    opening is a stop once it has opened (``_RESULT_STOPS``), with its entrants in."""
    return sorted({calendar.early_signing.start, calendar.signing_day})


def next_morning(meta: CareerMeta, calendar: SeasonCalendar) -> date | None:
    """The first of ``morning_stops`` after today."""
    today = date.fromisoformat(meta.game_date)
    return next((d for d in morning_stops(calendar) if d > today), None)


def arrive(conn: Connection, meta: CareerMeta, until: date) -> CareerMeta:
    """The morning of ``until``: the career's date moves there, and nothing else happens."""
    meta = meta.model_copy(update={
        "game_date": max(date.fromisoformat(meta.game_date), until).isoformat()})
    write_career(conn, meta)
    conn.commit()
    return meta


def next_event(conn: Connection, meta: CareerMeta, teams: Teams, state: PostseasonState,
               calendar: SeasonCalendar) -> tuple[date, str] | None:
    """The next thing to happen: (its date, its kind)."""
    options: list[tuple[date, int, str]] = []
    first = conn.execute(select(func.min(game.c.date)).where(
        game.c.season == meta.season, game.c.status == "scheduled")).scalar()
    if first is not None:
        options.append((date.fromisoformat(first), _ORDER["games"], "games"))
    if state.extra.get("user_played"):  # the user's game played on its own: the rest of its day
        options.append((date.fromisoformat(state.extra["user_played"]), _ORDER["games"], "games"))
    if state.fcs is None:
        options.append((fcs_selection_date(calendar), _ORDER["fcs"], "fcs"))
    if not state.titles:
        options.append((title_setup_date(calendar), _ORDER["titles"], "titles"))
    if state.cfp is None:
        options.append((cfp_selection_date(meta), _ORDER["selection"], "selection"))
    for kind, day in (("awards", calendar.awards_show), ("heisman", calendar.heisman)):
        if not state.extra.get(kind):
            options.append((day, _ORDER[kind], kind))
    for day, kind in pending_steps(meta, state, calendar):
        options.append((day, _ORDER[kind], kind))
    if first is None and not state.done and finished(conn, meta, teams, state):
        last = conn.execute(select(func.max(game.c.date)).where(
            game.c.season == meta.season)).scalar()
        options.append((date.fromisoformat(str(last)), _ORDER["end"], "end"))
    if not options:
        return None
    day, _, kind = min(options)
    return day, kind


def _moved_on(conn: Connection, meta: CareerMeta, teams: Teams, state: PostseasonState,
              calendar: SeasonCalendar, day: date) -> CareerMeta:
    """The meta after an event: the date, the phase, the next event's week and the record."""
    if state.done:
        phase = "offseason"
    else:
        regular_left = conn.execute(select(game.c.id).where(and_(
            game.c.season == meta.season, game.c.kind == "regular",
            game.c.status == "scheduled",
            game.c.date <= calendar.last_week.saturday.isoformat())).limit(1)).first()
        phase = "regular" if regular_left is not None else "postseason"
    upcoming = None if state.done else next_event(conn, meta, teams, state, calendar)
    today = max(date.fromisoformat(meta.game_date), day)
    return meta.model_copy(update={
        "phase": phase, "game_date": today.isoformat(),
        "week": calendar.week_number(upcoming[0]) if upcoming is not None else None,
        "record": record_of(season_results(conn, meta.season, teams), meta.team)})


def _user_game_on(conn: Connection, meta: CareerMeta, teams: Teams, day: date) -> int | None:
    """The user's game still to play on ``day``, while he coaches a team."""
    user = teams.by_key[meta.team].id
    found = conn.execute(select(game.c.id).where(
        game.c.season == meta.season, game.c.date == day.isoformat(),
        game.c.status == "scheduled", (game.c.home_id == user) | (game.c.away_id == user))
        .limit(1)).scalar()
    return int(found) if found is not None and employed(conn) else None


def _user_week(conn: Connection, meta: CareerMeta, teams: Teams, calendar: SeasonCalendar,
               day: date) -> bool:
    """Whether the user's team plays in ``day``'s week (Sunday to Saturday)."""
    user = teams.by_key[meta.team].id
    ends = day + timedelta(days=(5 - day.weekday()) % 7)
    starts = ends - timedelta(days=6)
    return conn.execute(select(game.c.id).where(
        game.c.season == meta.season, game.c.date >= starts.isoformat(),
        game.c.date <= ends.isoformat(),
        (game.c.home_id == user) | (game.c.away_id == user)).limit(1)).first() is not None


def play_day(conn: Connection, meta: CareerMeta, day: date, sim: Simulator, teams: Teams,
             calendar: SeasonCalendar, desk: NewsDesk, state: PostseasonState, *,
             only: int | None = None) -> list[int]:
    """Play, store and report one game day. Returns the user's game ids. With ``only`` (the
    user's game, Sim on his game day), that game alone, stored as a watched game is
    (career/live.py's ``finish``); the rest of the day, its polls and its money come with the
    next advance (``state.extra["user_played"]``)."""
    rows = conn.execute(select(game).where(and_(
        game.c.season == meta.season, game.c.date == day.isoformat(),
        game.c.status == "scheduled")).order_by(game.c.key)).all()
    if only is not None:
        rows = [r for r in rows if r.id == only]
    week = calendar.week_number(day)
    user = teams.by_key[meta.team]
    user_plays = any(user.id in (r.home_id, r.away_id) for r in rows)
    focus = load_management().practice.options[focus_of(conn, user.id)]
    if user_plays and employed(conn):
        practice_week(conn, meta, user, day.isoformat(), desk)
    out = injured(conn)
    schemes, plans = {}, {}
    for r in conn.execute(select(team_scheme)):
        key = teams.by_id[r.team_id].key
        schemes[key] = (r.offense, r.defense)
        plan = {k: v for k, v in json.loads(r.plan or "{}").items() if v is not None}
        if plan:
            plans[key] = plan
    # Quick results (a setting, off by default): games between conferences the user doesn't
    # follow go on the score model, with made-up lines (career/quick.py).
    follow = quick.followed(meta, teams)
    fast = {int(r.id) for r in rows if quick.is_quick(meta, teams, r, follow)}
    squads = quick.rosters(conn, (tid for r in rows if r.id in fast
                                  for tid in (r.home_id, r.away_id)), out) if fast else {}
    engine_keys = sorted({teams.by_id[tid].key for r in rows
                          if _engine_game(r, teams) and r.id not in fast
                          for tid in (r.home_id, r.away_id)})
    calls = coordinators(conn, engine_keys)
    if meta.team in calls:
        calls[meta.team] = with_focus(calls[meta.team], focus)
    loaded = sim.load_teams(conn, engine_keys, season=meta.season, unavailable=out,
                            playbooks={k: schemes[k] for k in engine_keys if k in schemes},
                            depth=stored_depths(conn, engine_keys),
                            plans={k: plans[k] for k in engine_keys if k in plans},
                            coordinators=calls)
    # The AP poll going into the day (the newest at or before its week's number).
    going_in = ranks_of(latest_before(conn, meta.season, "ap", week + 1, teams))

    finished_games: list[FinishedGame] = []
    user_ids: list[int] = []
    user_games: list[tuple[FinishedGame, Played]] = []
    new_injuries: list[dict[str, Any]] = []
    kinds: set[str] = set()
    won_by: dict[int, bool] = {}
    for r in rows:
        home, away = teams.by_id[r.home_id], teams.by_id[r.away_id]
        mine = meta.team in (home.key, away.key)
        if r.id in fast:
            played = quick.play_quick(sim, meta, r, home, away, squads)
        elif _engine_game(r, teams):
            played = sim.play(loaded[home.key], loaded[away.key], key=r.key, seed=meta.seed,
                              season=meta.season, neutral=bool(r.neutral), keep_report=mine)
        else:
            played = sim.play_fast(home.key, away.key, home_rating=float(home.overall or 50),
                                   away_rating=float(away.overall or 50), key=r.key,
                                   seed=meta.seed, neutral=bool(r.neutral))
        if mine:  # the user's practice focus sets how long his players' injuries last
            side = "home" if home.key == meta.team else "away"
            played = replace(played, injuries=tuple(recovered(played.injuries, side, focus)))
        store_result(conn, r.id, r.home_id, r.away_id, played)
        new_injuries.extend(played.injuries)
        for t, won in ((home, played.home > played.away), (away, played.away > played.home)):
            if t.level == "FBS":
                won_by[t.id] = won
        kinds.add(r.kind)
        done = FinishedGame(home, away, played.home, played.away, played.overtimes,
                            bool(r.neutral), r.name, week)
        finished_games.append(done)
        if mine:
            user_ids.append(r.id)
            user_games.append((done, played))
        if r.kind == "title":
            winner = home if played.home > played.away else away
            desk.post(day.isoformat(), "postseason", winner,
                      f"{winner.school} wins the {r.name}",
                      f"{winner.school} {max(played.home, played.away)}, "
                      f"{(away if winner is home else home).school} "
                      f"{min(played.home, played.away)}.")

    stamp = day.isoformat()
    if only is not None:
        # The week's injury clocks drop when its first full game day is played, after this game:
        # its new injuries are stored a week longer until then (as a watched game's are).
        pending = state.tick_week is None or week > state.tick_week
        record_injuries(conn, [dict(i, weeks=int(i["weeks"]) + 1)
                               if pending and int(i["weeks"]) > 0 else i for i in new_injuries])
        season_ending = set(mark_season_ending(conn, meta.season))
        update_morale(conn, won_by, user.id, season=meta.season)
        record = record_of(season_results(conn, meta.season, teams), meta.team)
        _user_news(desk, stamp, user, meta.team, user_games, going_in, record, season_ending)
        state.extra["user_played"] = stamp
        state.extra.pop("game_day", None)
        return user_ids
    state.extra.pop("game_day", None)
    state.extra.pop("user_played", None)
    # The whole day's games, the user's too when it was played on its own before.
    day_rows = conn.execute(select(game).where(
        game.c.season == meta.season, game.c.date == stamp)).all()
    kinds |= {r.kind for r in day_rows}
    if mark_ticked(state, week):
        tick_injuries(conn)
    record_injuries(conn, new_injuries)
    season_ending = set(mark_season_ending(conn, meta.season))
    update_morale(conn, won_by, user.id, season=meta.season)
    results = season_results(conn, meta.season, teams)
    records: dict[int, list[int]] = {}
    for res in results:
        for side in (res.home, res.away):
            records.setdefault(teams.by_key[side].id, [0, 0])[0 if res.winner == side else 1] += 1
    post_tickets(conn, meta.season, day, [r for r in day_rows if r.kind != "bowl"],
                 {t: (w, l_) for t, (w, l_) in records.items()})
    rankings = []
    if kinds & {"regular", "title"}:
        rankings = weekly_polls(conn, seed=meta.seed, season=meta.season, played=week,
                                teams=teams, results=results, calendar=calendar,
                                committee=state.cfp is None)
    if kinds & {"cfp", "fcs_playoff"}:
        progress_brackets(conn, meta, teams, state, calendar)

    record = record_of(results, meta.team)
    _user_news(desk, stamp, user, meta.team, user_games, going_in, record, season_ending)
    for headline in upset_stories(finished_games, going_in):
        desk.post(stamp, "upset", None, headline, headline + ".")
    if rankings:
        after = ranks_of(rankings[0])
        move = ranking_story(user, going_in.get(meta.team), after.get(meta.team), "AP Top 25")
        if move is not None:
            poll_day = (day + timedelta(days=1)).isoformat()
            desk.post(poll_day, "ranking", user, move,
                      f"{move}, after week {week}. {user.school} is {record}.")
    return user_ids


def _user_news(desk: NewsDesk, stamp: str, user: Any, mine: str,
               user_games: Sequence[tuple[FinishedGame, Played]], going_in: dict[str, int],
               record: str, season_ending: set[int]) -> None:
    """The user's games' results and his players' injuries, in the news."""
    for done, played in user_games:
        headline, body = result_story(done, mine, going_in, record)
        desk.post(stamp, "result", user, headline, body)
        side = "home" if done.home.key == mine else "away"
        for injury in played.injuries:
            if injury["team"] == side and int(injury["weeks"]) > 0:
                headline, body = injury_story(user, injury)
                if int(injury["player"]["id"]) in season_ending:
                    body += " The injury ends his season."
                desk.post(stamp, "injury", user, headline, body)


def _engine_game(row: Any, teams: Teams) -> bool:
    """FBS teams play on the snap engine; two FCS teams on the score model."""
    return "FBS" in (teams.by_id[row.home_id].level, teams.by_id[row.away_id].level)


def record_of(results: Sequence[GameResult], team: str) -> str:
    """"7-2 (4-2)": overall, then conference."""
    wins = losses = conf_wins = conf_losses = 0
    for r in results:
        if not r.involves(team):
            continue
        won = r.winner == team
        wins += won
        losses += not won
        if r.conference:
            conf_wins += won
            conf_losses += not won
    return f"{wins}-{losses} ({conf_wins}-{conf_losses})"


# --- The offseason's steps: the carousel and the transfer portal ---------------------------------


def pending_steps(meta: CareerMeta, state: PostseasonState,
                  calendar: SeasonCalendar) -> list[tuple[date, str]]:
    """The carousel with the AD's verdict and the user's job offers (the day after the regular
    season), the offers' end (the day before the early signing period), the portal's opening and
    its rounds, as far as they haven't happened."""
    out: list[tuple[date, str]] = []
    if not state.extra.get("carousel"):
        out.append((title_setup_date(calendar), "carousel"))
    elif not state.extra.get("offers"):
        out.append((calendar.early_signing.start - timedelta(days=1), "offers"))
    if not state.extra.get("portal"):
        out.append((calendar.portal.start, "portal"))
    done = int(state.extra.get("rounds", 0))
    rounds = round_dates(calendar.portal.start)
    out += [(d, "round") for d in rounds[done:done + 1]]
    return out


def offseason_step(conn: Connection, meta: CareerMeta, sim: Simulator, teams: Teams,
                   state: PostseasonState, calendar: SeasonCalendar, desk: NewsDesk, kind: str,
                   day: date) -> bool:
    """One of the offseason's steps. True when the user has something to decide (he was fired,
    or has job offers), so the advance stops there."""
    if kind == "carousel":
        records: dict[int, tuple[int, int]] = {}
        for res in season_results(conn, meta.season, teams):
            for side in (res.home, res.away):
                w, l_ = records.get(teams.by_key[side].id, (0, 0))
                won = res.winner == side
                records[teams.by_key[side].id] = (w + won, l_ + (not won))
        stamp = meta.model_copy(update={"game_date": day.isoformat()})
        pro = meta.league == "nfl"  # nobody's college team is the user's
        jobless = pro and not employed(conn)
        if not pro:
            watch_news(conn, meta, desk, day)  # who may leave early for the draft: ask them to stay
        fired = not pro and evaluate(conn, stamp, teams, desk, day)
        books = book_lists(sim.playbook_scores(conn, [meta.team], season=meta.season))
        expires = calendar.early_signing.start - timedelta(days=1)
        changed = carousel(conn, stamp, meta.season, teams, books, desk, records,
                           user_employed=not pro and employed(conn),
                           hold=None if pro and not jobless else
                           lambda jobs: make_offers(conn, stamp, teams, jobs, desk, day, expires))
        choose_schemes(conn, sim, sorted(changed), season=meta.season)
        state.extra["carousel"] = True
        return fired or bool(open_offers(read_coach(conn)))
    elif kind == "offers":
        expire_offers(conn, meta.model_copy(update={"game_date": day.isoformat()}), teams, desk,
                      sim)
        state.extra["offers"] = True
    elif kind == "portal":
        if not state.extra.get("carousel"):
            offseason_step(conn, meta, sim, teams, state, calendar, desk, "carousel", day)
        open_window(conn, meta, teams, day, desk)
        state.extra["portal"] = True
    else:
        done = int(state.extra.get("rounds", 0))
        last = done + 1 >= len(round_dates(calendar.portal.start))
        bid_round(conn, meta, teams, day)
        decide_round(conn, meta, teams, day, last=last, desk=desk)
        state.extra["rounds"] = done + 1
    return False


def offseason(conn: Connection, meta: CareerMeta, sim: Simulator, desk: NewsDesk,
              to: AdvanceTo, *, until: date | None = None) -> bool:
    """After the season's end: the portal's rounds still to come (one for ``week`` and
    ``next_event``, all of them otherwise; for ``date``, those before ``until``, then the date
    moves to it unless a step stopped for the user), with the months they pass. True if any
    ran."""
    calendar = career_calendar(meta)
    teams = load_teams_info(conn, meta.season)
    state = read_state(conn, meta.season)
    ran = False
    while True:
        steps = pending_steps(meta, state, calendar)
        pro = nfl_season.next_event(conn, meta)
        if pro is not None and (not steps or pro[0] <= max(min(steps)[0], date.fromisoformat(
                meta.game_date))):
            # The NFL's event comes first (its playoffs run on after college football's season).
            if until is not None and pro[0] >= until:
                if not steps:
                    break
            elif _in_reach(pro[0], to, None, calendar, None, meta):
                desk.headlines.extend(nfl_season.run_event(conn, meta, sim, *pro))
                meta = _nfl_moved_on(conn, read_career(conn), pro[0])
                ran = True
                if to != "next_season" and _job_news(conn, pro[1]):
                    return True
                if not steps and to in ("week", "next_event") and pro[1] in nfl_season.STOPS:
                    break  # Continue: an NFL game day (or its spring's big days) at a time
                continue
            elif not steps:  # Next event's key morning comes first
                arrive(conn, meta, next_morning(meta, calendar) or pro[0])
                return True
        if not steps:
            break
        day, kind = min(steps)
        day = max(day, date.fromisoformat(meta.game_date))
        if until is not None and day >= until:
            break
        morning = next_morning(meta, calendar) if to == "next_event" else None
        if morning is not None and day >= morning:
            arrive(conn, meta, morning)
            return True
        stop = offseason_step(conn, meta, sim, teams, state, calendar, desk, kind, day)
        post_months(conn, meta.season, day)
        meta = read_career(conn).model_copy(update={"game_date": day.isoformat()})
        write_state(conn, state)
        write_career(conn, meta)
        conn.commit()
        ran = True
        if to in ("week", "next_event") or (stop and to != "next_season"):
            if stop:
                return ran
            break
    if to == "next_event" and not ran:  # the portal's rounds are over: the next key morning
        meta = read_career(conn)
        morning = next_morning(meta, calendar)
        if morning is not None:
            arrive(conn, meta, morning)
            return True
    if until is not None:
        arrive(conn, read_career(conn), until)
    return ran
