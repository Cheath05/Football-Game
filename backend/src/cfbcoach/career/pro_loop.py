"""The season loop of a user who coaches in the NFL (docs/NFL.md, N4a; docs/SEASON.md).

``advance`` is career/loop.py's for ``meta.league`` "nfl". It plays the two streams of events in
date order, the NFL's (nfl/season.py) and college football's (``run_college_event``), and stops
around the club's season:

- **Continue** (``week``): his next game day, before any of its games; or the end of an NFL week
  in which his club doesn't play (a bye, or its season is over, or he's out of work). In the
  spring, one of the front offices' big days at a time (``nfl_season.STOPS``).
- **Next event**: the NFL's next game day or big day.
- Both, and Sim to, also stop when the owner fires him, when he has job offers, and for a decision
  of his front office (nfl/user_stops.py). ``next_season`` stops for nothing.

College football plays on in the background with every program an AI's: its events never stop him.
What a week brings never depends on how it was reached.

The phase in ``meta`` is the NFL's here: preseason until the Monday of week 1, the regular season,
the postseason until the Super Bowl, then the offseason until July. The functions of college
football's that ask for a phase get its own (``college_meta``)."""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, func, select

from cfbcoach.career.coach import read_coach
from cfbcoach.career.loop import (
    _ORDER,
    AdvanceResult,
    AdvanceTo,
    _moved_on,
    career_calendar,
    next_event,
    run_college_event,
)
from cfbcoach.career.meta import CareerError, CareerMeta, Phase, read_career, write_career
from cfbcoach.career.new import ensure_management, ensure_money
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.postseason import PostseasonState, read_state
from cfbcoach.career.sim import Simulator
from cfbcoach.career.teams import Teams, load_teams_info
from cfbcoach.nfl import club as clubs
from cfbcoach.nfl import coaches, job, user_stops
from cfbcoach.nfl import season as nfl_season
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.state import read_state as nfl_state
from cfbcoach.nfl.state import write_state as write_nfl_state
from cfbcoach.nfl.tables import nfl_game
from cfbcoach.nfl.teams import load_nfl_teams
from cfbcoach.nfl.user import user_club
from cfbcoach.season.calendar import SeasonCalendar

GAMES = "nfl_games"
BIG_COLLEGE_DAYS = ("heisman", "end")  # whose headlines reach an NFL user's summary


def week_one(season: int) -> date:
    """The Monday of the NFL's first week: the preseason's end."""
    return nfl_calendar(season).sundays[0] - timedelta(days=6)


def season_over(conn: Connection, meta: CareerMeta) -> bool:
    state = nfl_state(conn, meta.season)
    return state is not None and state.done


# --- Whose season it is ---------------------------------------------------------------------------


def settle(conn: Connection, meta: CareerMeta, day: date | None = None) -> CareerMeta:
    """The meta as the career stands: the phase, the week and the record of the league he coaches
    in, and the date (moved to ``day`` when that is later). Written."""
    today = date.fromisoformat(meta.game_date)
    today = max(today, day) if day is not None else today
    meta = meta.model_copy(update={"game_date": today.isoformat()})
    if meta.league == "ncaa":
        meta = _college_now(conn, meta, load_teams_info(conn, meta.season),
                            read_state(conn, meta.season), career_calendar(meta))
        write_career(conn, meta)
        return meta
    state = nfl_state(conn, meta.season)
    phase: Phase = "preseason"
    if state is not None and state.done:
        phase = "offseason"
    elif state is not None and state.seeds:
        phase = "postseason"
    elif today >= week_one(meta.season):
        phase = "regular"
    week = conn.execute(select(func.min(nfl_game.c.week)).where(
        nfl_game.c.season == meta.season, nfl_game.c.status == "scheduled")).scalar()
    record = nfl_season.records(conn, meta.season,
                                load_nfl_teams(conn, meta.season)).get(meta.team, "0-0")
    meta = meta.model_copy(update={"phase": phase, "week": None if week is None else int(week),
                                   "record": record})
    write_career(conn, meta)
    return meta


