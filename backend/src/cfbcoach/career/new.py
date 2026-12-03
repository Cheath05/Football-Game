"""Starting a career in a database that is a fresh copy of the base world (made by
``SaveManager.new_career``): the career's meta, the season's schedule, every team's playbooks and
the preseason polls (docs/SEASON.md, "New career").

Coach mode starts at one of a few low-prestige programs (``openings``): a seeded draw from the
weakest FBS programs, the same for a given world and season.
"""

import json
from datetime import timedelta

from sqlalchemy import Connection, func, select

from cfbcoach.career.meta import (
    CareerError,
    CareerMeta,
    CareerMode,
    CareerSettings,
    calendar_format_season,
    write_career,
)
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.polls import preseason_polls
from cfbcoach.career.sim import Simulator, default_sim
from cfbcoach.career.teams import TeamRow, Teams, load_teams_info
from cfbcoach.core.rng import derive_random, randint
from cfbcoach.defs.loader import load_game, load_world
from cfbcoach.defs.season import load_season_config
from cfbcoach.persistence.schema import game, game_meta, season, team_scheme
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


def start_career(conn: Connection, *, mode: CareerMode, team: str, coach: str, seed: int,
                 settings: CareerSettings | None = None,
                 sim: Simulator | None = None) -> CareerMeta:
    """Make the database a career at the start of the first season. ``CareerError`` when the
    team isn't an FBS team (or, in coach mode, isn't one of the openings) or the coach has no
    name."""
    name = " ".join(coach.split())
    if not name or len(name) > COACH_NAME_MAX:
        raise CareerError(f"the coach needs a name of 1 to {COACH_NAME_MAX} characters")
    year = world_season(conn)
    game_def = load_game()
    if year != game_def.first_season:
        raise CareerError(f"the world is for {year}, but careers start in "
                          f"{game_def.first_season}: rebuild the world")
    teams = load_teams_info(conn, year)
    chosen = teams.by_key.get(team)
    if chosen is None or chosen.level != "FBS":
        raise CareerError(f"{team!r} isn't an FBS team")
    if mode == "coach" and team not in {t.key for t in openings(conn, teams)}:
        raise CareerError(f"{chosen.school} isn't one of the openings")
    meta = CareerMeta(mode=mode, team=team, school=chosen.school, abbr=chosen.abbr, coach=name,
                      season=year, game_date=game_def.career_start.isoformat(),
                      phase="preseason", week=0, record="0-0 (0-0)", seed=seed,
                      settings=settings or CareerSettings())
    config = load_season_config()
    calendar = season_calendar(config.calendar, year, format_season=calendar_format_season(meta))
    schedule = season_schedule(seed, year, load_world(), config)
    store_schedule(conn, schedule, teams, year)
    first = min(g.week for g in schedule)
    meta = meta.model_copy(update={"week": first})
    simulator = sim or default_sim()
    schemes = simulator.default_playbooks(conn, list(teams.by_key), season=year)
    conn.execute(team_scheme.insert(), [
        {"team_id": teams.by_key[key].id, "offense": offense, "defense": defense, "plan": "{}"}
        for key, (offense, defense) in sorted(schemes.items())])
    preseason_polls(conn, seed=seed, season=year, teams=teams)
    desk = NewsDesk(conn, year)
    verb = "takes over" if mode == "classic" else "is hired"
    kickoff = calendar.week(first).saturday - timedelta(days=5)
    desk.post(meta.game_date, "career", chosen, f"{name} {verb} at {chosen.school}",
              f"{name} is the new head coach of the {chosen.school} {chosen.nickname}. Camp "
              f"opens {calendar.camp_opens:%B} {calendar.camp_opens.day}, and game week "
              f"starts {kickoff:%B} {kickoff.day}.")
    write_career(conn, meta)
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
