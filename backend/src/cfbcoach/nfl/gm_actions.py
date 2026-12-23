"""What the user does as his NFL club's general manager (docs/NFL.md, N4b; api/nfl_gm.py): every
move goes through the office's actions with ``acting`` set, so a refusal is the same sentence the
page showed. Nothing here commits. ``CareerError`` says why something can't be done."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy import Connection

from cfbcoach.career.meta import CareerError
from cfbcoach.career.queries import NotFound
from cfbcoach.defs.nfl_gm import Area
from cfbcoach.nfl import club as clubs
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl import market, offseason, squads
from cfbcoach.nfl.contracts import Terms
from cfbcoach.nfl.gm import AREA_WORDS, Bid, Claim, LogLine, describe, wire_rows, write_gm
from cfbcoach.nfl.gm_trades import offer_of
from cfbcoach.nfl.gm_views import (
    Desk,
    _before_open,
    _bidding_office,
    _propose_bid,
    bid_answer,
    sentence,
    signing_kind,
    usual_deal,
    wave_number,
)
from cfbcoach.nfl.office import (
    PRACTICE,
    Action,
    Activate,
    FranchiseTag,
    FrontOffice,
    InjuredReserve,
    PickUpOption,
    PracticeSquad,
    Pro,
    Promote,
    Refused,
    Release,
    ReSign,
    Restructure,
    Sign,
    Trade,
)
from cfbcoach.nfl.trades import evaluate_trade

MOVES: dict[str, Callable[[int, int], Action]] = {
    "release": Release, "restructure": Restructure, "option": PickUpOption, "tag": FranchiseTag,
    "promote": Promote, "activate": Activate, "reserve": InjuredReserve, "minimum": Sign,
    "practice": PracticeSquad}


@contextmanager
def _at_work(conn: Connection) -> Iterator[Desk]:
    """The user's desk; what he changed is saved when nothing was refused."""
    d = Desk(conn)
    try:
        yield d
    except Refused as no:
        raise CareerError(sentence(str(no))) from no
    offseason._stories(conn, d.meta, d.office)
    if d.office.meta.get("wire"):
        d.state.wire = wire_rows(d.office)
    d.office.save(conn)
    write_gm(conn, d.state)
    clubs.tidy_depth(conn, d.meta, d.club)  # who left comes off his depth chart at once


# --- Players --------------------------------------------------------------------------------------


def move(conn: Connection, player_id: int, kind: str) -> str:
    """One of the player sheet's actions. Returns what happened."""
    if kind not in MOVES:
        raise NotFound(f"no such move {kind!r}")
    with _at_work(conn) as d:
        office = d.office
        office.apply(MOVES[kind](d.club, player_id))
        p = office.pros[player_id]
        said = " ".join(describe(office, office.moves, d.club))
        if kind == "release" and p.id in office.waivers and not d.state.wire:
            taken = squads.claim_now(office, p, d.club)
            office.waivers.pop(p.id, None)
            said += f" The {office.name(taken)} claimed him." if taken is not None else ""
        return said


def resign(conn: Connection, player_id: int, terms: Terms) -> str:
    with _at_work(conn) as d:
        d.office.apply(ReSign(d.club, player_id, terms))
        return " ".join(describe(d.office, d.office.moves, d.club))


def offer(conn: Connection, player_id: int, terms: Terms) -> str:
    """An offer to a free agent: signed now, or a bid for the next wave when he waits for one."""
    with _at_work(conn) as d:
        p = d.office.pros.get(player_id)
        if p is None:
            raise NotFound("he isn't in the NFL")
        office = _bidding_office(d) if _before_open(d) else d.office
        q = office.pros[player_id]
        kind = signing_kind(d, office, q)
        if kind is None:
            raise CareerError(f"{p.name} isn't a free agent")
        if kind == "sign":
            office.apply(Sign(d.club, player_id, terms))
            return " ".join(describe(office, office.moves, d.club))
        if d.state.runs("free_agency"):
            raise CareerError("your assistant runs free agency: take it back first to bid yourself")
        verdict = _propose_bid(office, Sign(d.club, player_id, terms), kind)
        if not verdict.ok:
            raise Refused(verdict.reason or "that can't be done")
        d.state.bids = [b for b in d.state.bids if b.player != player_id] + [Bid(
            player=player_id, years=terms.years, average=terms.average, bonus=terms.bonus_share,
            guaranteed=terms.guaranteed_share)]
        return f"Your bid for {p.name} is in: he answers when the next wave signs."


