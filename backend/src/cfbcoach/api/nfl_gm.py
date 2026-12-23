"""The user as his NFL club's general manager (docs/NFL.md, N4b): the Front office, Free agency,
Trades and Draft room pages and everything he can do on them. Shapes:
frontend/src/api/nflGm.ts. Every change answers with ``{"text": ...}``, what happened in a sentence;
a refusal is a 422 with the reason.

``POST /api/nfl/gm/test`` exists only when the server runs with ``CFBCOACH_TEST_HOOKS=1`` (the
throwaway e2e server): it makes the career an NFL team's.
"""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection

from cfbcoach.api.career import _answers
from cfbcoach.api.coach import TEST_HOOKS
from cfbcoach.api.routes import Session
from cfbcoach.api.session import CareerSession
from cfbcoach.career.meta import read_career, write_career
from cfbcoach.defs.nfl_gm import Area
from cfbcoach.nfl import gm_actions, gm_draft, gm_views
from cfbcoach.nfl.contracts import Terms
from cfbcoach.nfl.office import Trade
from cfbcoach.nfl.teams import load_nfl_teams

router = APIRouter(prefix="/api/nfl/gm")
Share = Annotated[float, Field(ge=0.0, le=1.0)]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TermsIn(_Body):
    years: Annotated[int, Field(ge=1, le=5)]
    average: Annotated[int, Field(ge=1, le=500_000_000)]  # dollars a year
    bonus: Share  # shares of the whole deal
    guaranteed: Share

    @property
    def terms(self) -> Terms:
        return Terms(self.years, self.average, self.bonus, max(self.bonus, self.guaranteed))


class MoveIn(_Body):
    kind: Literal["release", "restructure", "option", "tag", "promote", "activate", "reserve",
                  "minimum", "practice"]


class TradeIn(_Body):
    other: str  # the other club's key
    players: list[int] = Field(default_factory=list, max_length=12)
    picks: list[int] = Field(default_factory=list, max_length=12)
    other_players: list[int] = Field(default_factory=list, max_length=12)
    other_picks: list[int] = Field(default_factory=list, max_length=12)


class OfferAnswerIn(_Body):
    accept: bool


class ClaimIn(_Body):
    drop: int | None = None


class SwitchIn(_Body):
    area: Area
    on: bool


class AssistIn(_Body):
    area: Area


class DraftIn(_Body):
    player: int


class DraftOnIn(_Body):
    to: Literal["next", "mine", "finish"]


class WishIn(_Body):
    players: list[int] = Field(max_length=40)


class TestIn(_Body):
    team: str | None = None  # an NFL team's key


@contextmanager
def _changing(session: CareerSession) -> Iterator[Connection]:
    session.refuse_live()
    with session.write() as conn, _answers():
        yield conn


def _said(session: CareerSession, do: Callable[[Connection], str]) -> dict[str, str]:
    with _changing(session) as conn:
        return {"text": do(conn)}


# --- The front office and its players -------------------------------------------------------------


@router.get("/office")
def office(session: Session) -> dict[str, Any]:
    """The user's club: the cap by year, contracts, needs, what waits for him, his assistant."""
    with session.read() as conn, _answers():
        return gm_views.front_office(conn)


@router.get("/players/{player_id}")
def player(player_id: int, session: Session) -> dict[str, Any]:
    """A pro as the user deals with him: his deal, what he wants and every action."""
    with session.read() as conn, _answers():
        return gm_views.player_sheet(conn, player_id)


@router.post("/players/{player_id}/move")
def move(player_id: int, body: MoveIn, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_actions.move(conn, player_id, body.kind))


@router.post("/players/{player_id}/quote")
def quote(player_id: int, body: TermsIn, session: Session) -> dict[str, Any]:
    """What an offer would do: the cap hits, whether it can be made, and his likely answer."""
    with session.read() as conn, _answers():
        return gm_views.quote(conn, player_id, body.terms)


@router.post("/players/{player_id}/resign")
def resign(player_id: int, body: TermsIn, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_actions.resign(conn, player_id, body.terms))


@router.post("/players/{player_id}/offer")
def offer(player_id: int, body: TermsIn, session: Session) -> dict[str, str]:
    """Sign a free agent, or put in a bid for the next wave."""
    return _said(session, lambda conn: gm_actions.offer(conn, player_id, body.terms))


@router.delete("/players/{player_id}/offer")
def withdraw(player_id: int, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_actions.withdraw(conn, player_id))


