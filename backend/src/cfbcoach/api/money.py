"""The portal and money routes (docs/SEASON.md, "M8"): the transfer portal (entrants, the user's
at-risk players, retention and transfer offers, the window), the revenue-share split, and the
program's finances (budget, ledger, facilities and upgrades). Thin: the work is in
``cfbcoach.career.portal`` and ``cfbcoach.money``. Every route needs a loaded career (409)."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, select

from cfbcoach.api.career import _answers, _mine, _user, college_only
from cfbcoach.api.routes import Session
from cfbcoach.api.session import CareerSession
from cfbcoach.career import portal
from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.new import ensure_money
from cfbcoach.career.teams import load_teams_info
from cfbcoach.money import finance, pay
from cfbcoach.persistence.schema import player, player_pay, portal_offer

router = APIRouter(prefix="/api", dependencies=[Depends(college_only)])


# --- Shapes -------------------------------------------------------------------------------------


class PortalWindow(BaseModel):
    season: int  # the season just played
    opens: str
    closes: str
    state: Literal["before", "open", "deciding", "closed"]
    entrants: int
    undecided: int
    rounds: list[str]  # the dates AI programs bid and players decide


class MyOffer(BaseModel):
    revenue_share: int  # next season's, US cents
    nil: int
    role: str | None
    status: str  # open, accepted, declined


class Entrant(BaseModel):
    id: int
    first_name: str
    last_name: str
    position: str
    overall: int
    seasons_left: int
    home_state: str | None
    from_: str = Field(alias="from")
    reason: str
    status: Literal["open", "committed", "signed", "unsigned"]
    to: str | None
    decides: str
    offers: int
    worth: int  # US cents a year
    my_offer: MyOffer | None

    model_config = ConfigDict(populate_by_name=True)


class PortalOut(BaseModel):
    window: PortalWindow
    entrants: list[Entrant]


class RetentionOut(BaseModel):
    revenue_share: int
    nil: int
    role: str | None


class AtRiskPlayer(BaseModel):
    id: int
    first_name: str
    last_name: str
    position: str
    overall: int
    chance: float  # of entering the portal
    reason: str
    worth: int
    revenue_share: int  # this season's
    retention: RetentionOut | None


class AtRiskOut(BaseModel):
    window: PortalWindow
    players: list[AtRiskPlayer]


class OfferIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    player_id: int
    revenue_share: int = Field(0, ge=0)  # next season's, US cents
    nil: int = Field(0, ge=0)  # from the collective
    role: Literal["starter", "rotation"] | None = None


class OfferLine(BaseModel):
    player_id: int
    first_name: str
    last_name: str
    position: str
    overall: int
    kind: Literal["transfer", "retention"]
    revenue_share: int
    nil: int
    role: str | None
    date: str
    status: str


class OffersOut(BaseModel):
    offers: list[OfferLine]
    next_season_cap: int
    nil_available: int


class PaidPlayer(BaseModel):
    id: int
    first_name: str
    last_name: str
    position: str
    overall: int
    worth: int
    revenue_share: int
    nil: int
    role: str | None
    source: str | None  # auto, user, retention, portal
    underpaid: bool


class RevenueShareOut(BaseModel):
    season: int
    cap: int
    total: int
    room: int
    editable: bool  # in the preseason only
    players: list[PaidPlayer]


class RevenueShareIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amounts: dict[int, int]  # player id -> US cents a year (0 removes)


class LedgerKind(BaseModel):
    kind: str
    amount: int


class Facility(BaseModel):
    kind: str
    name: str
    level: int
    upgrading_to: int | None
    ready: str | None
    upgrade_cost: int | None
    months: int
    upkeep: int  # a year, at this level
    helps: list[str]  # what it does for the program, in the game's numbers
    next_level: list[str]  # what the next level adds


class FinanceRules(BaseModel):
    """The numbers the page's explanations quote (money.yaml)."""
    cap: int
    facilities_weight_top: float  # facilities' share of a recruit's choice when they matter most
    facilities_weight: float  # ...and when they don't matter to him
    underpaid: float
    morale_per_week: float
    stars: int
    portal_underpaid: float
    retention_money: float
    retention_role: float
    operations: float
    upkeep_per_level: int
    deficit_cover: float
    cfp_per_round: int
    bowl: int
    ai_upgrade_reserve: float
    nil_regression: float


