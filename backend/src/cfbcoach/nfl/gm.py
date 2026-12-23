"""The user as his NFL club's general manager (docs/NFL.md, N4b): what he has decided and not yet
done, his assistant, and his club's part in the front offices' steps (nfl/offseason.py).

**State** (``GmState``, the ``nfl-gm`` row of game_meta): the areas his assistant runs, the
assistant's log, his bids for the next wave of free agency and how the last ones went, waiver
claims, the undrafted players he wants, and the trades other clubs have offered him. It belongs to
one club: a new job starts it afresh, but for the assistant's switches.

**His moves** are the office's actions (nfl/office.py) with ``acting`` set: ``open_office`` loads
the league that way, with what the rules for him need (whom he signed lately, whom he let go).

**The steps.** Each area of the front office (contracts, free agency, trades, squads, the draft) is
his or his assistant's. ``Seat.skip(area)`` is the club the AI must leave alone in a step: his, or
None when his assistant runs that area, which then acts exactly as the AI does for every other
club. Where the area is his, the assistant still does the least the rules need at each deadline
(``Seat.least``), and writes down what it did and why. So a user who never opens the front office
is never stuck, and his club is always legal.
"""

import json
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.defs.nfl_gm import Area, load_gm
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl.contracts import Terms
from cfbcoach.nfl.market import Offer, Outcome
from cfbcoach.nfl.office import FrontOffice, Pro, contract_of, contract_row, money
from cfbcoach.nfl.tables import nfl_contract, nfl_game, nfl_pick, nfl_transaction
from cfbcoach.nfl.teams import load_nfl_teams
from cfbcoach.nfl.user import user_club
from cfbcoach.persistence.schema import game_meta
from cfbcoach.world.leagues import NFL

GM_KEY = "nfl-gm"
AREA_WORDS: dict[Area, str] = {
    "contracts": "contracts", "free_agency": "free agency", "trades": "trades",
    "squads": "the squad", "draft": "the draft"}


class _Row(BaseModel):
    model_config = ConfigDict(extra="ignore")  # a row of the save: read what this build knows


class LogLine(_Row):
    date: str
    area: Area
    text: str
    forced: bool = False  # done because a deadline came, not because the area is the assistant's


class Bid(_Row):
    """The user's offer to a free agent for the next wave."""
    player: int
    years: int
    average: int
    bonus: float
    guaranteed: float

    @property
    def terms(self) -> Terms:
        return Terms(self.years, self.average, self.bonus, self.guaranteed)


class BidResult(_Row):
    season: int  # the league year
    wave: int
    date: str
    player: int
    name: str
    position: str
    overall: int
    bid: int
    years: int
    result: str  # signed, lost, refused or blocked
    club: int | None = None
    average: int | None = None
    text: str


class Claim(_Row):
    player: int
    drop: int | None = None


class TradeOffer(_Row):
    """Another club's offer: it sends ``theirs`` and ``their_picks`` for the user's ``mine`` and
    ``my_picks``."""
    id: int
    date: str
    expires: str  # the last day it stands
    club: int
    mine: list[int] = Field(default_factory=list)
    my_picks: list[int] = Field(default_factory=list)
    theirs: list[int] = Field(default_factory=list)
    their_picks: list[int] = Field(default_factory=list)
    about: int  # the player it is about
    text: str
    status: str = "open"  # open, accepted, declined, gone


class GmState(_Row):
    club: str | None = None
    auto: dict[Area, bool] = Field(default_factory=dict)
    log: list[LogLine] = Field(default_factory=list)
    bids: list[Bid] = Field(default_factory=list)
    results: list[BidResult] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    squad: list[int] = Field(default_factory=list)  # wanted on the practice squad at the cutdown
    wire: list[dict[str, Any]] = Field(default_factory=list)  # contracts of the men on waivers
    undrafted: list[int] = Field(default_factory=list)  # wanted after the draft, the best first
    offers: list[TradeOffer] = Field(default_factory=list)
    next_offer: int = 1

    def runs(self, area: Area) -> bool:
        """Whether the assistant runs an area."""
        return self.auto.get(area, load_gm().assistant.areas[area])

    def open_offers(self, day: date) -> list[TradeOffer]:
        return [o for o in self.offers if o.status == "open"
                and date.fromisoformat(o.expires) >= day]