def withdraw(conn: Connection, player_id: int) -> str:
    with _at_work(conn) as d:
        d.state.bids = [b for b in d.state.bids if b.player != player_id]
        return "The bid is withdrawn."


def claim(conn: Connection, player_id: int, drop: int | None, on: bool = True) -> str:
    """Put in (or take back) a waiver claim while the wire is open."""
    with _at_work(conn) as d:
        office = d.office
        d.state.claims = [c for c in d.state.claims if c.player != player_id]
        if not on:
            return "The claim is taken back."
        p = office.pros.get(player_id)
        if p is None or p.id not in office.waivers:
            raise CareerError("he isn't on waivers")
        if office.waivers[p.id].team_id == d.club:
            raise CareerError(f"you just waived {p.name}")
        if d.state.runs("squads"):
            raise CareerError("your assistant runs the squad: take it back first to claim yourself")
        if len(d.state.claims) >= office.defs.roster.claims:
            raise CareerError(f"a club puts in {office.defs.roster.claims} claims at most")
        if drop is not None:
            q = office.pros.get(drop)
            if q is None or q.team != d.club:
                raise CareerError("the man you'd drop isn't on your club")
        d.state.claims.append(Claim(player=player_id, drop=drop))
        return f"Your claim for {p.name} is in. When the wire clears, the worst records go first."


def want_for_squad(conn: Connection, player_id: int, on: bool) -> str:
    """The practice squad's wish list, while the wire is open."""
    with _at_work(conn) as d:
        p = d.office.pros.get(player_id)
        if p is None or p.team is not None:
            raise CareerError("he isn't a free agent")
        d.state.squad = [i for i in d.state.squad if i != player_id]
        if not on:
            return f"{p.name} is off your list."
        r = d.office.defs.roster
        have = sum(d.office.pros[i].slot == PRACTICE for i in d.office.rosters[d.club])
        if len(d.state.squad) + have >= 2 * r.practice:
            raise CareerError(f"the list is full: a practice squad has {r.practice} places")
        d.state.squad.append(player_id)
        return f"{p.name} is on your list for the practice squad."


# --- Trades ---------------------------------------------------------------------------------------


def trade(d: Desk, deal: Trade) -> str:
    said = evaluate_trade(d.office, deal)
    if not said.ok:
        raise CareerError(said.reason)
    d.office.apply(deal)
    return " ".join(describe(d.office, d.office.moves, d.club))


def propose_trade(conn: Connection, build: Callable[[Desk], Trade]) -> str:
    """Offer a trade: made at once when the other club takes it."""
    with _at_work(conn) as d:
        return trade(d, build(d))


def answer_offer(conn: Connection, offer_id: int, accept: bool) -> str:
    """Take or turn down another club's offer."""
    with _at_work(conn) as d:
        o = next((x for x in d.state.offers if x.id == offer_id), None)
        if o is None:
            raise NotFound("no such offer")
        if o not in d.state.open_offers(d.today):
            raise CareerError("that offer no longer stands")
        if not accept:
            o.status = "declined"
            return f"You turned the {d.office.name(o.club)} down."
        said = trade(d, offer_of(d.office, d.club, o))
        o.status = "accepted"
        return said


# --- The assistant --------------------------------------------------------------------------------


def switch(conn: Connection, area: Area, on: bool) -> str:
    """Hand an area to the assistant, or take it back."""
    with _at_work(conn) as d:
        d.state.auto[area] = on
        if on and area == "free_agency":
            d.state.bids = []
        if on and area == "trades":
            for o in d.state.offers:
                if o.status == "open":
                    o.status = "declined"
        words = AREA_WORDS[area]
        text = f"Your assistant runs {words} from now on." if on else f"You run {words} yourself."
        d.state.log.append(LogLine(date=d.office.day.isoformat(), area=area, text=text))
        return text