class FinancesOut(BaseModel):
    season: int
    budget: int  # the athletic director's: what the program may spend
    expected_wins: float
    goal: str
    nil_collective: int
    nil_spent: int
    revenue: int
    costs: int
    net: int
    budget_left: int
    reserves: int
    by_kind: list[LedgerKind]
    facilities: list[Facility]
    rules: FinanceRules


class LedgerEntry(BaseModel):
    date: str
    kind: str
    amount: int
    note: str | None


class LedgerOut(BaseModel):
    season: int
    entries: list[LedgerEntry]
    total: int


# --- Routes -------------------------------------------------------------------------------------


def _ready(session: CareerSession) -> None:
    """A career saved before M8 gets its money first."""
    with session.write() as conn, _answers():
        ensure_money(conn, read_career(conn))


@router.get("/portal")
def get_portal(session: Session, position: str | None = None,
               status: Literal["open", "committed", "signed", "unsigned"] | None = None,
               min_overall: int | None = None) -> PortalOut:
    """The window and its entrants, best first (filters: position, status, min_overall)."""
    with session.read() as conn, _answers():
        meta, _ = _user(conn)
        teams = load_teams_info(conn, meta.season)
        return PortalOut.model_validate(portal.portal_view(
            conn, meta, teams, date.fromisoformat(meta.game_date), position=position,
            status=status, min_overall=min_overall))


@router.get("/portal/at-risk")
def get_at_risk(session: Session) -> AtRiskOut:
    """The user's players likely to enter the portal, most likely first."""
    _ready(session)
    with session.read() as conn, _answers():
        meta, _ = _user(conn)
        teams = load_teams_info(conn, meta.season)
        today = date.fromisoformat(meta.game_date)
        return AtRiskOut.model_validate({"window": portal.window_state(conn, meta, today),
                                         "players": portal.at_risk(conn, meta, teams)})


@router.get("/portal/offers")
def get_offers(session: Session) -> OffersOut:
    _ready(session)
    with session.read() as conn, _answers():
        return OffersOut.model_validate(_offers(conn))


@router.post("/portal/retain")
def retain(body: OfferIn, session: Session) -> OffersOut:
    """A retention offer to one of the user's players (before the window opens)."""
    _ready(session)
    with session.write() as conn, _answers():
        meta, _ = _mine(conn)
        teams = load_teams_info(conn, meta.season)
        portal.retain(conn, meta, teams, body.player_id, revenue_share=body.revenue_share,
                      nil=body.nil, role=body.role, today=date.fromisoformat(meta.game_date))
        return OffersOut.model_validate(_offers(conn))


@router.post("/portal/offers")
def make_offer(body: OfferIn, session: Session) -> OffersOut:
    """An offer to an undecided entrant (replaces the user's earlier one)."""
    _ready(session)
    with session.write() as conn, _answers():
        meta, _ = _mine(conn)
        teams = load_teams_info(conn, meta.season)
        portal.offer(conn, meta, teams, body.player_id, revenue_share=body.revenue_share,
                     nil=body.nil, role=body.role, today=date.fromisoformat(meta.game_date))
        return OffersOut.model_validate(_offers(conn))


@router.delete("/portal/offers/{player_id}")
def withdraw_offer(player_id: int, session: Session) -> OffersOut:
    with session.write() as conn, _answers():
        meta, _ = _mine(conn)
        portal.withdraw(conn, meta, load_teams_info(conn, meta.season), player_id)
        return OffersOut.model_validate(_offers(conn))


