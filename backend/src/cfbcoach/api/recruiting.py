"""Recruiting's routes (docs/SEASON.md, "M7"): the overview, the board, the prospect list and a
prospect's page, the weekly actions (board, contact plan, offers, visits, scouting, the
assistant), a team's class and the national class rankings. Thin: the work is in
``cfbcoach.recruiting``. Every route needs a loaded career (409 otherwise)."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from cfbcoach.api.career import TeamBrief, college_only
from cfbcoach.api.routes import Session
from cfbcoach.career import queries as career_queries
from cfbcoach.career.meta import CareerError
from cfbcoach.recruiting import actions, queries

router = APIRouter()
open_to_all = APIRouter(prefix="/api/recruiting")
# The user's own recruiting: a college coach's. The classes and their rankings are for anyone.
mine = APIRouter(prefix="/api/recruiting", dependencies=[Depends(college_only)])


@contextmanager
def _answers() -> Iterator[None]:
    try:
        yield
    except career_queries.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except CareerError as exc:
        raise HTTPException(422, str(exc)) from exc


# --- Shapes (docs/SEASON.md, "M7") --------------------------------------------------------------


class ProspectBrief(BaseModel):
    id: int
    key: str
    name: str
    position: str
    stars: int  # 0: unrated
    rating: float | None  # the 247-style composite
    national_rank: int
    position_rank: int
    state_rank: int
    home_town: str
    home_state: str
    height_in: int
    weight_lb: int
    status: Literal["open", "committed", "signed", "enrolled", "gone"]
    team: TeamBrief | None  # committed or signed to
    matters: list[str]  # what matters most to him, in order


class Chance(BaseModel):
    """The user's chances with him (recruiting/chances.py)."""
    label: Literal["good", "reach", "long_shot", "out_of_reach"]
    expects: int  # the prestige a prospect of his rank hopes for
    prestige: int  # the user's program's
    miles: int  # from his home state to the campus
    standing: int | None  # where the user stands with him (1: keenest); null: not recruiting him


class Scouted(BaseModel):
    knowledge: float  # 0-1
    overall: list[int]  # [low, high]
    potential: list[int]
    dev_trait: str | None  # once well scouted


class Span(BaseModel):
    start: str
    end: str


class Hours(BaseModel):
    budget: float
    planned: float


class Contact(BaseModel):
    call_hours: float  # each, from the week's hours
    text_hours: float
    visit_hours: float
    max_calls: int  # a prospect a week
    max_texts: int


class Results(BaseModel):
    big_win: float
    win: float
    loss: float
    big_loss: float


class Rules(BaseModel):
    """The numbers the page's help quotes (recruiting.yaml)."""
    hours_base: float  # a week, before the staff
    staff: float  # the staff's multiplier on hours and effect
    call_points: float
    text_points: float
    visit_points: float
    visits_per_recruit: int
    decay: float  # interest lost a week without contact
    offer_boost: float
    offer_weekly: float
    official_boost: float
    official_min_interest: float
    unofficial_boost: float
    unofficial_per_week: int
    big_margin: int
    results: Results
    commit_min: float
    margin: float
    flip_margin: float
    interest_weight: float
    appeal_weight: float
    scouting_contact: float


class Scouting(BaseModel):
    left: int
    cost: int


class Count(BaseModel):
    count: int
    max: int


class OfferCount(BaseModel):
    open: int
    max: int


class ClassLine(BaseModel):
    commits: int
    signed: int
    cap: int
    rank: int | None
    points: float


class HomeGame(BaseModel):
    game_id: int
    date: str
    opponent: TeamBrief


class RecruitingOut(BaseModel):
    class_year: int
    date: str
    next_step: str | None
    early_signing: Span
    signing_day: str
    period: Literal["open", "early-signing", "early-signed", "closed"]
    auto: bool
    hours: Hours
    contact: Contact
    scouting: Scouting
    rules: Rules
    offers: OfferCount
    board: Count
    class_: ClassLine = Field(alias="class")
    needs: dict[str, int]  # high-school places still wanted, by position (the roster plan's)
    portal_needs: dict[str, int]  # starting places the roster plan fills from the portal
    home_games: list[HomeGame]


class Plan(BaseModel):
    calls: int
    texts: int
    coach_visit: bool


class VisitLine(BaseModel):
    kind: str
    date: str
    status: str


class School(BaseModel):
    team: TeamBrief
    interest: float
    offered: bool


class BoardRow(BaseModel):
    prospect: ProspectBrief
    interest: float
    standing: int  # 1: the school he's keenest on
    chance: Chance | None
    offered: bool
    knowledge: float
    scouted: Scouted
    appeal: float
    plan: Plan
    coach_visits_left: int
    last_points: float
    visit: VisitLine | None
    top_schools: list[School]


class BoardOut(BaseModel):
    class_year: int
    rows: list[BoardRow]


class ProspectRow(ProspectBrief):
    interest: float | None
    on_board: bool
    offered: bool
    scouted: Scouted
    chance: Chance | None  # null once his recruitment is over


class ProspectsOut(BaseModel):
    class_year: int
    total: int
    rows: list[ProspectRow]


class OfferLine(BaseModel):
    team: TeamBrief
    status: str
    made_on: str


class TeamVisit(BaseModel):
    team: TeamBrief
    kind: str
    date: str
    status: str


class Event(BaseModel):
    date: str
    kind: str
    team: TeamBrief | None


class ProspectOut(ProspectBrief):
    class_year: int
    scouted: Scouted
    interest: float | None
    on_board: bool
    offered: bool  # an open offer from the user
    plan: Plan | None
    appeal: float | None
    factors: dict[str, float] | None
    fit: int | None
    top_schools: list[School]
    offers: list[OfferLine]
    visits: list[TeamVisit]
    timeline: list[Event]
    chance: Chance | None  # this class only, while he's open or committed


