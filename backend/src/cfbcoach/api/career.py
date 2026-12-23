"""The career's routes (docs/SEASON.md, "API"): starting a career, advancing it, and the pages'
reads (dashboard, schedule, scoreboard, standings, rankings, a game's report, settings). Thin:
validation and orchestration only; the work is in ``cfbcoach.career``.

Every route needs a loaded career (409 otherwise, like /api/career), except starting one and the
openings, which read the base world. The career's seed is drawn here, never in the simulation.
"""

import datetime as dt
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, select

from cfbcoach.api.routes import CareerOut, Session
from cfbcoach.api.session import CareerSession as SessionType
from cfbcoach.api.world import PotentialOut
from cfbcoach.career import depth, history, practice, queries, scheme, staff
from cfbcoach.career.coach import require_job
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import (
    CareerError,
    CareerMeta,
    CfpFormat,
    read_career,
    write_career,
)
from cfbcoach.career.new import START_STAGES, ensure_management, openings
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.sim import Simulator, default_sim
from cfbcoach.career.teams import TeamRow, load_teams_info
from cfbcoach.nfl import club as clubs
from cfbcoach.nfl import coaches as nfl_coaches
from cfbcoach.nfl.tables import nfl_slot
from cfbcoach.persistence.database import read_meta
from cfbcoach.persistence.schema import staff as staff_table
from cfbcoach.persistence.schema import team as team_table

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


def college_only(session: Session) -> None:
    """A dependency of college football's own pages (recruiting, the portal, NIL, the program's
    money): 422 for a user who coaches in the NFL, whose front office has its own."""
    with session.read() as conn, _answers():
        if read_career(conn).league == "nfl":
            raise CareerError("this is for a college coach: you coach in the NFL")


# --- Shapes (docs/SEASON.md) ------------------------------------------------------------------


class TeamBrief(BaseModel):
    key: str
    school: str
    abbr: str
    nickname: str
    color_primary: str
    color_secondary: str
    level: Literal["FBS", "FCS", "NFL"]
    conference: str  # the conference's key
    overall: int | None
    prestige: int


class RankedTeam(TeamBrief):
    rank: int | None  # AP
    record: str  # "7-2"


class GameSide(RankedTeam):
    score: int | None


class GameLine(BaseModel):
    # Whose game: college football's and the NFL's ids overlap (GET /api/nfl/games/{id}).
    league: Literal["ncaa", "nfl"] = "ncaa"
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
    division_game: bool = False  # an NFL game's


class NewCareerIn(BaseModel):
    slot: int = Field(ge=1, le=3)
    mode: Literal["classic", "coach"]
    league: Literal["ncaa", "nfl"] = "ncaa"  # "nfl": head coach and general manager of a club
    assistant: bool = False  # in the NFL: his assistant GM runs the front office
    team: str | None = None  # classic: any FBS team, or any NFL club
    coach: str
    opening: str | None = None  # coach mode: one of /api/career/openings (or nfl-clubs')


class OpeningsOut(BaseModel):
    openings: list[TeamBrief]


class StartClub(BaseModel):
    team: TeamBrief
    division: str  # "AFC East"
    rank: int  # its roster's place in the league by rating, 1 the best
    cap_room: int | None  # US dollars
    last_season: str | None  # its real record the season before the career: "14-3"
    expected_wins: float  # what its owner will expect
    opening: bool  # one of coach mode's jobs


class StartDivision(BaseModel):
    name: str
    clubs: list[StartClub]


class StartClubsOut(BaseModel):
    season: int
    last_season: int  # the season of ``StartClub.last_season``
    divisions: list[StartDivision]  # AFC first, in the league's order


class AdvanceIn(BaseModel):
    to: Literal["week", "next_event", "user_game", "regular_season_end", "postseason_end",
                "season_end", "next_season", "date"]
    date: dt.date | None = None  # ``to: "date"``: the day to sim to (its morning)


