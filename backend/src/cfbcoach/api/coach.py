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
    projected_wins: float
    firing: bool  # whether he can be fired


class OfferOut(BaseModel):
    team: str
    school: str
    prestige: int
    salary: int
    years: int
    expires: str
    status: str


class CoachSeasonOut(BaseModel):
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


class CoachOut(BaseModel):
    name: str
    mode: Literal["classic", "coach"]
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
        if body.expected_wins is not None:
            conn.execute(update(finance).where(finance.c.season == meta.season,
                                               finance.c.team_id == teams.by_key[meta.team].id)
                         .values(expected_wins=body.expected_wins))
        return _view(conn)
