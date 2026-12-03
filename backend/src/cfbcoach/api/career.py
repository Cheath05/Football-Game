"""The career's routes (docs/SEASON.md, "API"): starting a career, advancing it, and the pages'
reads (dashboard, schedule, scoreboard, standings, rankings, a game's report, settings). Thin:
validation and orchestration only; the work is in ``cfbcoach.career``.

Every route needs a loaded career (409 otherwise, like /api/career), except starting one and the
openings, which read the base world. The career's seed is drawn here, never in the simulation.
"""

import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from cfbcoach.api.routes import CareerOut, Session
from cfbcoach.career import history, queries
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import (
    CareerError,
    CareerMeta,
    CareerSettings,
    CfpFormat,
    read_career,
    write_career,
)
from cfbcoach.career.new import openings
from cfbcoach.persistence.database import read_meta

router = APIRouter(prefix="/api")
SEED_LIMIT = 2**53  # a seed JavaScript can hold exactly


@contextmanager
def _answers() -> Iterator[None]:
    """The career's own errors as HTTP ones."""
    try:
        yield
    except queries.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except queries.NotPlayed as exc:
        raise HTTPException(409, str(exc)) from exc
    except CareerError as exc:
        raise HTTPException(422, str(exc)) from exc


# --- Shapes (docs/SEASON.md) ------------------------------------------------------------------


class TeamBrief(BaseModel):
    key: str
    school: str
    abbr: str
    nickname: str
    color_primary: str
    color_secondary: str
    level: Literal["FBS", "FCS"]
    conference: str  # the conference's key
    overall: int | None
    prestige: int


class RankedTeam(TeamBrief):
    rank: int | None  # AP
    record: str  # "7-2"


class GameSide(RankedTeam):
    score: int | None


class GameLine(BaseModel):
    game_id: int
    season: int
    week: int
    date: str
    kind: str
    name: str | None
    neutral: bool
    conference_game: bool
    status: Literal["scheduled", "final"]
    home: GameSide
    away: GameSide
    overtimes: int


class NewCareerIn(BaseModel):
    slot: int = Field(ge=1, le=3)
    mode: Literal["classic", "coach"]
    team: str | None = None  # classic: any FBS team
    coach: str
    opening: str | None = None  # coach mode: one of /api/career/openings


class OpeningsOut(BaseModel):
    openings: list[TeamBrief]


class AdvanceIn(BaseModel):
    to: Literal["week", "next_event", "user_game", "regular_season_end", "postseason_end",
                "season_end", "next_season"]


class AdvanceOut(BaseModel):
    date: str
    phase: str
    week: int | None
    weeks_played: list[int]
    user_games: list[GameLine]
    headlines: list[str]  # newest last


class Ranks(BaseModel):
    ap: int | None
    coaches: int | None
    cfp: int | None


class DashboardTeam(RankedTeam):
    conference_record: str
    ranks: Ranks


class StandingsRow(BaseModel):
    team: RankedTeam
    conf_w: int
    conf_l: int
    w: int
    l: int  # noqa: E741 (the contract's name)
    pf: int
    pa: int
    streak: str
    division: str | None = None  # Sun Belt and SWAC: rows run division by division


class StandingsTable(BaseModel):
    conference: str
    name: str
    rows: list[StandingsRow]


class NewsItem(BaseModel):
    date: str
    kind: str
    headline: str
    body: str


class DashboardOut(BaseModel):
    career: CareerMeta
    team: DashboardTeam
    next_game: GameLine | None
    last_game: GameLine | None
    top25: list[RankedTeam]
    standings: StandingsTable
    news: list[NewsItem]


class ScheduleOut(BaseModel):
    team: RankedTeam
    season: int
    games: list[GameLine]


class ScoreboardWeek(BaseModel):
    week: int
    label: str
    date: str
    played: bool


class ScoreboardOut(BaseModel):
    season: int
    week: int
    weeks: list[ScoreboardWeek]
    games: list[GameLine]


