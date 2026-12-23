"""The user's trades (docs/NFL.md, N4b): what a club would want for its players, and the offers
other clubs make him. Whether a club takes an offer is nfl/trades.py's ``evaluate_trade`` with the
office ``acting`` for the user, so an offer made to him is one the club would itself accept."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta

from cfbcoach.core.rng import derive_random, uniform
from cfbcoach.nfl.gm import GmState, TradeOffer
from cfbcoach.nfl.market import clubs, gain, winning
from cfbcoach.nfl.office import ACTIVE, FrontOffice, Pick, Pro, Trade, money
from cfbcoach.nfl.trades import (
    evaluate_trade,
    pick_points,
    short_side,
    together,
    user_gets,
    user_sends,
)


@dataclass(frozen=True, slots=True)
class Package:
    """Something the user could send to make a deal."""
    players: tuple[int, ...]
    picks: tuple[int, ...]
    worth: float


def tradeable(office: FrontOffice, team: int) -> list[Pro]:
    """The club's players who can be traded, the most valuable first."""
    found = [p for i in office.rosters[team] if (p := office.pros[i]).contract is not None
             and p.contract is not None and p.contract.kind not in ("practice", "tag")]
    return sorted(found, key=lambda p: (-p.overall, p.id))


def picks_of(office: FrontOffice, team: int) -> list[Pick]:
    """The club's picks still to be made, the next draft's first."""
    return sorted((k for k in office.picks.values() if k.team == team and k.player is None),
                  key=lambda k: (k.year, k.round, k.overall or 0, k.id))


def offer_of(office: FrontOffice, club: int, o: TradeOffer) -> Trade:
    return Trade(club, o.club, tuple(o.mine), tuple(o.my_picks), tuple(o.theirs),
                 tuple(o.their_picks))


def finds(office: FrontOffice, offer: Trade) -> list[Trade]:
    """What would make the other club take ``offer``: up to a few ways to add to what the user
    sends, each the least of its kind (a pick, two picks, a player, a player and a pick), the
    cheapest first. Empty when nothing he has would do."""
    if short_side(office, offer) is not None:
        return []
    gives = sum(user_gets(office, offer.other, office.pros[i]) for i in offer.other_players) \
        + sum(pick_points(office, office.picks[k]) for k in offer.other_picks)
    need = gives * (1 + office.defs.trades.margin)
    base = [user_sends(office, offer.other, office.pros[i]) for i in offer.players] \
        + [pick_points(office, office.picks[k]) for k in offer.picks]
    picks = [Package((), (k.id,), pick_points(office, k)) for k in picks_of(office, offer.team)
             if k.id not in offer.picks]
    men = [Package((p.id,), (), w) for p in tradeable(office, offer.team)
           if p.id not in offer.players and p.id not in office.fresh
           and (office.offseason or p.injury_weeks < office.gm.trades.hurt)
           and (w := user_sends(office, offer.other, p)) > office.defs.trades.min_value]

    def total(extra: Iterable[Package]) -> float:
        return together(office, [*base, *(x.worth for x in extra)])

    def least(groups: Iterable[Sequence[Package]]) -> list[Trade]:
        """The packages that do, the least over what is needed first: the first that the rosters
        and the caps allow."""
        ranked = sorted((total(g), tuple(sorted((*x.players, *(-k for k in x.picks))
                                                for x in g)), g) for g in groups)
        for worth, _, g in ranked:
            if worth < need:
                continue
            made = replace(offer, players=(*offer.players, *(i for x in g for i in x.players)),
                           picks=(*offer.picks, *(k for x in g for k in x.picks)))
            if evaluate_trade(office, made).ok:
                return [made]
        return []

    out = least([p] for p in picks)
    # Two pieces: only pairs neither of which does alone, so nobody is asked for a throw-in.
    small = [p for p in picks if total([p]) < need]
    out += least([a, b] for i, a in enumerate(small) for b in small[i + 1:])
    out += least([m] for m in men)
    some = [m for m in men if total([m]) < need]
    out += least([m, k] for m in some for k in small)
    seen: set[tuple[tuple[int, ...], tuple[int, ...]]] = set()
    unique = []
    for t in out:
        mark = (tuple(sorted(t.players)), tuple(sorted(t.picks)))
        if mark not in seen:
            seen.add(mark)
            unique.append(t)
    return unique[: office.gm.trades.finds]


# --- Offers to the user ---------------------------------------------------------------------------


def look_for_offers(office: FrontOffice, club: int, state: GmState, tag: str, count: int,
                    until: date | None = None) -> list[TradeOffer]:
    """Up to ``count`` offers from other clubs, each likely (``offers.chance``): picks for one of
    the user's players who would help them, or a good player they have too many of for a pick."""
    o = office.gm.offers
    out: list[TradeOffer] = []
    acting, office.acting = office.acting, club
    try:
        for n in range(count):
            if len(state.open_offers(office.day)) >= o.max_open:
                break
            rng = derive_random(office.seed, "nfl-gm-offer", office.year, tag, n)
            roll, luck, kind, pays = (rng.random() for _ in range(4))
            if roll >= o.chance:
                continue
            asked = {x.about for x in state.offers}
            made = _for_his(office, club, luck, uniform(rng, *o.pays), asked) if kind < 0.65 \
                else _for_theirs(office, club, luck, asked)
            if made is None:
                continue
            trade, p = made
            last = office.day + timedelta(days=o.days)
            if until is not None:
                last = min(last, until)
            offer = TradeOffer(
                id=state.next_offer, date=office.day.isoformat(), expires=last.isoformat(),
                club=trade.other, mine=list(trade.players), my_picks=list(trade.picks),
                theirs=list(trade.other_players), their_picks=list(trade.other_picks),
                about=p.id, text=_offer_words(office, trade, p))
            state.next_offer += 1
            state.offers.append(offer)
            out.append(offer)
    finally:
        office.acting = acting
    return out