@router.post("/players/{player_id}/claim")
def claim(player_id: int, body: ClaimIn, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_actions.claim(conn, player_id, body.drop))


@router.delete("/players/{player_id}/claim")
def unclaim(player_id: int, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_actions.claim(conn, player_id, None, on=False))


@router.post("/players/{player_id}/squad")
def squad(player_id: int, session: Session) -> dict[str, str]:
    """On the wish list for the practice squad."""
    return _said(session, lambda conn: gm_actions.want_for_squad(conn, player_id, True))


@router.delete("/players/{player_id}/squad")
def unsquad(player_id: int, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_actions.want_for_squad(conn, player_id, False))


@router.get("/market")
def market(session: Session, position: str | None = None,
           view: Literal["agents", "practice", "waivers"] = "agents") -> dict[str, Any]:
    """Free agents (or men for a practice squad, or the waiver wire), his bids and the results."""
    with session.read() as conn, _answers():
        return gm_views.free_agency(conn, position, view)


# --- Trades ---------------------------------------------------------------------------------------


def _build(body: TradeIn) -> Callable[[gm_views.Desk], Trade]:
    return lambda d: gm_views.parse_trade(d.office, d.club, body.other, body.players, body.picks,
                                          body.other_players, body.other_picks)


@router.get("/trades")
def trades(session: Session, team: str | None = None) -> dict[str, Any]:
    """Both sides' players and picks, and the offers waiting."""
    with session.read() as conn, _answers():
        return gm_views.trade_room(conn, team)


@router.post("/trades/check")
def check_trade(body: TradeIn, session: Session) -> dict[str, Any]:
    """The other club's answer to an offer, before it is made."""
    with session.read() as conn, _answers():
        d = gm_views.Desk(conn)
        return gm_views.trade_answer(d.office, _build(body)(d))


@router.post("/trades/ask")
def ask_trade(body: TradeIn, session: Session) -> dict[str, Any]:
    """"What would you want for him?": ways to add to the offer that the other club would take."""
    with session.read() as conn, _answers():
        return gm_views.asking_price(gm_views.Desk(conn), body.other, body.players, body.picks,
                                     body.other_players, body.other_picks)


@router.post("/trades")
def make_trade(body: TradeIn, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_actions.propose_trade(conn, _build(body)))


@router.post("/trades/offers/{offer_id}")
def answer_offer(offer_id: int, body: OfferAnswerIn, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_actions.answer_offer(conn, offer_id, body.accept))


# --- The assistant --------------------------------------------------------------------------------


@router.put("/assistant")
def switch(body: SwitchIn, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_actions.switch(conn, body.area, body.on))


@router.post("/assistant/run")
def assist(body: AssistIn, session: Session) -> dict[str, str]:
    """Let the assistant do what is due in an area now, once."""
    return _said(session, lambda conn: gm_actions.assist(conn, body.area))


# --- The draft ------------------------------------------------------------------------------------


@router.get("/draft")
def draft(session: Session, position: str | None = None,
          view: Literal["board", "undrafted"] = "board") -> dict[str, Any]:
    with session.read() as conn, _answers():
        return gm_draft.draft_room(conn, position, view)


@router.post("/draft/pick")
def draft_pick(body: DraftIn, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_draft.pick(conn, body.player))


@router.post("/draft/go")
def draft_go(body: DraftOnIn, session: Session) -> dict[str, str]:
    """To the next pick, to the user's next, or the day finished by his assistant."""
    return _said(session, lambda conn: gm_draft.go_on(conn, body.to))


@router.put("/draft/undrafted")
def undrafted(body: WishIn, session: Session) -> dict[str, str]:
    return _said(session, lambda conn: gm_draft.wish(conn, body.players))


# --- Tests ----------------------------------------------------------------------------------------


@router.post("/test")
def test_hook(body: TestIn, session: Session) -> dict[str, str]:
    if os.environ.get(TEST_HOOKS) != "1":
        raise HTTPException(404, "Not Found")
    with session.write() as conn, _answers():
        meta = read_career(conn)
        if body.team is not None:
            teams = load_nfl_teams(conn, meta.season)
            if body.team not in teams.by_key:
                raise HTTPException(404, f"no NFL team {body.team!r}")
            t = teams.by_key[body.team]
            write_career(conn, meta.model_copy(update={
                "league": "nfl", "team": t.key, "school": t.school, "abbr": t.abbr}))
        return {"text": "Done."}