def _college_now(conn: Connection, meta: CareerMeta, teams: Teams, state: PostseasonState,
                 calendar: SeasonCalendar) -> CareerMeta:
    if not job.read_season(conn, meta.season).college_on and meta.league == "nfl":
        return meta.model_copy(update={"phase": "preseason", "week": calendar.weeks[0].number})
    return _moved_on(conn, meta, teams, state, calendar, date.fromisoformat(meta.game_date))


def college_meta(conn: Connection, meta: CareerMeta) -> CareerMeta:
    """An NFL user's career as college football's own code reads one: its phase and week."""
    if meta.league == "ncaa":
        return meta
    return _college_now(conn, meta, load_teams_info(conn, meta.season),
                        read_state(conn, meta.season), career_calendar(meta))


# --- Stops ----------------------------------------------------------------------------------------


def last_stop(conn: Connection, meta: CareerMeta) -> tuple[date, str]:
    """The latest day a ``date`` advance reaches for an NFL user: the draft's last."""
    return nfl_calendar(meta.season).dates["draft_closes"], "the end of the NFL Draft"


def check_until(conn: Connection, meta: CareerMeta, until: date | None) -> date:
    if until is None:
        raise CareerError("pick a day to sim to")
    if until <= date.fromisoformat(meta.game_date):
        raise CareerError("pick a day after today")
    last, name = last_stop(conn, meta)
    if until > last:
        raise CareerError(f"this season's last day to sim to is {name}, {last:%B} {last.day}: "
                          "the summer and the next season come with Next season")
    return until


def next_game(conn: Connection, meta: CareerMeta) -> Any | None:
    """The user's next game (its ``nfl_game`` row), while he has a club."""
    mine = user_club(conn, meta)
    return None if mine is None else nfl_season.next_club_game(conn, meta, mine)


def game_day_game(conn: Connection, meta: CareerMeta) -> int | None:
    """The user's game today, still to play: Home's game-day card."""
    row = next_game(conn, meta)
    return int(row.id) if row is not None and str(row.date) <= meta.game_date else None


def _week_over(conn: Connection, meta: CareerMeta, day: date) -> bool:
    """After a game day: whether its NFL week is over, and his club had no game in it."""
    week = conn.execute(select(func.max(nfl_game.c.week)).where(
        nfl_game.c.season == meta.season, nfl_game.c.date == day.isoformat())).scalar()
    rows = conn.execute(select(nfl_game).where(nfl_game.c.season == meta.season,
                                               nfl_game.c.week == week)).all()
    mine = user_club(conn, meta)
    return all(r.status == "final" for r in rows) and not any(
        clubs.side_of(r, mine) for r in rows)


# --- Playing forward ------------------------------------------------------------------------------


