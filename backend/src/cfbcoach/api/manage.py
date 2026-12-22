"""Management extras' routes (docs/SEASON.md, "Saved game plans", "Program alumni", "A team's recent
moves"): the Playbook page's saved plans, the program's alumni and favourites, and a team's recent
moves. Thin: the work is in ``career.plans``, ``history.alumni`` and ``career.moves``. Every route
needs a loaded career (409 otherwise)."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from cfbcoach.api.career import SchemeOut, TeamBrief, _managed, _mine, _sim
from cfbcoach.api.routes import Session
from cfbcoach.career import plans, queries, scheme
from cfbcoach.career.meta import CareerError
from cfbcoach.career.moves import team_moves
from cfbcoach.history import alumni as alumni_
from cfbcoach.history.hooks import ready

router = APIRouter(prefix="/api")


@contextmanager
def _answers() -> Iterator[None]:
    try:
        yield
    except queries.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except CareerError as exc:
        raise HTTPException(422, str(exc)) from exc


# --- Saved game plans -----------------------------------------------------------------------------


class SavedPlan(BaseModel):
    id: int
    name: str
    offense: str  # playbook keys
    defense: str
    sliders: int  # sliders set away from the playbooks' own
    with_depth: bool  # saved with the depth chart
    saved: str  # the career's date


class SavedPlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    with_depth: bool = False


class LoadedPlan(BaseModel):
    scheme: SchemeOut
    kept: int  # players of a saved depth chart still on the team
    dropped: int  # those who have left since (the rest is filled automatically)


@router.get("/scheme/plans")
def get_plans(session: Session) -> list[SavedPlan]:
    with session.read() as conn:
        return [SavedPlan.model_validate(p) for p in plans.saved_plans(conn)]


@router.post("/scheme/plans")
def save_plan(body: SavedPlanIn, session: Session) -> list[SavedPlan]:
    """Save the playbooks and sliders (and the depth chart) under a name; a name in use is
    replaced. 422 for a bad name or once the list is full."""
    _managed(session)
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        plans.save_plan(conn, meta, user, body.name, body.with_depth)
        return [SavedPlan.model_validate(p) for p in plans.saved_plans(conn)]


@router.post("/scheme/plans/{plan_id}/load")
def load_plan(plan_id: int, session: Session) -> LoadedPlan:
    _managed(session)
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        depth = plans.load_plan(conn, meta, user, _sim(session), plan_id)
        return LoadedPlan(scheme=SchemeOut.model_validate(
            scheme.read_scheme(conn, meta, user, _sim(session))), **depth)


@router.delete("/scheme/plans/{plan_id}")
def delete_plan(plan_id: int, session: Session) -> list[SavedPlan]:
    with session.write() as conn:
        plans.delete_plan(conn, plan_id)
        return [SavedPlan.model_validate(p) for p in plans.saved_plans(conn)]


# --- Program alumni -------------------------------------------------------------------------------


class AlumnusRef(BaseModel):
    id: int
    name: str
    position: str


class DraftSpot(BaseModel):
    year: int
    round: int
    pick: int  # in the round
    overall: int


class WhereNow(BaseModel):
    status: Literal["roster", "transferred", "drafted", "declared", "graduated", "left",
                    "nfl"]
    text: str  # "Transferred to Texas"
    team: TeamBrief | None  # where he transferred to, or his NFL club


class Alumnus(BaseModel):
    player: AlumnusRef
    first_season: int
    last_season: int
    seasons: int
    games: int  # for the program
    line: str  # his career line for it, by position: "8,120 pass yds, 71 TD, 14 INT"
    production: float  # what the line is worth, in yards (the awards' measure; for sorting)
    honours: list[str]  # with the program, newest first: "Heisman Trophy 2027"
    awards: int  # national awards won
    all_america: int  # All-America teams made
    hall_of_fame: bool
    drafted: DraftSpot | None
    now: WhereNow
    great: bool  # a card at the top (history.yaml's alumni)
    favourite: bool  # starred


class AlumniOut(BaseModel):
    team: TeamBrief
    season: int
    alumni: list[Alumnus]  # newest last season first, then most games


class FavouriteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool


@router.get("/alumni")
def get_alumni(session: Session) -> AlumniOut:
    with session.write() as conn:
        ready(conn)
    with session.read() as conn, _answers():
        return AlumniOut.model_validate(alumni_.alumni(conn))


@router.put("/alumni/{player_id}/favourite")
def set_favourite(player_id: int, body: FavouriteIn, session: Session) -> AlumniOut:
    """Star or unstar one of the program's alumni (422 for anyone else)."""
    with session.write() as conn, _answers():
        ready(conn)
        alumni_.set_favourite(conn, player_id, body.on)
        return AlumniOut.model_validate(alumni_.alumni(conn))


# --- A team's recent moves ------------------------------------------------------------------------


class MovePerson(BaseModel):
    id: int | None  # a player's id (null: a recruit who hasn't enrolled)
    name: str
    position: str


class Move(BaseModel):
    date: str
    kind: Literal["transfer_in", "transfer_out", "signed", "declared", "coach"]
    text: str  # "Transferred in through the portal"
    player: MovePerson | None  # null: a coaching change
    recruit_id: int | None  # a signed recruit: his prospect page
    stars: int | None  # a signed recruit's (0: unrated)
    coach: str | None  # a coaching change's coach
    team: TeamBrief | None  # the other school: where he came from or went


class MovesOut(BaseModel):
    team: TeamBrief
    moves: list[Move]  # newest first


@router.get("/teams/{key}/moves")
def get_moves(key: str, session: Session) -> MovesOut:
    with session.write() as conn:
        ready(conn)
    with session.read() as conn, _answers():
        return MovesOut.model_validate(team_moves(conn, key))