class StandingsOut(BaseModel):
    season: int
    tables: list[StandingsTable]


class RankingRow(BaseModel):
    rank: int
    team: RankedTeam
    points: int | None
    first_place: int | None
    previous: int | None


class OtherVotes(BaseModel):
    team: TeamBrief
    points: int


class RankingsOut(BaseModel):
    season: int
    week: int
    poll: Literal["ap", "coaches", "cfp"]
    weeks: list[int]
    week_labels: dict[int, str]  # "Preseason", "Week 5", "Final"
    rows: list[RankingRow]
    others: list[OtherVotes]


class BracketTeam(TeamBrief):
    seed: int | None


class BracketGame(BaseModel):
    key: str  # "quarterfinals-2"
    round: str
    date: str
    name: str  # the round's, or the bowl's ("Vrbo Fiesta Bowl")
    site: str | None  # a bowl's or neutral venue; None on campus (the better seed hosts)
    teams: list[BracketTeam | None]  # two: the better slot first, None while unknown
    winner: str | None  # the winner's key
    game: GameLine | None  # once both teams are known: the game, with its score when played


class BracketRound(BaseModel):
    key: str
    name: str
    games: list[BracketGame]


class CfpEntrant(BaseModel):
    seed: int
    team: RankedTeam
    bid: str  # power-four-champion, group-of-six, notre-dame or at-large
    bye: bool
    rank: int | None  # in the committee's final ranking


class CfpOut(BaseModel):
    format: str  # "twelve-team", "twenty-four-team"
    teams: int
    field: list[CfpEntrant]
    rounds: list[BracketRound]
    champion: str | None


class FcsEntrant(BaseModel):
    slot: int
    seed: int | None  # None for the unseeded
    team: TeamBrief
    bid: str  # automatic or at-large


class FcsOut(BaseModel):
    field: list[FcsEntrant]
    rounds: list[BracketRound]
    champion: str | None


class ConferenceChampion(BaseModel):
    conference: str
    name: str
    team: TeamBrief


class Champions(BaseModel):
    national: TeamBrief | None
    fcs: TeamBrief | None
    conferences: list[ConferenceChampion]  # once the season is over


class PostseasonOut(BaseModel):
    season: int
    title_games: list[GameLine]
    cfp: CfpOut | None  # from selection day
    bowls: list[GameLine]
    fcs: FcsOut | None
    celebration_bowl: GameLine | None
    champions: Champions


class SeasonChampions(BaseModel):
    season: int
    national: TeamBrief | None
    fcs: TeamBrief | None


class TeamSeason(BaseModel):
    season: int
    conference: str | None  # its short name that season
    w: int
    l: int  # noqa: E741 (the contract's name)
    conf_w: int
    conf_l: int
    ap_rank: int | None
    cfp_rank: int | None
    conference_champion: bool
    bowl: str | None
    bowl_result: Literal["W", "L"] | None
    cfp_seed: int | None
    cfp_result: str | None  # "champion", or the round it went out in


class HistoryOut(BaseModel):
    champions: list[SeasonChampions]  # newest first
    team: TeamBrief  # the user's
    seasons: list[TeamSeason]  # the user's finished seasons, newest first


class TeamSeasonsOut(BaseModel):
    team: RankedTeam
    seasons: list[TeamSeason]


class SettingsIn(BaseModel):
    cfp_format: CfpFormat


class SettingsOut(BaseModel):
    cfp_format: CfpFormat


# --- Routes -----------------------------------------------------------------------------------


@router.post("/career/new")
def new_career(body: NewCareerIn, session: Session) -> CareerOut:
    """Start a career in an empty slot: classic at any FBS team, or coach mode at one of the
    openings."""
    team = body.team if body.mode == "classic" else (body.opening or body.team)
    if not team:
        raise HTTPException(422, "pick a team" if body.mode == "classic" else "pick an opening")
    with _answers():
        session.new_career(body.slot, mode=body.mode, team=team, coach=body.coach,
                           seed=secrets.randbelow(SEED_LIMIT))
    return CareerOut(slot=body.slot, meta=read_meta(session.engine))