class _Loop:
    def __init__(self, conn: Connection, meta: CareerMeta, to: AdvanceTo, sim: Simulator,
                 on_week: Callable[[int], None] | None, until: date | None) -> None:
        self.conn, self.meta, self.to, self.sim = conn, meta, to, sim
        self.on_week, self.until = on_week, until
        self.desk = NewsDesk(conn, meta.season)
        self.teams = load_teams_info(conn, meta.season)
        self.state = read_state(conn, meta.season)
        self.calendar = career_calendar(meta)
        self.user = job.read_season(conn, meta.season)
        self.weeks: list[int] = []
        self.games: list[int] = []
        self.headlines: list[str] = []

    def _next(self) -> tuple[date, str, bool] | None:
        """(day, kind, whether it is the NFL's) of the next thing to happen in either league."""
        college = next_event(self.conn, self.meta, self.teams, self.state, self.calendar)
        pro = nfl_season.next_event(self.conn, self.meta)
        if college is None and pro is None:
            return None
        if pro is None or college is not None and (college[0], _ORDER[college[1]]) \
                <= (pro[0], nfl_season.EVENT_ORDER):
            assert college is not None
            return college[0], college[1], False
        return pro[0], pro[1], True

    def _save(self, day: date | None = None) -> None:
        self.meta = settle(self.conn, self.meta, day)
        self.conn.commit()

    def _arrive(self, day: date) -> None:
        self._save(day)

    def _college(self, day: date, kind: str) -> bool:
        """One of college football's events. True when it stops the user (a job offer)."""
        if not self.user.college_on:  # its season kicks off
            self.user.college_on = True
            job.write_season(self.conn, self.user)
        meta = _college_now(self.conn, self.meta, self.teams, self.state, self.calendar)
        _, _, stop = run_college_event(self.conn, meta, self.sim, self.teams, self.state,
                                       self.calendar, self.desk, day, kind)
        # College football's weekly news stays on its own pages; the summary has its big days.
        if kind in BIG_COLLEGE_DAYS:
            self.headlines += self.desk.headlines
        self.desk.headlines.clear()
        self._save(day)
        return stop

    def _pro(self, day: date, kind: str, only: int | None = None) -> None:
        game = next_game(self.conn, self.meta) if kind == GAMES else None
        his = [int(game.id)] if game is not None and str(game.date) == day.isoformat() else []
        if only is not None:
            state = nfl_season.active_state(self.conn, self.meta)
            assert state is not None
            self.headlines += nfl_season.play_day(self.conn, self.meta, self.sim, day, state,
                                                  only=only)
            write_nfl_state(self.conn, state)
        else:
            self.headlines += nfl_season.run_event(self.conn, self.meta, self.sim, day, kind)
        self.games += his
        if (mine := user_club(self.conn, self.meta)) is not None:
            # A cut, a trade, a new man; a game day has the week's squad moves in it.
            clubs.tidy_depth(self.conn, self.meta, mine)
        if kind == GAMES and season_over(self.conn, self.meta):
            job.season_end(self.conn, self.meta)
        self.user = job.read_season(self.conn, self.meta.season)
        # An offer or the verdict may have changed the career.
        self._save(day)
        if kind == GAMES:
            week = int(self.conn.execute(select(func.max(nfl_game.c.week)).where(
                nfl_game.c.season == self.meta.season,
                nfl_game.c.date == day.isoformat())).scalar() or 0)
            if week not in self.weeks:
                self.weeks.append(week)
            if self.on_week is not None:
                self.on_week(week)

    def _front_office(self, day: date) -> bool:
        """Whether the user's front office has something to decide before ``day`` (he stops on
        that decision's day, once)."""
        if self.to == "next_season":
            return False
        for stop in sorted(user_stops.pending(self.conn, self.meta, day),
                           key=lambda s: (s.day, s.key)):
            if stop.key in self.user.seen or self.until is not None and stop.day >= self.until:
                continue
            self.user.seen.append(stop.key)
            job.write_season(self.conn, self.user)
            self.headlines.append(stop.label)
            self._arrive(stop.day)
            return True
        return False

    def run(self) -> None:
        """Play to the advance's stop."""
        to, until = self.to, self.until
        stepping = to in ("week", "next_event")
        starts = week_one(self.meta.season)
        preseason = date.fromisoformat(self.meta.game_date) < starts
        while True:
            event = self._next()
            today = date.fromisoformat(self.meta.game_date)
            day = None if event is None else max(event[0], today)
            if self._front_office(day or today):
                return
            if until is not None and (day is None or day > until or day == until
                                      and not self._plays_on(until)):
                self._arrive(until)
                return
            if stepping and preseason and (day is None or day >= starts):
                self._arrive(starts)  # Continue: from the summer to the first game week
                return
            if event is None or day is None:
                last, _ = last_stop(self.conn, self.meta)
                if stepping and self.meta.phase == "offseason" and today < last:
                    self._arrive(last)  # nothing left to happen this spring
                return
            _, kind, pro = event
            game = next_game(self.conn, self.meta)
            if game is not None and to in ("week", "next_event", "date") \
                    and date.fromisoformat(str(game.date)) <= day \
                    and self.user.game_day != str(game.date):
                self.user.game_day = str(game.date)  # his game day, before any of its games
                job.write_season(self.conn, self.user)
                self._arrive(day)
                return
            nfl = nfl_state(self.conn, self.meta.season)
            regular = nfl is None or not nfl.seeds
            if to == "regular_season_end" and not regular:
                return
            if not pro:
                if self._college(day, kind) and to != "next_season":
                    return
                continue
            only = int(game.id) if to == "user_game" and kind == GAMES and game is not None \
                and str(game.date) == day.isoformat() else None
            self._pro(day, kind, only)
            if to == "next_season":
                continue
            if only is not None or kind == job.VERDICT and job.waiting(self.conn):
                return
            if kind == GAMES and season_over(self.conn, self.meta):
                return  # the Super Bowl
            if to == "next_event" and kind in nfl_season.STOPS:
                return
            if to == "week" and (_week_over(self.conn, self.meta, day) if kind == GAMES
                                 else kind in nfl_season.STOPS):
                return

    def _plays_on(self, day: date) -> bool:
        game = next_game(self.conn, self.meta)
        return game is not None and str(game.date) == day.isoformat()

    def result(self) -> AdvanceResult:
        m = self.meta
        return AdvanceResult(date=m.game_date, phase=m.phase, week=m.week,
                             weeks_played=tuple(self.weeks), user_game_ids=tuple(self.games),
                             headlines=tuple(self.headlines + self.desk.headlines))