def assist(conn: Connection, area: Area) -> str:
    """Let the assistant do what is due in an area now, once: the contracts, the bids for the next
    wave, or the squad. (Draft picks: nfl/gm_draft.py.)"""
    with _at_work(conn) as d:
        n = len(d.office.moves)
        d.office.acting = None  # he does as the AI does for every other club
        extra = ""
        if area == "contracts":
            _contracts(d.office, d.club)
        elif area == "free_agency":
            extra = _bids(d)
        elif area == "squads":
            extra = _squad(d)
        else:
            raise CareerError(f"your assistant can't do {AREA_WORDS[area]} one step at a time: "
                              "switch it on instead")
        done = " ".join([*describe(d.office, d.office.moves[n:], d.club), extra]).strip()
        if not done:
            return "Your assistant sees nothing to do now."
        d.state.log.append(LogLine(date=d.office.day.isoformat(), area=area, text=done))
        return done


def _contracts(office: FrontOffice, club: int) -> None:
    market.fit_under(office, club)
    if office.year == office.season and not office.offseason:
        market.options_of(office, club)
        market.resign_of(office, club)
        if office.tag_window:
            market.tag_of(office, club)
    elif office.offseason:
        market.extend_of(office, club)


def _bids(d: Desk) -> str:
    """The bids the AI would make in his place: players who would help, at what they want or what
    beats the other clubs, for the money it would spend in the wave."""
    number = wave_number(d)
    if number is None:
        raise CareerError("free agency's waves aren't on")
    office = _bidding_office(d) if _before_open(d) else d.office
    office.acting = None
    budget = market.budgets(office, number)
    left = budget[d.club]
    others = {t: b for t, b in budget.items() if t != d.club}
    pool = sorted((p for i in office.free if i not in office.waivers
                   and office.in_demand(p := office.pros[i])),
                  key=lambda p: (-office.share(p), -p.overall, p.id))
    office.acting = d.club
    d.state.bids = []
    filled: dict[str, int] = {}
    for p in pool:
        if len(d.state.bids) >= office.defs.free_agency.signings:
            break
        ahead = market.gain(office, d.club, p)
        if ahead < office.defs.free_agency.min_gain or filled.get(p.position, 0) >= max(
                1, office.defs.starters[p.position] // 2):
            continue
        terms = usual_deal(office, p)
        best = market.interest(office, number, p, others)
        if best:
            need = best[0][0] / market.liking(office, d.club, 1.0) * 1.01
            if need > 1.12 * max(terms.average, office.market(p)):
                continue
            terms = Terms(terms.years, max(terms.average, round(need)), terms.bonus_share,
                          terms.guaranteed_share)
        hit = _first_hit(office, p, terms)
        if hit > left or not _propose_bid(office, Sign(d.club, p.id, terms), "bid").ok \
                or bid_answer(office, number, p, terms, d.club)["level"] in ("no", "unlikely"):
            continue
        left -= hit
        filled[p.position] = filled.get(p.position, 0) + 1
        d.state.bids.append(Bid(player=p.id, years=terms.years, average=terms.average,
                                bonus=terms.bonus_share, guaranteed=terms.guaranteed_share))
    names = [f"{office.pros[b.player].position} {office.pros[b.player].name}"
             for b in d.state.bids]
    return f"Bids in for {', '.join(names)}." if names else ""


def _first_hit(office: FrontOffice, p: Pro, terms: Terms) -> int:
    return deals.veteran(p.id, 0, terms, start=office.year, signed="", years_pro=p.years_pro,
                         defs=office.defs).hit(office.year)


def _squad(d: Desk) -> str:
    office, club = d.office, d.club
    if d.state.wire:
        wanted = squads.wish_claims(office, club)
        d.state.claims = [Claim(player=p, drop=q) for p, q in wanted]
        d.state.squad = squads.wish_squad(office, club)
        names = [f"{office.pros[p].position} {office.pros[p].name}" for p, _ in wanted]
        return (f"Claims in for {', '.join(names)}. " if names else "") \
            + f"{len(d.state.squad)} players listed for the practice squad."
    if office.offseason:
        if office.year == office.season:  # camp: his own final cut, early
            squads.cut_to_53(office, club)
            market.fit_under(office, club)
    elif "retirements" not in office.meta.get("steps", []):  # nothing to do once it's over
        squads.week_moves(office, resting=frozenset(t for t in office.rosters if t != club))
    office.waivers.clear()
    return ""


__all__ = ["MOVES", "answer_offer", "assist", "claim", "move", "offer", "propose_trade", "resign",
           "switch", "want_for_squad", "withdraw"]