@router.get("/career/openings")
def career_openings(session: Session) -> OpeningsOut:
    """Coach mode's jobs: a few of the lowest-prestige FBS programs."""
    with session.read_world() as conn:
        return OpeningsOut(openings=[TeamBrief.model_validate(t.brief())
                                     for t in openings(conn)])


@router.post("/career/advance")
def advance_career(body: AdvanceIn, session: Session) -> AdvanceOut:
    """Play forward, autosaving after every week. 409 without a career."""
    with session.simulating(), session.engine.connect() as conn, _answers():
        result = advance(conn, body.to, sim=session.sim,
                         on_week=lambda _week: session.autosave())
        if not result.weeks_played:
            session.autosave()
        lines = queries.game_lines(conn, result.user_game_ids)
    return AdvanceOut(date=result.date, phase=result.phase, week=result.week,
                      weeks_played=list(result.weeks_played),
                      user_games=[GameLine.model_validate(line) for line in lines],
                      headlines=list(result.headlines))


@router.get("/dashboard")
def dashboard(session: Session) -> DashboardOut:
    with session.read() as conn, _answers():
        return DashboardOut.model_validate(queries.dashboard(conn))


@router.get("/schedule")
def schedule(session: Session, team: str | None = None,
             season: int | None = None) -> ScheduleOut:
    with session.read() as conn, _answers():
        return ScheduleOut.model_validate(queries.schedule(conn, team, season))


@router.get("/scoreboard")
def scoreboard(session: Session, season: int | None = None,
               week: int | None = None) -> ScoreboardOut:
    with session.read() as conn, _answers():
        return ScoreboardOut.model_validate(queries.scoreboard(conn, season, week))


@router.get("/standings")
def standings(session: Session, season: int | None = None,
              conference: str | None = None) -> StandingsOut:
    with session.read() as conn, _answers():
        return StandingsOut.model_validate(queries.standings(conn, season, conference))


@router.get("/rankings")
def rankings(session: Session, season: int | None = None, week: int | None = None,
             poll: Literal["ap", "coaches", "cfp"] = "ap") -> RankingsOut:
    with session.read() as conn, _answers():
        return RankingsOut.model_validate(queries.rankings(conn, season, week, poll))


@router.get("/games/{game_id}")
def game_report(game_id: int, session: Session) -> dict[str, Any]:
    """The game's report (docs/ENGINE.md, GameReport): the stored one for the user's games,
    otherwise rebuilt from the box scores with no plays, drives or scoring."""
    with session.read() as conn, _answers():
        return queries.game_report(conn, game_id)


@router.get("/postseason")
def postseason(session: Session, season: int | None = None) -> PostseasonOut:
    """A season's title games, CFP bracket, bowls, FCS bracket and champions."""
    with session.read() as conn, _answers():
        return PostseasonOut.model_validate(history.postseason(conn, season))


@router.get("/history")
def career_history(session: Session) -> HistoryOut:
    """Past champions and the user's finished seasons."""
    with session.read() as conn, _answers():
        return HistoryOut.model_validate(history.history(conn))


@router.get("/teams/{key}/seasons")
def team_seasons(key: str, session: Session) -> TeamSeasonsOut:
    """A team's finished seasons, year by year."""
    with session.read() as conn, _answers():
        return TeamSeasonsOut.model_validate(history.team_seasons(conn, key))


@router.get("/settings")
def get_settings(session: Session) -> SettingsOut:
    with session.read() as conn, _answers():
        return SettingsOut(cfp_format=read_career(conn).settings.cfp_format)


@router.put("/settings")
def put_settings(body: SettingsIn, session: Session) -> SettingsOut:
    with session.write() as conn, _answers():
        meta = read_career(conn)
        settings = CareerSettings(cfp_format=body.cfp_format)
        write_career(conn, meta.model_copy(update={"settings": settings}))
    return SettingsOut(cfp_format=body.cfp_format)