class AdvanceOut(BaseModel):
    date: str
    phase: str
    week: int | None
    weeks_played: list[int]
    user_games: list[GameLine]
    headlines: list[str]  # newest last
    game_day: GameLine | None = None  # stopped on the user's game day: his game, to play
    season_over: int | None = None  # a season that ended on the way: GET /season-summary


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
    t: int = 0  # ties (the NFL's)
    streak: str
    division: str | None = None  # Sun Belt and SWAC: rows run division by division


class StandingsTable(BaseModel):
    conference: str
    name: str
    ordered_by: Literal["conference", "overall"]  # overall before conference play starts
    rows: list[StandingsRow]


class NewsItem(BaseModel):
    date: str
    kind: str
    # Home's section (career/news.py's section_of): the user's team, his conference, recruiting
    # (and the portal) or the rest of college football
    section: Literal["team", "conference", "recruiting", "national", "nfl"] = "national"
    headline: str
    body: str
    favorite: bool = False  # NFL news about the user's favourite team


class HotSeatBrief(BaseModel):
    value: int  # 0-100
    label: str
    expected_wins: float
    goal: str | None
    wins: int
    losses: int
    ties: int = 0
    projected_wins: float
    firing: bool


class CoachBrief(BaseModel):
    status: Literal["employed", "unemployed", "retired"]
    reputation: float
    hot_seat: HotSeatBrief | None  # while employed
    offers: int  # open job offers


class DashboardOut(BaseModel):
    career: CareerMeta
    team: DashboardTeam
    next_game: GameLine | None
    last_game: GameLine | None
    top25: list[RankedTeam]
    standings: StandingsTable
    news: list[NewsItem]
    coach: CoachBrief
    game_day: bool  # Continue stopped on the user's game day: watch or sim his game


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


class RanksOut(BaseModel):
    """The AP top 25 as it stands (GET /api/ranks), for the "#12" before a ranked team's name."""
    season: int  # the poll's: last season's before this season's first poll
    week: int | None  # null: no poll at all yet
    label: str | None  # "Week 5", "Preseason", "Final", "2026 final"
    ranks: dict[str, int]  # team key -> rank, best first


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
    conferences: list[ConferenceChampion]  # every conference's champion that season


class TitleGame(BaseModel):
    game_id: int
    name: str | None  # "SEC Championship"
    opponent: TeamBrief
    result: Literal["W", "L"]
    score: str  # the team's first: "31-24"


class ProgramSummary(BaseModel):
    seasons: int
    wins: int
    losses: int
    conference_titles: int
    title_games: int  # conference title games played
    bowl_wins: int
    playoffs: int
    national_titles: int


class TeamSeason(BaseModel):
    season: int
    conference: str | None  # its short name that season
    conference_name: str | None  # its full name ("Southeastern Conference")
    title_game: TitleGame | None  # its conference title game, once played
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
    summary: ProgramSummary  # the user's program over them


class TeamSeasonsOut(BaseModel):
    team: RankedTeam
    seasons: list[TeamSeason]


class SettingsIn(BaseModel):
    cfp_format: CfpFormat
    allow_firing: bool | None = None  # classic mode: left out, it stays as it is


class SettingsOut(BaseModel):
    cfp_format: CfpFormat
    allow_firing: bool  # classic mode's choice (coach mode: the AD can always fire you)
    mode: Literal["classic", "coach"]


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
                           seed=secrets.randbelow(SEED_LIMIT), league=body.league,
                           assistant=body.assistant)
    return CareerOut(slot=body.slot, meta=read_meta(session.engine))


class StartProgressOut(BaseModel):
    stage: str  # what it's doing: "Hiring the coaching staffs"
    done: int  # stages finished
    total: int


@router.get("/career/starting")
def career_starting(session: Session) -> StartProgressOut | None:
    """How far the career being started has got (null: none is). The start page polls it while
    ``POST /career/new`` runs, which takes a few seconds; it never waits for the session's lock."""
    stage = session.starting
    if stage is None:
        return None
    return StartProgressOut(stage=START_STAGES[stage], done=stage, total=len(START_STAGES))


@router.get("/career/openings")
def career_openings(session: Session) -> OpeningsOut:
    """Coach mode's jobs: a few of the lowest-prestige FBS programs, from the base world (as
    ``start_career`` checks them), not the loaded career's later seasons."""
    with session.read_base_world() as conn:
        return OpeningsOut(openings=[TeamBrief.model_validate(t.brief())
                                     for t in openings(conn)])