def read_gm(conn: Connection, meta: CareerMeta) -> GmState:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == GM_KEY)).scalar()
    state = GmState() if raw is None else GmState.model_validate(json.loads(raw))
    if state.club != meta.team:
        state = GmState(club=meta.team, auto=state.auto)
    return state


def write_gm(conn: Connection, state: GmState) -> None:
    keep = load_gm().assistant.log
    state.log = state.log[-keep:]
    state.results = state.results[-60:]
    state.offers = [o for o in state.offers if o.status == "open"] \
        + [o for o in state.offers if o.status != "open"][-10:]
    conn.execute(game_meta.delete().where(game_meta.c.key == GM_KEY))
    conn.execute(game_meta.insert(), [{"key": GM_KEY, "value": state.model_dump_json()}])


def hand_over(conn: Connection, meta: CareerMeta, on: bool) -> None:
    """Who runs his first club's front office: his assistant all of it, or he does."""
    write_gm(conn, GmState(club=meta.team, auto=dict.fromkeys(load_gm().assistant.areas, on)))


def ran_one(conn: Connection) -> bool:
    """Whether he has run a club's front office before."""
    row = conn.execute(select(game_meta.c.key).where(game_meta.c.key == GM_KEY)).first()
    return row is not None


def new_job(conn: Connection, meta: CareerMeta) -> None:
    """He changed jobs (``meta`` is the new one's): what he had going at his old club is over, even
    if he comes back there one day. His assistant's switches move with him. At a college coach's
    first club the assistant runs the front office until he takes it over."""
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == GM_KEY)).scalar()
    if raw is None:
        if meta.league == NFL:
            hand_over(conn, meta, on=True)
        return
    was = GmState.model_validate(json.loads(raw))
    write_gm(conn, GmState(club=meta.team if meta.league == NFL else None, auto=was.auto))


# --- His office -----------------------------------------------------------------------------------


def _recent(conn: Connection, office: FrontOffice, club: int) -> None:
    """Whom the club signed lately (no trade value yet) and whom it let go this league year."""
    since = (office.day - timedelta(days=office.gm.trades.flip_days)).isoformat()
    for r in conn.execute(select(nfl_transaction.c.player_id, nfl_transaction.c.kind).where(
            nfl_transaction.c.team_id == club, nfl_transaction.c.date >= since,
            nfl_transaction.c.kind.in_(("signed", "resigned", "claimed", "traded", "undrafted",
                                        "practice")))
            .order_by(nfl_transaction.c.id)):
        if r.player_id is None:
            continue
        pid = int(r.player_id)
        if r.kind == "traded":
            office.fresh.discard(pid)
        else:
            office.fresh.add(pid)
    cut = {int(r.player_id) for r in conn.execute(select(nfl_transaction.c.player_id).where(
        nfl_transaction.c.team_id == club, nfl_transaction.c.season == office.year,
        nfl_transaction.c.kind.in_(("released", "waived"))))}
    if cut:
        for r in conn.execute(select(nfl_contract).where(
                nfl_contract.c.team_id == club, nfl_contract.c.status == "cut")
                .order_by(nfl_contract.c.id)):
            if int(r.player_id) in cut:
                office.let_go[int(r.player_id)] = contract_of(r).average


def _form(conn: Connection, season: int) -> dict[int, tuple[float, int]]:
    won: dict[int, float] = defaultdict(float)
    games: dict[int, int] = defaultdict(int)
    for r in conn.execute(select(nfl_game.c.home_id, nfl_game.c.away_id, nfl_game.c.home_score,
                                 nfl_game.c.away_score).where(
            nfl_game.c.season == season, nfl_game.c.kind == "regular",
            nfl_game.c.status == "final")):
        edge = 0.5 if r.home_score == r.away_score else float(r.home_score > r.away_score)
        for t, share in ((int(r.home_id), edge), (int(r.away_id), 1 - edge)):
            won[t] += share
            games[t] += 1
    return {t: (won[t] / n, n) for t, n in games.items()}


def load_office(conn: Connection, meta: CareerMeta, day: date | None = None) -> FrontOffice:
    return FrontOffice.load(conn, seed=meta.seed, season=meta.season,
                            day=day or date.fromisoformat(meta.game_date),
                            teams=load_nfl_teams(conn, meta.season))