class ClassOut(BaseModel):
    class_year: int
    team: TeamBrief
    rank: int | None
    points: float
    stars: dict[str, int]
    positions: dict[str, int]
    recruits: list[ProspectBrief]


class ClassRanking(BaseModel):
    rank: int
    team: TeamBrief
    commits: int
    signed: int
    five: int
    four: int
    three: int
    average: float | None
    points: float


class ClassRankingsOut(BaseModel):
    class_year: int
    rows: list[ClassRanking]


class Suggestion(BaseModel):
    prospect: ProspectBrief
    need: int
    appeal: float
    fit: int | None
    reasons: list[str]


class AssistantOut(BaseModel):
    auto: bool
    suggestions: list[Suggestion]


class BoardIn(BaseModel):
    recruit_id: int
    on: bool = True


class PlanIn(BaseModel):
    recruit_id: int
    calls: int = Field(ge=0)
    texts: int = Field(ge=0)
    coach_visit: bool = False


class OfferIn(BaseModel):
    recruit_id: int


class VisitIn(BaseModel):
    recruit_id: int
    kind: Literal["official", "unofficial"]
    game_id: int | None = None


class ScoutIn(BaseModel):
    recruit_id: int


class ScoutOut(BaseModel):
    knowledge: float


class AssistantIn(BaseModel):
    auto: bool


# --- Routes -------------------------------------------------------------------------------------


@mine.get("")
def overview(session: Session) -> RecruitingOut:
    with session.write() as conn, _answers():  # starts the season's recruiting if need be
        queries.ensure(conn)
        return RecruitingOut.model_validate(queries.overview(conn))


@mine.get("/board")
def board(session: Session) -> BoardOut:
    with session.write() as conn, _answers():
        queries.ensure(conn)
        return BoardOut.model_validate(queries.user_board(conn))


@mine.get("/prospects")
def prospects(session: Session, position: str | None = None, stars: int | None = None,
              state: str | None = None, min_interest: float | None = None,
              status: str | None = None, sort: Literal["rank", "interest"] = "rank",
              limit: int = 50, offset: int = 0, realistic: bool = False) -> ProspectsOut:
    with session.write() as conn, _answers():
        queries.ensure(conn)
        return ProspectsOut.model_validate(queries.prospects(
            conn, position=position, stars=stars, state=state, min_interest=min_interest,
            status=status, sort=sort, limit=limit, offset=offset, realistic=realistic))


@mine.get("/prospects/{recruit_id}")
def prospect(recruit_id: int, session: Session) -> ProspectOut:
    with session.write() as conn, _answers():
        queries.ensure(conn)
        return ProspectOut.model_validate(queries.prospect(conn, recruit_id))


@open_to_all.get("/class")
def team_class(session: Session, team: str | None = None,
               class_year: int | None = None) -> ClassOut:
    with session.read() as conn, _answers():
        return ClassOut.model_validate(queries.team_class(conn, team, class_year))


@open_to_all.get("/rankings")
def class_rankings(session: Session, class_year: int | None = None) -> ClassRankingsOut:
    with session.read() as conn, _answers():
        return ClassRankingsOut.model_validate(queries.rankings(conn, class_year))


@mine.get("/assistant")
def assistant(session: Session) -> AssistantOut:
    with session.write() as conn, _answers():
        queries.ensure(conn)
        return AssistantOut.model_validate(queries.assistant(conn))


@mine.put("/assistant")
def set_assistant(body: AssistantIn, session: Session) -> AssistantOut:
    with session.write() as conn, _answers():
        actions.set_auto(conn, body.auto)
        return AssistantOut.model_validate(queries.assistant(conn))


@mine.post("/board")
def set_board(body: BoardIn, session: Session) -> BoardOut:
    with session.write() as conn, _answers():
        actions.set_board(conn, body.recruit_id, body.on)
        return BoardOut.model_validate(queries.user_board(conn))


@mine.post("/plan")
def set_plan(body: PlanIn, session: Session) -> BoardOut:
    with session.write() as conn, _answers():
        actions.set_plan(conn, body.recruit_id, body.calls, body.texts, body.coach_visit)
        return BoardOut.model_validate(queries.user_board(conn))


@mine.post("/plan/top")
def plan_top(session: Session) -> BoardOut:
    """Contact top targets: the week's hours spent on the board's best chances (every plan is
    replaced)."""
    with session.write() as conn, _answers():
        actions.plan_top(conn)
        return BoardOut.model_validate(queries.user_board(conn))


@mine.post("/offers")
def offer(body: OfferIn, session: Session) -> ProspectOut:
    with session.write() as conn, _answers():
        actions.offer(conn, body.recruit_id)
        return ProspectOut.model_validate(queries.prospect(conn, body.recruit_id))


@mine.delete("/offers/{recruit_id}")
def pull_offer(recruit_id: int, session: Session) -> ProspectOut:
    with session.write() as conn, _answers():
        actions.pull_offer(conn, recruit_id)
        return ProspectOut.model_validate(queries.prospect(conn, recruit_id))


@mine.post("/visits")
def visit(body: VisitIn, session: Session) -> ProspectOut:
    with session.write() as conn, _answers():
        actions.schedule_visit(conn, body.recruit_id, body.kind, body.game_id)
        return ProspectOut.model_validate(queries.prospect(conn, body.recruit_id))


@mine.post("/scout")
def scout(body: ScoutIn, session: Session) -> ScoutOut:
    with session.write() as conn, _answers():
        return ScoutOut(knowledge=actions.scout(conn, body.recruit_id))


router.include_router(open_to_all)
router.include_router(mine)