@router.get("/career/nfl-clubs")
def nfl_clubs(session: Session) -> StartClubsOut:
    """The NFL's 32 clubs for a new career there, by division, with coach mode's openings marked
    (from the base world, as ``career_openings``)."""
    from cfbcoach.nfl.start import start_clubs

    with session.read_base_world() as conn, _answers():
        return StartClubsOut.model_validate(start_clubs(conn))


@router.post("/career/advance")
def advance_career(body: AdvanceIn, session: Session) -> AdvanceOut:
    """Play forward, autosaving after every week. 409 without a career."""
    saved: list[int] = []  # the calendar weeks autosaved after a game day, this advance
    behind = False  # a game day played since the last autosave

    def on_week(week: int) -> None:
        # Once a calendar week (the postseason has a game day most days of some weeks: an
        # autosave copies and checks the whole career, which is slow on a phone), and the
        # advance's end catches up.
        nonlocal behind
        if saved and saved[-1] == week:
            behind = True
            return
        session.autosave()
        saved.append(week)
        behind = False

    with session.simulating(backup=True), session.engine.connect() as conn, _answers():
        before = read_career(conn)
        conn.rollback()
        result = advance(conn, body.to, sim=session.sim, on_week=on_week, until=body.date)
        if not result.weeks_played or behind:
            session.autosave()
        lines = queries.game_lines(conn, result.user_game_ids)
        waiting = queries.game_day_game(conn)
        game_day = queries.game_lines(conn, [waiting]) if waiting is not None else []
        after = read_career(conn)
        conn.rollback()
    ended = before.phase != "offseason" and (after.phase == "offseason"
                                             or after.season > before.season)
    return AdvanceOut(date=result.date, phase=result.phase, week=result.week,
                      weeks_played=list(result.weeks_played),
                      user_games=[GameLine.model_validate(line) for line in lines],
                      headlines=list(result.headlines),
                      game_day=GameLine.model_validate(game_day[0]) if game_day else None,
                      season_over=before.season if ended else None)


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


@router.get("/ranks")
def ranks(session: Session) -> RanksOut:
    """The AP top 25 by team key: the season's latest poll, or last season's final one before
    this season's first."""
    with session.read() as conn, _answers():
        return RanksOut.model_validate(queries.current_ranks(conn))


@router.get("/games/{game_id}")
def game_report(game_id: int, session: Session) -> dict[str, Any]:
    """The game's report (docs/ENGINE.md, GameReport): the stored one for the user's games,
    otherwise rebuilt from the box scores with no plays, drives or scoring."""
    with session.read() as conn, _answers():
        report = queries.game_report(conn, game_id)
        # Each side's AP rank going into the game's week, for "#12" before its name.
        for side, rank in queries.game_ranks(conn, game_id).items():
            report[side] = {**report[side], "rank": rank}
    # The setup kept to watch it again (POST /api/live {replay}) stays on the server.
    report["watchable"] = report.pop("live_setup", None) is not None
    return report


@router.get("/postseason")
def postseason(session: Session, season: int | None = None) -> PostseasonOut:
    """A season's title games, CFP bracket, bowls, FCS bracket and champions."""
    with session.read() as conn, _answers():
        return PostseasonOut.model_validate(history.postseason(conn, season))


class SeasonSummaryRow(BaseModel):
    seed: int
    team: RankedTeam


class SummaryNews(BaseModel):
    date: str
    kind: str
    headline: str


class SummaryConference(BaseModel):
    name: str
    summary: str  # the section's one line
    champion: TeamBrief | None
    place: int | None  # the user's
    top: list[StandingsRow]
    news: list[SummaryNews]


class SummaryNational(BaseModel):
    summary: str
    champion: TeamBrief | None
    cfp: list[SeasonSummaryRow] | None  # the field, by seed
    final: GameLine | None  # the CFP final
    top10: list[RankedTeam]  # the final AP poll