@router.get("/revenue-share")
def get_revenue_share(session: Session) -> RevenueShareOut:
    """This season's split of the revenue share across the user's roster."""
    _ready(session)
    with session.read() as conn, _answers():
        meta, user = _user(conn)
        return RevenueShareOut.model_validate(pay.allocation_view(
            conn, meta.season, user.id, editable=meta.phase == "preseason"))


@router.put("/revenue-share")
def put_revenue_share(body: RevenueShareIn, session: Session) -> RevenueShareOut:
    """Change players' revenue share (preseason only; 422 over the cap)."""
    _ready(session)
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        if meta.phase != "preseason":
            raise CareerError("the revenue share is set before the season")
        pay.set_allocation(conn, meta.season, user.id, body.amounts)
        return RevenueShareOut.model_validate(pay.allocation_view(
            conn, meta.season, user.id, editable=True))


@router.post("/revenue-share/auto")
def auto_revenue_share(session: Session) -> RevenueShareOut:
    """Back to the automatic split (promised pay is kept). Preseason only."""
    _ready(session)
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        if meta.phase != "preseason":
            raise CareerError("the revenue share is set before the season")
        conn.execute(player_pay.delete().where(player_pay.c.season == meta.season,
                                               player_pay.c.team_id == user.id,
                                               player_pay.c.source == "user"))
        pay.auto_allocate(conn, meta.season, [user.id])
        return RevenueShareOut.model_validate(pay.allocation_view(
            conn, meta.season, user.id, editable=True))


@router.get("/finances")
def get_finances(session: Session, season: int | None = None) -> FinancesOut:
    """The program's budget, the season's revenue and costs, reserves, the NIL collective and
    facilities."""
    _ready(session)
    with session.read() as conn, _answers():
        meta, user = _user(conn)
        return FinancesOut.model_validate(finance.finances_view(conn, season or meta.season,
                                                                user.id))


@router.get("/finances/ledger")
def get_ledger(session: Session, season: int | None = None) -> LedgerOut:
    _ready(session)
    with session.read() as conn, _answers():
        meta, user = _user(conn)
        year = season or meta.season
        entries = finance.ledger_view(conn, year, user.id)
        return LedgerOut(season=year, entries=[LedgerEntry.model_validate(e) for e in entries],
                         total=sum(e["amount"] for e in entries))


@router.post("/finances/facilities/{kind}/upgrade")
def upgrade_facility(kind: str, session: Session) -> FinancesOut:
    """Start a facility's next level, paid from reserves (422: already upgrading, at 10, or too
    dear)."""
    _ready(session)
    with session.write() as conn, _answers():
        meta, user = _mine(conn)
        finance.upgrade(conn, user.id, kind, season=meta.season,
                        today=date.fromisoformat(meta.game_date))
        return FinancesOut.model_validate(finance.finances_view(conn, meta.season, user.id))


def _offers(conn: Connection) -> dict[str, object]:
    meta, user = _mine(conn)
    rows = conn.execute(
        select(portal_offer, player.c.first_name, player.c.last_name, player.c.position,
               player.c.overall)
        .join(player, player.c.id == portal_offer.c.player_id)
        .where(portal_offer.c.season == meta.season, portal_offer.c.team_id == user.id)
        .order_by(portal_offer.c.date, portal_offer.c.player_id)).all()
    return {"offers": [{"player_id": r.player_id, "first_name": r.first_name,
                        "last_name": r.last_name, "position": r.position,
                        "overall": int(r.overall), "kind": r.kind,
                        "revenue_share": int(r.revenue_share), "nil": int(r.nil),
                        "role": r.role, "date": r.date, "status": r.status} for r in rows],
            "next_season_cap": pay.cap(meta.season + 1),
            "nil_available": finance.nil_available(conn, user.id, meta.season)}


# --- The roster plan and the portal assistant ---------------------------------------------------