def _wanting(office: FrontOffice, club: int) -> list[int]:
    deadline = not office.offseason
    return [t for t in clubs(office, club) if not deadline or winning(office, t) >= 0.45]


def _for_his(office: FrontOffice, club: int, luck: float, pays: float, asked: set[int]
             ) -> tuple[Trade, Pro] | None:
    """Picks for one of the user's players: the club he would help most, for one of a few."""
    low, high = office.gm.offers.value
    found: list[tuple[float, int, int]] = []
    for p in tradeable(office, club):
        if p.id in asked or p.id in office.fresh or p.slot != ACTIVE or p.injury_weeks > 0 \
                or p.position in ("K", "P", "LS", "FB", "QB"):
            continue
        for t in _wanting(office, club):
            ahead = gain(office, t, p)
            if ahead >= 2 and low <= user_sends(office, t, p) <= high:
                found.append((-(ahead + 4 * winning(office, t)), t, p.id))
    found.sort()
    best: list[tuple[float, int, int]] = []
    for f in found:  # a player once, with the club keenest on him
        if all(f[2] != b[2] for b in best):
            best.append(f)
    for _, t, pid in _from(best[:8], luck):
        p = office.pros[pid]
        most = user_sends(office, t, p) / (1 + office.defs.trades.margin)
        picks = _picks_worth(office, t, most * pays, most)
        if picks is None:
            continue
        trade = Trade(club, t, players=(pid,), other_picks=picks)
        if evaluate_trade(office, trade).ok:
            return trade, p
    return None


def _from(found: list[tuple[float, int, int]], luck: float) -> list[tuple[float, int, int]]:
    """The list from a random place, round to its start."""
    if not found:
        return []
    at = min(len(found) - 1, int(luck * len(found)))
    return found[at:] + found[:at]


def _picks_worth(office: FrontOffice, team: int, target: float, most: float
                 ) -> tuple[int, ...] | None:
    """One or two of a club's picks in the next two drafts nearest ``target``, at most ``most``."""
    held = [(pick_points(office, k), k.id) for k in picks_of(office, team)
            if k.year <= office.year + 1]
    options: list[tuple[float, tuple[int, ...]]] = [
        (abs(target - a), (i,)) for a, i in held if 0.8 * target <= a <= most]
    options += [(abs(target - a - b) + 60, (i, j)) for n, (a, i) in enumerate(held)
                for b, j in held[n + 1:] if 0.8 * target <= a + b <= most]
    return min(options)[1] if options else None


def _for_theirs(office: FrontOffice, club: int, luck: float, asked: set[int]
                ) -> tuple[Trade, Pro] | None:
    """A good player stuck behind a better one, or on a losing club, who would start for the user,
    for a pick or two."""
    low, high = office.gm.offers.value
    found: list[tuple[float, int, int]] = []
    for t in clubs(office, club):
        for p in tradeable(office, t):
            if p.id in asked or p.slot != ACTIVE or p.injury_weeks > 0 \
                    or p.position in ("K", "P", "LS", "FB"):
                continue
            n = max(1, office.defs.starters[p.position])
            rank = office.depth(t, p.position).index(p)
            blocked = rank >= n and p.overall >= 74
            fading = winning(office, t) < 0.45 and office.age(p) >= 27 and p.overall >= 77
            if not (blocked or fading) or p.position == "QB" and rank == 0:
                continue
            ahead = gain(office, club, p)
            if ahead >= 2 and low <= user_gets(office, t, p) <= high:
                found.append((-ahead, t, p.id))
    found.sort()
    for _, t, pid in _from(found[:8], luck):
        p = office.pros[pid]
        trade = Trade(club, t, other_players=(pid,))
        with_picks = [x for x in finds(office, trade) if not x.players]
        if with_picks:
            return with_picks[0], p
    return None


def _offer_words(office: FrontOffice, trade: Trade, p: Pro) -> str:
    club = office.teams.by_id[trade.other]
    c = p.contract
    owed = "" if c is None else f" His deal runs through {c.end} at {money(c.average)} a year."
    if p.id in trade.players:
        price = " and ".join(a["text"] for a in office.assets((), trade.other_picks))
        return f"The {club.nickname} offer {price} for {p.position} {p.name}.{owed}"
    price = " and ".join(a["text"] for a in office.assets((), trade.picks))
    return f"The {club.nickname} would send you {p.position} {p.name} for {price}.{owed}"


def drop_stale(office: FrontOffice, club: int, state: GmState) -> None:
    """Offers that ran out, or that can't be made any more, are closed."""
    acting, office.acting = office.acting, club
    try:
        for o in state.offers:
            if o.status == "open" and (date.fromisoformat(o.expires) < office.day
                                       or not office.propose(offer_of(office, club, o)).ok):
                o.status = "gone"
    finally:
        office.acting = acting
