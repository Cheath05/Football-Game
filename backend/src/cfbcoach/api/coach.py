"""The coach career's routes (docs/SEASON.md, "M9 coach career"): the user's coach (reputation,
contract, hot seat, history), his job offers (accept or decline) and retiring once out of work.

``POST /api/coach/test`` exists only when the server runs with ``CFBCOACH_TEST_HOOKS=1`` (the
throwaway e2e server): it sets the athletic director's expected wins and the coach's
reputation, so a browser check can get the user fired or offered a job.
"""

import os
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import update

from cfbcoach.api.career import _answers, _sim
from cfbcoach.api.routes import Session
from cfbcoach.career import coach
from cfbcoach.career.meta import read_career
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import load_teams_info
from cfbcoach.persistence.schema import finance

router = APIRouter(prefix="/api")
TEST_HOOKS = "CFBCOACH_TEST_HOOKS"


class ContractOut(BaseModel):
    years: int
    salary: int  # US cents a year
    buyout: int  # what the school would pay to fire him now


class HotSeatOut(BaseModel):
    value: int  # 0-100
    label: str  # Secure, Warm, Hot, On the brink
    expected_wins: float  # the athletic director's
    goal: str | None
    wins: int
    losses: int
    ties: int = 0
    projected_wins: float
    firing: bool  # whether he can be fired
    goals_heat: float = 0.0  # the AD's goals this season: + hotter, - cooler
    last_goals_heat: float = 0.0  # last season's goals at this school


class OfferOut(BaseModel):
    league: Literal["ncaa", "nfl"] = "ncaa"
    team: str
    school: str
    prestige: int  # an NFL club's: its roster's standing in the league, 0-100
    salary: int
    years: int
    expires: str
    status: str


class GoalResultOut(BaseModel):
    kind: str
    text: str
    met: bool
    progress: str


class CoachSeasonOut(BaseModel):
    league: Literal["ncaa", "nfl"] = "ncaa"
    season: int
    team: str
    school: str
    wins: int
    losses: int
    conf_wins: int
    conf_losses: int
    expected_wins: float | None
    conference_champion: bool
    bowl: str | None
    bowl_result: str | None
    cfp_seed: int | None
    cfp_result: str | None
    ap_rank: int | None
    reputation: float
    outcome: Literal["coached", "fired", "left"]
    note: str | None
    goals: list[GoalResultOut]  # the AD's (or owner's) that season, and which were met
    # In the NFL: ``conf_wins`` and ``conf_losses`` are the division's, ``conference_champion``
    # the AFC's or NFC's.
    ties: int = 0
    division_champion: bool = False
    playoff_seed: int | None = None
    playoff_wins: int = 0
    playoff_result: str | None = None  # "Lost in the Divisional Round"
    champion: bool = False  # the Super Bowl


class LeagueRecordOut(BaseModel):
    league: Literal["ncaa", "nfl"]
    name: str  # "College", "NFL"
    seasons: int
    wins: int
    losses: int
    ties: int
    titles: int  # national titles, or Super Bowls
    teams: list[str]


class SummaryOut(BaseModel):
    seasons: int
    wins: int
    losses: int
    conference_titles: int
    bowls: int
    bowl_wins: int
    playoffs: int
    national_titles: int
    schools: list[str]
    fired: int
    ties: int = 0
    super_bowls: int = 0
    division_titles: int = 0
    nfl_playoffs: int = 0
    nfl_playoff_wins: int = 0
    leagues: list[LeagueRecordOut] = []  # by league, once he has coached in the NFL


class GoalOut(BaseModel):
    kind: str  # wins, playoff, bowl, conference_title, conference_top, rival, recruiting
    text: str  # "Win 8 games"
    status: Literal["met", "missed", "on_track", "behind", "open", "not_started", "in_progress"]
    progress: str  # "6 of 8 wins, 3 games left"


class LastGoalsOut(BaseModel):
    season: int
    met: int
    total: int
    heat: float  # on this season's hot seat


class GoalEffectsOut(BaseModel):
    heat_per_missed: float
    heat_per_met: float
    heat_cap: float
    reputation_per_met: float
    reputation_per_missed: float


class GoalsOut(BaseModel):
    season: int
    school: str
    starts_next_season: bool  # hired for next season: his goals come then
    goals: list[GoalOut]
    heat: float  # what they do to the hot seat now: + hotter, - cooler
    last: LastGoalsOut | None  # last season's verdict at this school
    effects: GoalEffectsOut


class CoachOut(BaseModel):
    name: str
    mode: Literal["classic", "coach"]
    league: Literal["ncaa", "nfl"] = "ncaa"  # where he coaches (or coached last)
    status: Literal["employed", "unemployed", "retired"]
    team: str | None  # his school, while employed
    school: str | None
    reputation: float
    contract: ContractOut | None
    hot_seat: HotSeatOut | None
    firing: bool  # whether the AD can fire him (coach mode, or classic with the setting)
    offers: list[OfferOut]  # open ones
    history: list[CoachSeasonOut]  # newest first
    summary: SummaryOut
    goals: GoalsOut | None  # the athletic director's goals, while he has a job


class TestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_wins: float | None = Field(None, ge=0, le=40)  # past any record: fired for sure
    reputation: float | None = Field(None, ge=0, le=100)


def _view(conn: Any) -> CoachOut:
    meta = read_career(conn)
    return CoachOut.model_validate(coach.coach_view(conn, meta,
                                                    load_teams_info(conn, meta.season)))


@router.get("/coach")
def get_coach(session: Session) -> CoachOut:
    with session.write() as conn, _answers():
        return _view(conn)


@router.post("/coach/offers/{team}/accept")
def accept_offer(team: str, session: Session) -> CoachOut:
    """Take the job: the career moves to that school."""
    with session.write() as conn, _answers():
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        coach.accept(conn, meta, teams, team, NewsDesk(conn, meta.season), _sim(session))
        return _view(conn)


@router.post("/coach/offers/{team}/decline")
def decline_offer(team: str, session: Session) -> CoachOut:
    with session.write() as conn, _answers():
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        coach.decline(conn, meta, teams, team, NewsDesk(conn, meta.season), _sim(session))
        return _view(conn)


@router.post("/coach/retire")
def retire(session: Session) -> CoachOut:
    """End the career (only while out of work): the summary stays on the Coach page."""
    with session.write() as conn, _answers():
        meta = read_career(conn)
        coach.retire(conn, meta, load_teams_info(conn, meta.season))
        return _view(conn)


@router.post("/coach/test")
def test_hook(body: TestIn, session: Session) -> CoachOut:
    if os.environ.get(TEST_HOOKS) != "1":
        raise HTTPException(404, "Not Found")
    with session.write() as conn, _answers():
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        state = coach.ensure_coach(conn, meta, teams)
        if body.reputation is not None:
            state.reputation = body.reputation
            coach.write_coach(conn, state)
        if body.expected_wins is not None and meta.league == "nfl":
            from cfbcoach.nfl import job

            job.write_season(conn, job.read_season(conn, meta.season).model_copy(
                update={"expected": body.expected_wins}))
        elif body.expected_wins is not None:
            conn.execute(update(finance).where(finance.c.season == meta.season,
                                               finance.c.team_id == teams.by_key[meta.team].id)
                         .values(expected_wins=body.expected_wins))
        return _view(conn)