class PlanReturner(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    first_name: str
    last_name: str
    overall: int
    potential: int
    class_label: str  # next season's
    seasons_left: int  # of eligibility, from next season
    draft: float  # chance he declares for the NFL Draft (1: he has)
    portal: float  # chance he enters the portal (1: he has)
    leave: float  # either
    reason: str | None  # the likelier way out
    counted: bool  # the plan counts on him (under money.yaml's plan.leaving)
    starter: bool  # a starter next season


class PlanTransfer(BaseModel):
    id: int
    first_name: str
    last_name: str
    overall: int
    starter: bool = False


class PlanCommit(BaseModel):
    id: int
    name: str
    stars: int
    signed: bool


class PlanPosition(BaseModel):
    position: str
    ideal: int  # the ideal depth
    starters: int  # starting places
    level: float | None  # the FBS starters' average overall at the position
    returning: list[PlanReturner]
    transfers: list[PlanTransfer]  # committed to the team
    commits: list[PlanCommit]  # the class
    counted: int  # returners counted on, and transfers
    projected: int  # ... and the class
    need: int  # places short of the ideal depth
    from_portal: int  # starting places nobody counted on can fill
    from_high_school: int


class RosterPlanOut(BaseModel):
    season: int
    next_season: int
    positions: list[PlanPosition]
    need: int
    from_portal: int
    from_high_school: int
    leaving: int  # returners not counted on


class AssistantPlayer(BaseModel):
    id: int
    first_name: str
    last_name: str
    position: str
    overall: int
    seasons_left: int
    chance: float  # of entering the portal
    reason: str


class KeepAdvice(AssistantPlayer):
    revenue_share: int
    nil: int
    role: str | None
    worth: int
    offered: bool  # a retention offer is made


class TargetAdvice(BaseModel):
    id: int
    first_name: str
    last_name: str
    position: str
    overall: int
    worth: int
    decides: str
    revenue_share: int
    nil: int
    role: str
    reason: str
    offered: bool


class NeedSplit(BaseModel):
    portal: int
    high_school: int


class PortalAssistantOut(BaseModel):
    auto: bool  # on, it acts: retention offers as the window opens, offers at each round
    window: Literal["before", "open", "deciding", "closed"]
    retention_budget: int
    retention_used: int
    keep: list[KeepAdvice]  # before the window
    let_go: list[AssistantPlayer]  # before the window
    targets: list[TargetAdvice]  # while it's open
    needs: dict[str, NeedSplit]


class AutoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auto: bool


@router.get("/portal/plan")
def get_roster_plan(session: Session) -> RosterPlanOut:
    """The user's roster plan for next season, by position (career/rosterplan.py)."""
    _ready(session)
    with session.read() as conn, _answers():
        meta, _ = _user(conn)
        from cfbcoach.career.rosterplan import roster_plan

        return RosterPlanOut.model_validate(
            roster_plan(conn, meta, load_teams_info(conn, meta.season)))


def _advice(conn: Connection) -> PortalAssistantOut:
    from cfbcoach.career.portal_assistant import advice

    meta, _ = _user(conn)
    return PortalAssistantOut.model_validate(advice(
        conn, meta, load_teams_info(conn, meta.season), date.fromisoformat(meta.game_date)))


@router.get("/portal/assistant")
def get_portal_assistant(session: Session) -> PortalAssistantOut:
    """The portal assistant: whether it acts, and whom it would keep, let go and chase."""
    _ready(session)
    with session.read() as conn, _answers():
        return _advice(conn)


@router.put("/portal/assistant")
def put_portal_assistant(body: AutoIn, session: Session) -> PortalAssistantOut:
    """Switch the portal assistant on (it acts) or off (it suggests)."""
    from cfbcoach.career.portal_assistant import set_auto

    _ready(session)
    with session.write() as conn, _answers():
        _mine(conn)
        set_auto(conn, body.auto)
        return _advice(conn)
