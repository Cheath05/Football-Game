"""Starting a career in a database that is a fresh copy of the base world (made by
``SaveManager.new_career``): the career's meta, the season's schedule, every team's playbooks and
the preseason polls (docs/SEASON.md, "New career").

Coach mode starts at one of a few low-prestige programs (``openings``): a seeded draw from the
weakest FBS programs, the same for a given world and season.

With ``league`` "nfl" the career begins at one of the NFL's clubs instead (nfl/job.py's ``start``):
college football is set up the same way, with every program an AI's.
"""

import json
from collections.abc import Callable, Mapping
from datetime import date, timedelta

from sqlalchemy import Connection, func, select

from cfbcoach.career.coach import start_coach
from cfbcoach.career.depth import fill_depth
from cfbcoach.career.meta import (
    CareerError,
    CareerMeta,
    CareerMode,
    CareerSettings,
    League,
    calendar_format_season,
    write_career,
)
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.polls import preseason_polls
from cfbcoach.career.season_start import record_season_start
from cfbcoach.career.sim import Simulator, default_sim
from cfbcoach.career.staff import book_lists, choose_schemes, generate_staffs
from cfbcoach.career.teams import TeamRow, Teams, load_teams_info
from cfbcoach.core.rng import derive_random, randint
from cfbcoach.defs.loader import load_game, load_world
from cfbcoach.defs.season import load_season_config
from cfbcoach.money.finance import setup_money
from cfbcoach.persistence.schema import (
    finance,
    game,
    game_meta,
    season,
    team_scheme,
    team_state,
)
from cfbcoach.recruiting import hooks as recruiting_hooks
from cfbcoach.season.calendar import season_calendar
from cfbcoach.season.schedule import ScheduledGame, season_schedule

OPENINGS = 5  # coach-mode jobs offered
OPENING_POOL = 15  # drawn from the FBS programs with the lowest prestige
COACH_NAME_MAX = 40


def game_key(season_year: int, week: int, home: str, away: str, neutral: bool) -> str:
    """A game's content key, which names its random streams: "2026-W05-michigan@ohio-state"."""
    return f"{season_year}-W{week:02d}-{away}{'vs' if neutral else '@'}{home}"


def world_season(conn: Connection) -> int:
    year = conn.execute(select(func.max(season.c.year))).scalar()
    if year is None:
        raise CareerError("the world has no season")
    return int(year)


def _world_seed(conn: Connection) -> int:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == "world")).scalar()
    try:
        value = json.loads(raw).get("seed") if raw else None
    except (ValueError, AttributeError):
        value = None
    return value if isinstance(value, int) else 0


def openings(conn: Connection, teams: Teams | None = None) -> list[TeamRow]:
    """Coach mode's jobs: ``OPENINGS`` drawn from the ``OPENING_POOL`` FBS programs with the
    lowest prestige, seeded by the world and season (so the offer stands while the user picks),
    listed by school."""
    year = world_season(conn)
    teams = teams or load_teams_info(conn, year)
    pool = sorted((t for t in teams.by_key.values() if t.level == "FBS"),
                  key=lambda t: (t.prestige, t.key))[:OPENING_POOL]
    rng = derive_random(_world_seed(conn), "openings", year)
    picked = [pool.pop(randint(rng, 0, len(pool) - 1)) for _ in range(min(OPENINGS, len(pool)))]
    return sorted(picked, key=lambda t: t.school)


# What starting a career goes through, for the start page's progress bar (``progress`` below
# reports the stages from 1; the session reports the copy and the save).
START_STAGES = ("Copying the world", "Building the schedules", "Choosing every team's playbooks",
                "Hiring the coaching staffs", "Setting up the finances",
                "Scouting the recruiting class", "Taking the preseason polls", "Saving")


