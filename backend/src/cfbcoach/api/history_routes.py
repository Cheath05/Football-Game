"""The honours' routes (docs/SEASON.md, "M9"): awards and All-Americans, the Heisman watch, the NFL
Draft, records and the Hall of Fame; and the projected playoff under the CFP rankings. Thin: the
work is in ``cfbcoach.history`` and ``cfbcoach.career.projection``. Every route needs a loaded
career (409 otherwise)."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from cfbcoach.api.career import CfpEntrant, CfpOut, ConferenceChampion, TeamBrief
from cfbcoach.api.routes import Session
from cfbcoach.career.projection import projection
from cfbcoach.history import views
from cfbcoach.history.hooks import ready

router = APIRouter(prefix="/api")


@contextmanager
def _answers() -> Iterator[None]:
    try:
        yield
    except views.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc


# --- Shapes ---------------------------------------------------------------------------------------


class PlayerRef(BaseModel):
    id: int
    name: str
    position: str


class CoachRef(BaseModel):
    id: int
    name: str
    role: str
    is_user: bool


class AwardEntry(BaseModel):
    rank: int
    player: PlayerRef | None
    coach: CoachRef | None
    team: TeamBrief | None
    line: str | None  # what he did: "4,120 pass yds, 38 TD, 6 INT"
    points: int | None  # the Heisman vote
    first_place: int | None
    finalist: bool


class AwardOut(BaseModel):
    key: str
    name: str
    about: str
    winner: AwardEntry | None
    finalists: list[AwardEntry]


class AllTeamPlayer(BaseModel):
    slot: str
    player: PlayerRef
    team: TeamBrief | None
    line: str | None


class AllTeam(BaseModel):
    team_no: int
    players: list[AllTeamPlayer]


class ConferenceHonours(BaseModel):
    conference: str
    name: str
    offense: AwardEntry | None
    defense: AwardEntry | None


class AllConference(BaseModel):
    conference: str
    name: str
    teams: list[AllTeam]


class AwardsOut(BaseModel):
    season: int
    seasons: list[int]  # seasons with awards, newest first
    heisman: list[AwardEntry]  # the vote's top ten
    awards: list[AwardOut]
    all_america: list[AllTeam]
    conferences: list[ConferenceHonours]
    all_conference: AllConference


class WatchPlayer(BaseModel):
    rank: int
    player: PlayerRef | None
    team: TeamBrief | None
    line: str | None
    reason: str | None  # his season, his team's rank and record: "... · #3 Oregon, 8-1"
    games: int | None


class WatchOut(BaseModel):
    season: int
    final: bool  # the vote is in: these are its top ten
    starts_after: int  # the watch shows once this many weeks are played
    awards_day: str  # when the season's national awards and All-Americans are given (ISO)
    heisman_day: str  # when the Heisman is presented: the watch closes with the vote
    weeks_played: int
    players: list[WatchPlayer]


class Pick(BaseModel):
    overall: int
    round: int
    round_pick: int
    player: PlayerRef
    team: TeamBrief | None  # his college
    position: str
    grade: float
    declared: bool  # an underclassman
    nfl_team: TeamBrief | None = None  # the club that took him (none before the NFL shared it)


class DraftRound(BaseModel):
    round: int
    picks: list[Pick]


class DraftYear(BaseModel):
    year: int
    count: int
    first_round: int
    picks: list[Pick]


class Prospect(BaseModel):
    rank: int
    player: PlayerRef
    team: TeamBrief | None
    grade: float
    declared: bool


class DraftClass(BaseModel):
    year: int
    entrants: int
    declared: int
    top: list[Prospect]


class DraftOut(BaseModel):
    year: int | None  # null: no draft yet
    years: list[int]
    rounds: list[DraftRound]
    team: TeamBrief  # whose picks and history
    mine: list[Pick]
    history: list[DraftYear]
    upcoming: DraftClass | None  # the coming draft's class, from the season's end to the draft


class RecordEntry(BaseModel):
    rank: int
    value: float
    player: PlayerRef
    team: TeamBrief | None
    season: int
    game_id: int | None
    date: str | None


class RecordStat(BaseModel):
    stat: str
    label: str
    entries: list[RecordEntry]


class RecordKind(BaseModel):
    kind: Literal["game", "season", "career"]
    label: str
    stats: list[RecordStat]


class RecordsOut(BaseModel):
    scope: Literal["fbs", "program"]
    team: TeamBrief | None
    since: int  # the career's first season
    kinds: list[RecordKind]


class Inductee(BaseModel):
    year: int
    kind: Literal["player", "coach"]
    id: int | None
    name: str
    position: str | None
    team: TeamBrief | None
    summary: str
    score: float


class YourCoach(BaseModel):
    name: str
    score: float
    bar: float
    summary: str
    inducted: bool


class HallOut(BaseModel):
    players: list[Inductee]
    coaches: list[Inductee]
    your_coach: YourCoach | None
    bar: float


# --- Routes ---------------------------------------------------------------------------------------


@router.get("/awards")
def get_awards(session: Session, season: int | None = None,
               conference: str | None = None) -> AwardsOut:
    """A season's awards (default: the latest with any), its All-Americans and one conference's
    honours (default: the user's)."""
    with session.write() as conn:
        ready(conn)
    with session.read() as conn, _answers():
        return AwardsOut.model_validate(views.awards(conn, season, conference))


@router.get("/awards/watch")
def get_watch(session: Session) -> WatchOut:
    with session.write() as conn:
        ready(conn)
    with session.read() as conn:
        return WatchOut.model_validate(views.watch(conn))


@router.get("/draft")
def get_draft(session: Session, year: int | None = None, team: str | None = None) -> DraftOut:
    """A draft (default: the latest), a school's picks in it and its draft history (default: the
    user's), and the coming class once the season is over."""
    with session.write() as conn:
        ready(conn)
    with session.read() as conn, _answers():
        return DraftOut.model_validate(views.draft(conn, year, team))


@router.get("/records")
def get_records(session: Session, scope: Literal["fbs", "program"] = "program",
                team: str | None = None) -> RecordsOut:
    with session.write() as conn:
        ready(conn)
    with session.read() as conn, _answers():
        return RecordsOut.model_validate(views.records(conn, scope, team))


@router.get("/hall-of-fame")
def get_hall(session: Session) -> HallOut:
    with session.write() as conn:
        ready(conn)
    with session.read() as conn:
        return HallOut.model_validate(views.hall(conn))


# --- The projected playoff (Rankings → CFP) -------------------------------------------------------


class ProjectedEntrant(CfpEntrant):
    champion_of: str | None  # the conference whose automatic bid it takes, as its leader today


class ProjectedCfp(CfpOut):
    field: list[ProjectedEntrant]  # type: ignore[assignment]


class CfpProjectionOut(BaseModel):
    season: int
    selected: bool  # the real field is chosen: see the Postseason page instead
    week: int | None  # the committee ranking it comes from
    cfp: ProjectedCfp | None  # null before the committee's first ranking (or once selected)
    champions: list[ConferenceChampion]  # the FBS conferences' leaders today


@router.get("/cfp-projection")
def cfp_projection(session: Session) -> CfpProjectionOut:
    """The playoff as it would be if the season ended today."""
    with session.read() as conn:
        return CfpProjectionOut.model_validate(projection(conn))