def advance(conn: Connection, meta: CareerMeta, to: AdvanceTo, *, sim: Simulator,
            on_week: Callable[[int], None] | None = None,
            until: date | None = None) -> AdvanceResult:
    """Play an NFL user's career forward (this module's docstring; ``loop.advance``'s ``to``:
    ``regular_season_end`` and ``season_end`` are the NFL's here)."""
    if to == "date":
        until = check_until(conn, meta, until)
    if ensure_management(conn, meta, sim) | ensure_money(conn, meta):
        conn.commit()
    if nfl_season.ensure(conn, meta):
        conn.commit()
    loop = _Loop(conn, meta, to, sim, on_week, until)
    if to in ("regular_season_end", "postseason_end", "season_end") \
            and meta.phase in ("postseason" if to == "regular_season_end" else "offseason",
                               "offseason"):
        done = "regular season" if meta.phase == "postseason" else "season"
        loop.headlines.append(f"The {meta.season} {done} is over")
        return loop.result()
    loop.run()
    if to != "next_season":
        return loop.result()
    return _next_season(conn, loop)


def _next_season(conn: Connection, loop: _Loop) -> AdvanceResult:
    """Everything of the year has been played: over to the next season."""
    from cfbcoach.career.rollover import rollover

    sim, meta = loop.sim, read_career(conn)
    loop.headlines += loop.desk.headlines
    loop.desk.headlines.clear()
    done = meta.season
    if meta.league == "nfl":
        job.season_end(conn, meta)
        coaches.after_season(conn, meta, user_club(conn, meta), sim)
    # college football's own summer (its classes, its Hall of Fame) stays on its pages
    college: list[str] = []
    meta = rollover(conn, meta, sim, NewsDesk(conn, done + 1),
                    college if meta.league == "nfl" else loop.headlines)
    nfl_season.new_season(conn, meta)
    mine = user_club(conn, meta)
    if mine is not None:
        clubs.tidy_depth(conn, meta, mine)
    job.new_season(conn, meta)
    loop.meta = settle(conn, meta)
    if mine is not None:
        me = load_nfl_teams(conn, meta.season).by_key[meta.team]
        clubs.post(conn, meta, mine, meta.game_date,
                   f"The {meta.season} season begins in {me.school}",
                   f"The {me.nickname}' schedule is out. Rosters are cut to 53 at the end of "
                   "August, and the season starts in September.")
    conn.commit()
    if loop.on_week is not None:
        loop.on_week(-1)
    return loop.result()


def current(conn: Connection) -> CareerMeta:
    """The career's meta as college football's pages and functions read it."""
    return college_meta(conn, read_career(conn))


def out_of_work(conn: Connection) -> bool:
    state = read_coach(conn)
    return state is not None and state.status == "unemployed"