def open_office(conn: Connection, meta: CareerMeta, club: int,
                state: GmState | None = None) -> FrontOffice:
    """The league as the user acts in it: ``acting`` is his club, and the waiver wire is as it was
    left (``state``)."""
    office = load_office(conn, meta)
    prepare(conn, office, club)
    office.form = _form(conn, office.season) if not office.offseason else {}
    office.acting = club
    if state is not None:
        restore_wire(office, state)
    return office


def prepare(conn: Connection, office: FrontOffice, club: int) -> None:
    """What the rules for the user's club need."""
    _recent(conn, office, club)


def restore_wire(office: FrontOffice, state: GmState) -> None:
    for row in state.wire:
        c = contract_of(SimpleNamespace(**row))
        if c.player_id in office.free:
            office.waivers[c.player_id] = c


def rookie_bill(conn: Connection, office: FrontOffice, club: int) -> dict[str, int] | None:
    """In the spring: what his picks in the draft add to this league year's cap charge when they
    sign on July 1, and the room left after it (None: not the spring, or he holds none)."""
    year = office.year
    if year == office.season:
        return None
    numbers = [int(r.overall) for r in conn.execute(select(nfl_pick.c.overall).where(
        nfl_pick.c.year == year, nfl_pick.c.team_id == club, nfl_pick.c.overall.is_not(None))
        .order_by(nfl_pick.c.overall))]
    if not numbers:
        return None
    signed = [deals.rookie(0, club, n, start=year, signed="", defs=office.defs) for n in numbers]
    hits = [(c.hit(year), c.bonus_in(year)) for c in signed]
    cost = office.charge_if(club, into=hits) - office.used(club)
    return {"picks": len(numbers), "cost": cost, "room_after": office.room(club) - cost}


# --- His assistant's log --------------------------------------------------------------------------


def describe(office: FrontOffice, moves: Sequence[dict[str, Any]], club: int,
             names: Mapping[int, str] | None = None) -> list[str]:
    """The club's moves in sentences, the small ones gathered (``names``: of men who aren't pros
    yet)."""
    out: list[str] = []
    many: dict[str, list[str]] = defaultdict(list)
    for m in moves:
        p, kind = office.pros.get(m["player_id"] or 0), m["kind"]
        who = f"{p.position} {p.name}" if p is not None \
            else (names or {}).get(m["player_id"] or 0, "a player")
        amount, years = m["amount"], m["years"]
        span = "" if not years else f"{years} {'year' if years == 1 else 'years'}"
        if kind == "traded":
            if m["detail"] and club in (m["team_id"], m["other_id"]):
                detail = json.loads(m["detail"])
                sent, got = (detail["sent"], detail["received"]) if m["team_id"] == club \
                    else (detail["received"], detail["sent"])
                other = m["other_id"] if m["team_id"] == club else m["team_id"]
                out.append(f"Traded {' and '.join(a['text'] for a in sent)} to the "
                           f"{office.name(other)} for {' and '.join(a['text'] for a in got)}.")
            continue
        if m["team_id"] != club:
            continue
        if kind == "signed" and not m["minor"]:
            out.append(f"Signed {who} for {span}, {money(amount)} a year.")
        elif kind == "resigned":
            out.append(f"Re-signed {who} for {span}, {money(amount)} a year.")
        elif kind == "tagged":
            out.append(f"Put the franchise tag on {who}: {money(amount)}.")
        elif kind == "option":
            out.append(f"Picked up {who}'s fifth-year option: {money(amount)}.")
        elif kind == "restructured":
            out.append(f"Restructured {who}'s deal: {money(amount)} of room this year.")
        elif kind == "drafted":
            out.append(f"Drafted {who}: {m['detail']}.")
        elif kind in ("released", "waived"):
            many["Let go"].append(who + (f" ({money(amount)} dead)" if amount else ""))
        elif kind == "signed":
            many["Signed for the minimum"].append(who)
        elif kind == "claimed":
            many["Claimed off waivers"].append(who)
        elif kind == "practice":
            many["Signed to the practice squad"].append(who)
        elif kind == "promoted":
            many["Up from the practice squad"].append(who)
        elif kind == "reserve":
            many["To injured reserve"].append(who)
        elif kind == "activated":
            many["Back from injured reserve"].append(who)
        elif kind == "undrafted":
            many["Signed undrafted"].append(who)
    for words, people in many.items():
        shown = people if len(people) <= 6 else people[:5]
        rest = f" and {len(people) - 5} more" if len(people) > 6 else ""
        out.append(f"{words}: {', '.join(shown)}{rest}.")
    return out