def start_career(conn: Connection, *, mode: CareerMode, team: str, coach: str, seed: int,
                 settings: CareerSettings | None = None,
                 sim: Simulator | None = None,
                 progress: Callable[[int], None] | None = None,
                 league: League = "ncaa", assistant: bool = False) -> CareerMeta:
    """Make the database a career at the start of the first season. ``CareerError`` when the
    team isn't an FBS team (or, in coach mode, isn't one of the openings) or the coach has no
    name. ``progress`` hears each stage as it starts (its index in ``START_STAGES``).
    ``assistant``: in the NFL, whether his assistant GM runs the front office."""
    report = progress or (lambda _stage: None)
    name = " ".join(coach.split())
    if not name or len(name) > COACH_NAME_MAX:
        raise CareerError(f"the coach needs a name of 1 to {COACH_NAME_MAX} characters")
    year = world_season(conn)
    game_def = load_game()
    if year != game_def.first_season:
        raise CareerError(f"the world is for {year}, but careers start in "
                          f"{game_def.first_season}: rebuild the world")
    teams = load_teams_info(conn, year)
    if league == "nfl":
        from cfbcoach.nfl import job

        club = job.check_start(conn, mode, team, year)
        school, abbr, record = club.name, club.abbr, "0-0"
        chosen = None
    else:
        chosen = teams.by_key.get(team)
        if chosen is None or chosen.level != "FBS":
            raise CareerError(f"{team!r} isn't an FBS team")
        if mode == "coach" and team not in {t.key for t in openings(conn, teams)}:
            raise CareerError(f"{chosen.school} isn't one of the openings")
        school, abbr, record = chosen.school, chosen.abbr, "0-0 (0-0)"
    meta = CareerMeta(mode=mode, league=league, team=team, school=school, abbr=abbr, coach=name,
                      season=year, game_date=game_def.career_start.isoformat(),
                      phase="preseason", week=0, record=record, seed=seed,
                      settings=settings or CareerSettings())
    report(1)
    config = load_season_config()
    calendar = season_calendar(config.calendar, year, format_season=calendar_format_season(meta))
    schedule = season_schedule(seed, year, load_world(), config)
    store_schedule(conn, schedule, teams, year)
    first = min(g.week for g in schedule)
    meta = meta.model_copy(update={"week": first})
    simulator = sim or default_sim()
    report(2)
    schemes = simulator.default_playbooks(conn, list(teams.by_key), season=year)
    conn.execute(team_scheme.insert(), [
        {"team_id": teams.by_key[key].id, "offense": offense, "defense": defense, "plan": "{}"}
        for key, (offense, defense) in sorted(schemes.items())])
    report(3)
    setup_management(conn, meta, teams, simulator, schemes)
    report(4)
    setup_money(conn, seed=seed, season=year, today=game_def.career_start)
    if chosen is not None:
        start_coach(conn, meta, teams)
    report(5)
    recruiting_hooks.start(conn, meta)  # M7: the class recruited this season
    report(6)
    preseason_polls(conn, seed=seed, season=year, teams=teams)
    record_season_start(conn, year)  # overalls as the season begins
    desk = NewsDesk(conn, year)
    verb = "takes over" if mode == "classic" else "is hired"
    kickoff = calendar.week(first).saturday - timedelta(days=5)
    if chosen is None:
        from cfbcoach.career.pro_loop import settle
        from cfbcoach.nfl import club as clubs
        from cfbcoach.nfl import job
        from cfbcoach.nfl.season import ensure as nfl_ensure

        write_career(conn, meta)
        nfl_ensure(conn, meta)
        clubs.post(conn, meta, club.id, meta.game_date, f"{name} {verb} in {club.school}",
                   f"{name} is the new head coach and general manager of the {club.name}. Rosters "
                   "are cut to 53 at the end of August, and the season starts in September.")
        job.start(conn, meta, simulator, assistant)
        return settle(conn, meta)
    desk.post(meta.game_date, "career", chosen, f"{name} {verb} at {chosen.school}",
              f"{name} is the new head coach of the {chosen.school} {chosen.nickname}. Camp "
              f"opens {calendar.camp_opens:%B} {calendar.camp_opens.day}, and game week "
              f"starts {kickoff:%B} {kickoff.day}.")
    write_career(conn, meta)
    from cfbcoach.career.goals import announce

    announce(conn, meta, teams, desk)  # the athletic director's goals for the season
    from cfbcoach.nfl.season import ensure as nfl_ensure

    nfl_ensure(conn, meta)  # the NFL's season and front offices, when the world has the NFL
    return meta


def store_schedule(conn: Connection, schedule: tuple[ScheduledGame, ...], teams: Teams,
                   year: int) -> None:
    conn.execute(game.insert(), [
        {"key": game_key(year, g.week, g.home, g.away, g.neutral), "season": year,
         "week": g.week, "date": g.date.isoformat(), "kind": "regular", "name": g.name,
         "home_id": teams.by_key[g.home].id, "away_id": teams.by_key[g.away].id,
         "neutral": g.neutral, "conference_game": g.conference_game, "site": g.site,
         "status": "scheduled", "overtimes": 0}
        for g in schedule])


def setup_management(conn: Connection, meta: CareerMeta, teams: Teams, sim: Simulator,
                     schemes: Mapping[str, tuple[str, str]]) -> None:
    """M6's part of a new career: every FBS team's staff (its coordinators favouring the
    playbooks the team runs) and the free agents, the AI teams' playbooks chosen with them, and
    the user's depth chart."""
    fbs = sorted(t.key for t in teams.by_key.values() if t.level == "FBS")
    scores = sim.playbook_scores(conn, fbs, season=meta.season)
    generate_staffs(conn, meta, teams, book_lists(scores), schemes)
    choose_schemes(conn, sim, [k for k in fbs if k != meta.team], season=meta.season,
                   scores=scores)
    if meta.league == "ncaa":
        fill_depth(conn, sim, meta.team, season=meta.season)


def ensure_management(conn: Connection, meta: CareerMeta, sim: Simulator) -> bool:
    """A career from before M6 (schema v4) gets its staffs and depth chart. True if it did."""
    if conn.execute(select(team_state.c.team_id).limit(1)).first() is not None:
        return False
    teams = load_teams_info(conn, meta.season)
    schemes = {teams.by_id[r.team_id].key: (r.offense, r.defense)
               for r in conn.execute(select(team_scheme))}
    setup_management(conn, meta, teams, sim, schemes)
    return True


def ensure_money(conn: Connection, meta: CareerMeta) -> bool:
    """A career from before M8 (schema v5) gets its finances, facilities and pay. True if it
    did."""
    if conn.execute(select(finance.c.team_id).limit(1)).first() is not None:
        return False
    setup_money(conn, seed=meta.seed, season=meta.season,
                today=date.fromisoformat(meta.game_date))
    return True