class SummaryChampion(BaseModel):
    conference: str
    team: TeamBrief


class SummaryChampions(BaseModel):
    summary: str
    teams: list[SummaryChampion]


class SeasonSummaryOut(BaseModel):
    season: int
    # An NFL user's: ``conference`` is his division, ``national`` the Super Bowl (``top10`` the
    # power rankings) and ``champions`` the division winners.
    league: Literal["ncaa", "nfl"] = "ncaa"
    over: bool  # the season's end has been reached
    team: RankedTeam
    lines: list[str]  # the user's season in two or three lines
    conference: SummaryConference
    national: SummaryNational
    champions: SummaryChampions


@router.get("/season-summary")
def season_summary(session: Session, season: int | None = None) -> SeasonSummaryOut:
    """A season in brief: the pop-up when it ends."""
    from cfbcoach.career.summary import season_summary as summary

    with session.read() as conn, _answers():
        return SeasonSummaryOut.model_validate(summary(conn, season))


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
        meta = read_career(conn)
        return SettingsOut(cfp_format=meta.settings.cfp_format,
                           allow_firing=meta.settings.allow_firing, mode=meta.mode)


@router.put("/settings")
def put_settings(body: SettingsIn, session: Session) -> SettingsOut:
    with session.write() as conn, _answers():
        meta = read_career(conn)
        firing = meta.settings.allow_firing if body.allow_firing is None else body.allow_firing
        # The rest of the settings (quick results...) stay as they are.
        settings = meta.settings.model_copy(update={"cfp_format": body.cfp_format,
                                                    "allow_firing": firing})
        write_career(conn, meta.model_copy(update={"settings": settings}))
    return SettingsOut(cfp_format=settings.cfp_format, allow_firing=settings.allow_firing,
                       mode=meta.mode)


# --- Management (M6): depth chart, scheme, staff, practice --------------------------------------


class DepthPlayer(BaseModel):
    id: int
    first_name: str
    last_name: str
    position: str  # his own
    jersey: int | None
    overall: int
    depth: int  # where the user listed him, 1 = first
    slot: str | None  # the starting slot he plays ("X", "MIKE"); null: a backup, or hurt
    out_of_position: bool
    injury: str | None
    injury_weeks: int
    season_ending: bool
    class_year: int  # year in the program, 1 = first season
    class_label: str  # Fr, So, Jr, Sr or 5th
    seasons_left: int  # of eligibility, counting this one (5-in-5)
    years_pro: int | None = None  # a pro's NFL seasons before this one (no class or eligibility)
    potential: PotentialOut | None  # the staff's estimate (career/potential.py)
    overall_start: int | None = None  # his overall as the season began (career/season_start.py)


class DepthPosition(BaseModel):
    position: str  # an engine position, or KR / PR
    slots: list[str]  # its starters' slots, in order
    size: int  # how many the chart holds
    players: list[DepthPlayer]  # as they will play: the healthy in order, then the injured


class OutOfPosition(BaseModel):
    position: str
    player: int
    plays: str


class DepthChartOut(BaseModel):
    stored: bool
    positions: list[DepthPosition]
    flags: list[OutOfPosition] = []


class DepthChartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chart: dict[str, list[int]]  # the positions to change: ids, first on the chart first


class GamePlanIO(BaseModel):
    """engine.inputs.GamePlan's sliders, 0-100; null takes the playbook's default."""

    model_config = ConfigDict(extra="forbid")

    run_pass: int | None = Field(None, ge=0, le=100)
    tempo: int | None = Field(None, ge=0, le=100)
    deep_shots: int | None = Field(None, ge=0, le=100)
    blitz_rate: int | None = Field(None, ge=0, le=100)
    shell: int | None = Field(None, ge=0, le=100)
    man_zone: int | None = Field(None, ge=0, le=100)
    press: int | None = Field(None, ge=0, le=100)
    fourth_down: int | None = Field(None, ge=0, le=100)
    two_point: int | None = Field(None, ge=0, le=100)


class CoordinatorBrief(BaseModel):
    name: str
    prefers: str | None  # his favourite playbook


class Playbook(BaseModel):
    key: str
    name: str
    summary: str


