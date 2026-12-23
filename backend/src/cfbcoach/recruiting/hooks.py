"""Recruiting's place in the career (the calls career/new.py, career/loop.py and
career/rollover.py make):

- ``start``: a new season's class (the class of season + 1), real from CollegeFootballData's cache
  when there is one, generated otherwise, and the cycle's state (game_meta row ``recruiting``).
- ``before_event``: before the loop plays a day, the recruiting steps due by then: the weekly
  steps (Sundays from the season's start), the early signing period's last day and National
  Signing Day.
- ``at_rollover``: the class's remaining steps through signing day, then the signees join their
  teams as freshmen and walk-ons fill what's still short (recruiting/enroll.py). A career from
  before recruiting (no class) gets the old placeholder freshman classes instead.
"""

from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Connection, func, select

from cfbcoach.career.meta import CareerMeta, calendar_format_season
from cfbcoach.defs.season import load_season_config
from cfbcoach.persistence.schema import game_meta
from cfbcoach.recruiting import cycle
from cfbcoach.recruiting.tables import SIGNED, recruit
from cfbcoach.season.calendar import SeasonCalendar, season_calendar

STATE_KEY = "recruiting"


class RecruitingState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_year: int  # the class being recruited (enrolls at this season's start)
    last_step: str | None = None  # the last weekly step's date
    early_done: bool = False
    signing_done: bool = False
    auto: bool = False  # the assistant runs the user's board
    scouting_left: int = 0  # this week's scouting points


def read_state(conn: Connection) -> RecruitingState | None:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == STATE_KEY)).scalar()
    return None if raw is None else RecruitingState.model_validate_json(raw)


def write_state(conn: Connection, state: RecruitingState) -> None:
    conn.execute(game_meta.delete().where(game_meta.c.key == STATE_KEY))
    conn.execute(game_meta.insert(), [{"key": STATE_KEY, "value": state.model_dump_json()}])


def calendar_of(meta: CareerMeta, season: int | None = None) -> SeasonCalendar:
    return season_calendar(load_season_config().calendar, season or meta.season,
                           format_season=calendar_format_season(meta))


def sundays(cal: SeasonCalendar) -> list[date]:
    """The weekly steps: every Sunday from the season's start until signing day."""
    first = cal.season_start + timedelta(days=(6 - cal.season_start.weekday()) % 7)
    out = []
    day = first
    while day < cal.signing_day:
        out.append(day)
        day += timedelta(days=7)
    return out


def scouting_points(board: cycle.Board) -> int:
    if not board.user_id:  # he coaches in the NFL
        return 0
    return round(board.defs.rules.scouting.points * board.user.staff_skill)


def start(conn: Connection, meta: CareerMeta) -> RecruitingState:
    """The season's class and the cycle's state, if they aren't there yet."""
    from cfbcoach.recruiting.cfbd import cached_class
    from cfbcoach.recruiting.prospects import make_class
    from cfbcoach.recruiting.tables import ensure_tables

    ensure_tables(conn)
    class_year = meta.season + 1
    state = read_state(conn)
    if state is not None and state.class_year == class_year:
        return state
    make_class(conn, meta.seed, class_year, cached_class(class_year))
    auto = state.auto if state is not None else False
    state = RecruitingState(class_year=class_year, auto=auto)
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=auto)
    state.scouting_left = scouting_points(board)
    write_state(conn, state)
    from cfbcoach.career.rosterplan import refresh

    refresh(conn, meta, force=True)  # the user's roster plan: the class's needs
    return state


def due(state: RecruitingState, cal: SeasonCalendar, day: date) -> list[tuple[date, str]]:
    """The steps due by ``day``, in order: (date, "week" | "early" | "signing")."""
    out = [(d, "week") for d in sundays(cal)
           if d <= day and (state.last_step is None or d.isoformat() > state.last_step)]
    if not state.early_done and cal.early_signing.end <= day:
        out.append((cal.early_signing.end, "early"))
    if not state.signing_done and cal.signing_day <= day:
        out.append((cal.signing_day, "signing"))
    return sorted(out, key=lambda x: (x[0], x[1] != "week"))