# --- His seat in the steps ------------------------------------------------------------------------


class Seat:
    """The user's club in one of the front offices' steps (None: he coaches in college)."""

    def __init__(self, club: int, state: GmState) -> None:
        self.club, self.state = club, state
        self.told: list[str] = []  # what the assistant had to do, for the news
        self.names: dict[int, str] = {}  # the draft's prospects

    @classmethod
    def open(cls, conn: Connection, meta: CareerMeta, office: FrontOffice) -> "Seat | None":
        club = user_club(conn, meta)
        if club is None:
            return None
        prepare(conn, office, club)
        return cls(club, read_gm(conn, meta))

    def skip(self, area: Area) -> int | None:
        """The club the AI leaves alone in ``area``."""
        return None if self.state.runs(area) else self.club

    def note(self, office: FrontOffice, area: Area, text: str, forced: bool = False) -> None:
        self.state.log.append(LogLine(date=office.day.isoformat(), area=area, text=text,
                                      forced=forced))
        if forced:
            self.told.append(text)

    @contextmanager
    def watching(self, office: FrontOffice, area: Area) -> Iterator[None]:
        """What the club does in here goes in the log, when the assistant runs the area."""
        n = len(office.moves)
        yield
        if self.state.runs(area):
            for text in describe(office, office.moves[n:], self.club, self.names):
                self.note(office, area, text)

    def least(self, office: FrontOffice, area: Area, why: str,
              do: Callable[[], object]) -> bool:
        """The least the rules need, done for the user because a deadline came. True when it took
        anything."""
        n = len(office.moves)
        do()
        done = describe(office, office.moves[n:], self.club, self.names)
        if done:
            self.note(office, area, f"{why} {' '.join(done)}", forced=True)
        return bool(done)

    # Free agency ------------------------------------------------------------------------------

    def offers(self) -> list[Offer]:
        return [Offer(self.club, b.player, b.terms) for b in self.state.bids]

    def heard(self, office: FrontOffice, wave: int) -> Callable[[Outcome], None]:
        """Writes down how each of his bids went."""
        bids = {b.player: b for b in self.state.bids}

        def hear(o: Outcome) -> None:
            p, bid = office.pros[o.player], bids[o.player]
            self.state.results.append(BidResult(
                season=office.year, wave=wave, date=office.day.isoformat(), player=p.id,
                name=p.name, position=p.position, overall=p.overall, bid=bid.average,
                years=bid.years, result=o.result, club=o.team, average=o.average,
                text=_result_words(office, p, o)))

        return hear

    def missing_bids(self, office: FrontOffice, wave: int) -> None:
        """Bids for men who weren't there to sign when the wave came."""
        heard = {r.player for r in self.state.results
                 if r.season == office.year and r.wave == wave}
        for b in self.state.bids:
            p = office.pros.get(b.player)
            if b.player in heard or p is None:
                continue
            where = f"stays with the {office.name(p.team)}" if p.team is not None \
                else "is out of the league" if p.status == "retired" else "waits for a better one"
            self.state.results.append(BidResult(
                season=office.year, wave=wave, date=office.day.isoformat(), player=p.id,
                name=p.name, position=p.position, overall=p.overall, bid=b.average,
                years=b.years, result="refused", text=f"{p.name} {where}."))


def _result_words(office: FrontOffice, p: Pro, o: Outcome) -> str:
    if o.result == "signed":
        return f"{p.name} signs with you."
    if o.result == "lost":
        return f"{p.name} took {money(o.average or 0)} a year from the {office.name(o.team)}."
    why = o.reason[:1].upper() + o.reason[1:]
    return f"Your offer couldn't stand: {why}." if o.result == "blocked" else f"{why}."


def wire_rows(office: FrontOffice) -> list[dict[str, Any]]:
    return [contract_row(c) | {"id": c.id} for _, c in sorted(office.waivers.items())]