class SchemeOut(BaseModel):
    offense: str
    defense: str
    plan: GamePlanIO
    fit: dict[str, dict[str, float]]  # "offense"/"defense" -> playbook -> roster fit (z-score)
    coordinators: dict[str, CoordinatorBrief | None]  # "offense" (OC), "defense" (DC)
    catalog: dict[str, list[Playbook]]
    defaults: GamePlanIO  # the playbooks' own slider values (what a null slider plays at)


class SchemeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    offense: str | None = None
    defense: str | None = None
    plan: GamePlanIO | None = None  # only the sliders sent change; null resets one


class Coach(BaseModel):
    id: int
    first_name: str
    last_name: str
    role: str  # HC, OC, DC, STC, QB, RB, WR, TE, OL, DL, LB, DB, RC, SC
    role_name: str
    is_user: bool
    team: str | None
    play_calling: int
    development: int
    recruiting: int
    discipline: int
    skill: str  # the rating his role is about
    offense: str | None  # favourite playbooks
    defense: str | None
    age: int
    salary: int  # US cents a year
    contract_years: int


class StaffJob(BaseModel):
    role: str
    role_name: str
    coach: Coach | None  # null: an opening


class StaffOut(BaseModel):
    budget: int  # US cents a year, for the assistants
    payroll: int
    room: int
    coaches: list[StaffJob]


class CandidatesOut(BaseModel):
    role: str
    candidates: list[Coach]  # free agents, best first


class CoachEvent(BaseModel):
    season: int
    team: str | None
    role: str
    event: str  # coached, hired, fired, poached, replaced, left, retired
    note: str | None


class CoachOut(BaseModel):
    coach: Coach
    history: list[CoachEvent]


class StaffMove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    staff_id: int


class PracticeOption(BaseModel):
    key: str
    name: str
    oc: int
    dc: int
    st: int
    development: float
    injury: float
    recovery: float


class PracticeOut(BaseModel):
    focus: str
    options: list[PracticeOption]


class PracticeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    focus: str


def _managed(session: SessionType) -> None:
    """A career saved before M6 gets its staffs and depth chart first."""
    with session.write() as conn, _answers():
        ensure_management(conn, read_career(conn), _sim(session))


def _sim(session: SessionType) -> Simulator:
    return session.sim or default_sim()


def _off_chart(conn: Connection, meta: CareerMeta, user: TeamRow) -> set[int]:
    """An NFL club's players who can't be on its chart."""
    if meta.league != "nfl":
        return set()
    return set(conn.execute(select(nfl_slot.c.player_id)).scalars())


def _staff_view(conn: Connection, meta: CareerMeta, user: TeamRow) -> StaffOut:
    return StaffOut.model_validate(nfl_coaches.staff_view(conn, user.id) if meta.league == "nfl"
                                   else staff.team_staff(conn, user.id))


def _practice_view(conn: Connection, meta: CareerMeta, user: TeamRow) -> PracticeOut:
    return PracticeOut.model_validate(clubs.practice_view(conn, user.id) if meta.league == "nfl"
                                      else practice.practice_view(conn, user.id))


def _mine(conn: Connection) -> tuple[CareerMeta, TeamRow]:
    """The user's team, for changing it: refused while he's out of work."""
    require_job(conn)
    return _user(conn)


def _user(conn: Connection) -> tuple[CareerMeta, TeamRow]:
    meta = read_career(conn)
    return meta, load_teams_info(conn, meta.season).by_key[meta.team]


@router.get("/depth-chart")
def get_depth_chart(session: Session) -> DepthChartOut:
    """The user's depth chart."""
    _managed(session)
    with session.read() as conn, _answers():
        _, user = _user(conn)
        return DepthChartOut.model_validate(depth.depth_view(conn, user.id))


@router.put("/depth-chart")
def put_depth_chart(body: DepthChartIn, session: Session) -> DepthChartOut:
    """Change positions of the user's chart (422 lists what's wrong; out-of-position players are
    allowed and flagged)."""
    _managed(session)
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        flags = depth.validate(conn, user.id, body.chart, _off_chart(conn, meta, user))
        depth.write_depth(conn, user.id, body.chart)
        view = depth.depth_view(conn, user.id)
    return DepthChartOut.model_validate({**view, "flags": flags})