def run_until(conn: Connection, meta: CareerMeta, day: date,
              headlines: list[str] | None = None) -> int:
    """Run the recruiting steps due by ``day``. Returns how many ran."""
    state = start(conn, meta)
    steps = due(state, calendar_of(meta), day)
    if not steps:
        return 0
    from cfbcoach.career.rosterplan import refresh

    refresh(conn, meta)  # the user's roster plan, so his needs are up to date
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=state.auto)
    assisted = state.auto and board.user_id != 0
    if assisted:
        from cfbcoach.recruiting.assistant import spend_scouting

        spend_scouting(board, state)
    for when, kind in steps:
        if kind == "week":
            if assisted:
                from cfbcoach.recruiting.assistant import run_week
                from cfbcoach.recruiting.programs import user_home_games

                run_week(board, when, user_home_games(
                    conn, meta.season, board.user_id, when.isoformat(),
                    calendar_of(meta).signing_day.isoformat()))
            cycle.week(conn, board, when)
            state.last_step = when.isoformat()
            state.scouting_left = scouting_points(board)
            if assisted:
                from cfbcoach.recruiting.assistant import spend_scouting

                spend_scouting(board, state)
        elif kind == "early":
            cycle.early_signing(board, when)
            state.early_done = True
            _signing_story(board, when, "the early signing period")
        else:
            cycle.signing_day(board, when)
            state.signing_done = True
            _signing_story(board, when, "National Signing Day")
    cycle.save_board(conn, board, headlines)
    write_state(conn, state)
    return len(steps)


def _signing_story(board: cycle.Board, when: date, period: str) -> None:
    from cfbcoach.recruiting.queries import rank_classes

    if not board.user_id:
        return
    signed = sum(1 for r in board.prospects.values()
                 if r.team_id == board.user_id and r.status == SIGNED)
    ranks = rank_classes(board)
    place = next((n for n, (tid, _) in enumerate(ranks, start=1) if tid == board.user_id), None)
    where = f" The class ranks No. {place} nationally." if place else ""
    board.news.append((when.isoformat(), board.user_id,
                       f"{board.user.school} has {signed} signees after {period}",
                       f"{signed} prospects of the class of {board.class_year} have signed "
                       f"with {board.user.school}.{where}"))


def before_event(conn: Connection, meta: CareerMeta, day: date, headlines: list[str]) -> None:
    """The loop's hook: recruiting's steps up to ``day`` (the day about to be played)."""
    run_until(conn, meta, day, headlines)


def has_class(conn: Connection, class_year: int) -> bool:
    from cfbcoach.recruiting.tables import ensure_tables

    ensure_tables(conn)
    return bool(conn.execute(select(func.count()).select_from(recruit)
                             .where(recruit.c.class_year == class_year)).scalar())


def at_rollover(conn: Connection, meta: CareerMeta, year: int, dev: Any,
                headlines: list[str]) -> dict[int, int]:
    """The rollover's freshmen: the finished season's class signs through signing day and
    enrolls at ``year``, walk-ons fill rosters still short. Returns how many joined each team.
    ``meta`` is the finished season's."""
    from cfbcoach.recruiting.enroll import enroll, slim, walk_ons

    if not has_class(conn, year):
        from cfbcoach.career.rollover import freshmen

        return freshmen(conn, year, meta.seed, dev)
    run_until(conn, meta, calendar_of(meta).signing_day, headlines)
    joined = enroll(conn, meta.seed, year)
    for tid, n in walk_ons(conn, meta.seed, year).items():
        joined[tid] = joined.get(tid, 0) + n
    slim(conn, year)  # enrolled classes keep only what history reads
    return joined