@router.post("/depth-chart/auto")
def auto_depth_chart(session: Session) -> DepthChartOut:
    """Reset the user's chart to the engine's own ordering."""
    _managed(session)
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        if meta.league == "nfl":
            clubs.fill_depth(conn, meta, _sim(session), user.id)
        else:
            depth.fill_depth(conn, _sim(session), user.key, season=meta.season)
        return DepthChartOut.model_validate(depth.depth_view(conn, user.id))


@router.get("/scheme")
def get_scheme(session: Session) -> SchemeOut:
    """The user's playbooks, game plan, roster fit and coordinators' favourites."""
    _managed(session)
    with session.read() as conn, _answers():
        meta, user = _user(conn)
        return SchemeOut.model_validate(scheme.read_scheme(conn, meta, user, _sim(session)))


@router.put("/scheme")
def put_scheme(body: SchemeIn, session: Session) -> SchemeOut:
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        plan = None if body.plan is None else body.plan.model_dump(exclude_unset=True)
        scheme.set_scheme(conn, user.id, offense=body.offense, defense=body.defense, plan=plan)
        return SchemeOut.model_validate(scheme.read_scheme(conn, meta, user, _sim(session)))


@router.get("/staff")
def get_staff(session: Session) -> StaffOut:
    """The user's staff, budget and room."""
    _managed(session)
    with session.read() as conn, _answers():
        return _staff_view(conn, *_user(conn))


@router.get("/staff/candidates")
def staff_candidates(role: str, session: Session) -> CandidatesOut:
    """Free agents for a role, best first."""
    _managed(session)
    with session.read() as conn, _answers():
        find = nfl_coaches.candidates if read_career(conn).league == "nfl" else staff.candidates
        return CandidatesOut(role=role, candidates=[Coach.model_validate(c)
                                                    for c in find(conn, role)])


@router.get("/staff/{staff_id}")
def get_coach(staff_id: int, session: Session) -> CoachOut:
    with session.read() as conn, _answers():
        row = conn.execute(select(staff_table).where(staff_table.c.id == staff_id)).first()
        if row is None:
            raise HTTPException(404, f"no coach {staff_id}")
        key = None if row.team_id is None else conn.execute(
            select(team_table.c.key).where(team_table.c.id == row.team_id)).scalar()
        return CoachOut(coach=Coach.model_validate(staff.coach_out(row, team_key=key)),
                        history=[CoachEvent.model_validate(e)
                                 for e in staff.history_of(conn, staff_id)])


@router.post("/staff/hire")
def hire_coach(body: StaffMove, session: Session) -> StaffOut:
    """Hire a free agent into the open job for his role (422: no opening, or over budget)."""
    _managed(session)
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        if meta.league == "nfl":
            nfl_coaches.hire(conn, meta, user.id, body.staff_id)
        else:
            staff.hire(conn, meta, body.staff_id, NewsDesk(conn, meta.season),
                       load_teams_info(conn, meta.season))
        return _staff_view(conn, meta, user)


@router.post("/staff/fire")
def fire_coach(body: StaffMove, session: Session) -> StaffOut:
    _managed(session)
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        if meta.league == "nfl":
            nfl_coaches.fire(conn, meta, user.id, body.staff_id)
        else:
            staff.fire(conn, meta, body.staff_id, NewsDesk(conn, meta.season),
                       load_teams_info(conn, meta.season))
        return _staff_view(conn, meta, user)


@router.get("/practice")
def get_practice(session: Session) -> PracticeOut:
    _managed(session)
    with session.read() as conn, _answers():
        return _practice_view(conn, *_user(conn))


@router.put("/practice")
def put_practice(body: PracticeIn, session: Session) -> PracticeOut:
    _managed(session)
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        if meta.league == "nfl":
            clubs.set_focus(conn, user.id, body.focus)
        else:
            practice.set_focus(conn, user.id, body.focus)
        return _practice_view(conn, meta, user)
