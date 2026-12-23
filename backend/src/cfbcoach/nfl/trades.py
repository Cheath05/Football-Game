"""Trades (docs/NFL.md, N3): what picks and players are worth, whether a club would take an offer
(``evaluate_trade``), and the AI clubs' own trades in the spring, on draft days and at the
deadline. A trade itself is the office's ``Trade`` action, which checks the rosters and the cap.

**A pick** is worth ``top x (1 - fall x ln(overall))`` points; one whose place isn't known yet
counts as the middle of its round, and a later year's less. **A player** is worth the market's price
for his play over the years his club controls him (falling as he ages), less a share of what he
costs, in the same points: a good young player on a rookie deal is worth far more than a veteran
paid in full.

**The user's trades** (``office.acting``; leagues/nfl/gm.yaml) are priced against him: a club's need
never lifts what he sends above its worth nor lowers what he asks for, many small pieces don't add
up to a big one, a man he has just signed is worth nothing yet, and the club's next picks are priced
by how it is doing now. Every trade it accepts leaves him with a little less by these values, so no
chain of trades makes something out of nothing. """

import math
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from cfbcoach.core.rng import derive_random, uniform
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl.market import clubs, gain, winning
from cfbcoach.nfl.office import ACTIVE, FrontOffice, Pick, Pro, Release, Trade, money
from cfbcoach.nfl.squads import spare_man

TEAMS = 32


@dataclass(frozen=True, slots=True)
class TradeAnswer:
    """The other club's answer to an offer."""
    ok: bool
    reason: str  # what they say
    gets: float  # what they'd get and give, in points
    gives: float


# --- Values ---------------------------------------------------------------------------------------


def slot_points(office: FrontOffice, overall: float) -> float:
    t = office.defs.trades
    return max(20.0, t.top * (1.0 - t.fall * math.log(max(1.0, overall))))


def pick_points(office: FrontOffice, pick: Pick) -> float:
    """A pick's worth. One without its number yet: the middle of its round, a little by how its
    club did."""
    if pick.overall is not None:
        return slot_points(office, pick.overall)
    middle = (pick.round - 1) * TEAMS + TEAMS / 2
    middle += (_outlook(office, pick.original) - 0.5) * 20
    first = office.year + (0 if office.meta.get("drafted") != office.year else 1)
    later = max(0, pick.year - first)
    discount = office.defs.trades.future
    if office.acting is not None and pick.team != office.acting:
        discount = max(discount, office.gm.trades.future)
    return slot_points(office, middle) * float(discount ** later)


def _outlook(office: FrontOffice, team: int) -> float:
    """How a club is expected to do, for its next picks: last season, and in the user's trades how
    this one is going (``office.form``)."""
    before = winning(office, team)
    if office.acting is None or team not in office.form:
        return before
    pct, games = office.form[team]
    weight = office.gm.trades.outlook * min(1.0, games / 10)
    return before * (1 - weight) + pct * weight


def player_points(office: FrontOffice, p: Pro) -> float:
    """A player's worth to a club trading for him, his contract with him."""
    t = office.defs.trades
    c = p.contract
    if c is None:
        return 0.0
    age = office.age(p)
    cap = office.defs.cap
    left = c.years_left(office.year)
    total = 0.0
    for k in range(t.years):
        year = office.year + k
        play = deals.market_share(p.position, p.overall, p.potential, age + k, office.defs)
        weight = 0.88 ** k
        if k < left:
            season = office.rest if k == 0 else 1.0
            total += weight * season * (play - t.cost * c.base_in(year) / cap.cap(year))
        elif k == left:  # his next deal: the club that has him signs him more easily
            total += weight * t.resign_years * play * (1 - t.cost)
            break
    return total * t.points


def _wanted(office: FrontOffice, team: int, p: Pro) -> float:
    """How a club's need changes a player's worth to it."""
    ahead = gain(office, team, p)
    return 1.0 + office.defs.trades.need * max(-1.0, min(1.0, ahead / 6.0))


def _as_pick(office: FrontOffice, points: float) -> str:
    """"a 3rd-round pick": the round of a pick worth about ``points``."""
    best = min(range(1, 8), key=lambda r: abs(slot_points(office, (r - 1) * TEAMS + 16) - points))
    return f"a {({1: '1st', 2: '2nd', 3: '3rd'}.get(best, f'{best}th'))}-round pick"


def evaluate_trade(office: FrontOffice, offer: Trade) -> TradeAnswer:
    """Whether ``offer.other`` would take the offer from ``offer.team``, and what it says."""
    d = office.defs
    club = office.name(offer.other)
    verdict = office.propose(offer)
    if not verdict.ok:
        return TradeAnswer(False, _sentence(verdict.reason or "that can't be done"), 0.0, 0.0)
    if office.acting is not None:
        return _answer_user(office, offer, club)
    gives = gets = 0.0
    for i in offer.other_players:
        p = office.pros[i]
        starter = office.depth(offer.other, p.position)[0].id == p.id
        if p.position == "QB" and starter and p.overall >= d.trades.refuse_star:
            return TradeAnswer(False, f"The {club} won't talk about {p.name}.", 0.0, 0.0)
        left = sum(q.slot == ACTIVE and q.injury_weeks == 0 and q.id not in offer.other_players
                   for q in office.depth(offer.other, p.position))
        left += sum(office.pros[j].position == p.position for j in offer.players)
        if not office.offseason and left < d.roster.thin[p.position]:
            return TradeAnswer(False, f"The {club} would be short at his position without "
                                      f"{p.name}.", 0.0, 0.0)
        worth = max(0.0, player_points(office, p))
        # A man who starts for them costs more; one stuck behind others, less.
        others = [q for q in office.depth(offer.other, p.position) if q.id != p.id]
        n = max(1, d.starters[p.position])
        next_up = others[n - 1].overall if len(others) >= n else 60
        gives += worth * (1.0 + d.trades.need * max(-1.0, min(1.0, (p.overall - next_up) / 8.0)))
    for i in offer.players:
        p = office.pros[i]
        points = player_points(office, p)
        gets += points * _wanted(office, offer.other, p) if points > 0 else points
    gives += sum(pick_points(office, office.picks[k]) for k in offer.other_picks)
    gets += sum(pick_points(office, office.picks[k]) for k in offer.picks)
    short = gives * (1 + d.trades.margin) - gets
    if short > 0:
        if gets <= 0.35 * gives:
            return TradeAnswer(False, f"The {club} aren't interested: that is far from enough.",
                               gets, gives)
        return TradeAnswer(False, f"The {club} want more: about {_as_pick(office, short)} on top.",
                           gets, gives)
    return TradeAnswer(True, f"The {club} accept.", gets, gives)


def short_side(office: FrontOffice, offer: Trade) -> str | None:
    """A player the other club can't let go: its star quarterback, or in the season the last
    healthy men at a position."""
    d = office.defs
    club = office.name(offer.other)
    for i in offer.other_players:
        p = office.pros[i]
        starter = office.depth(offer.other, p.position)[0].id == p.id
        if p.position == "QB" and starter and p.overall >= d.trades.refuse_star:
            return f"The {club} won't talk about {p.name}."
        left = sum(q.slot == ACTIVE and q.injury_weeks == 0 and q.id not in offer.other_players
                   for q in office.depth(offer.other, p.position))
        left += sum(office.pros[j].position == p.position for j in offer.players)
        if not office.offseason and left < d.roster.thin[p.position]:
            return f"The {club} would be short at his position without {p.name}."
    return None


def user_sends(office: FrontOffice, other: int, p: Pro) -> float:
    """What a player of the user's is worth to ``other`` in his trades."""
    if p.id in office.fresh:
        return min(0.0, player_points(office, p))
    points = player_points(office, p)
    return points * min(1.0, _wanted(office, other, p)) if points > 0 else points


def user_gets(office: FrontOffice, other: int, p: Pro) -> float:
    """What ``other`` wants for a player of its in the user's trades."""
    d = office.defs
    others = [q for q in office.depth(other, p.position) if q.id != p.id]
    n = max(1, d.starters[p.position])
    next_up = others[n - 1].overall if len(others) >= n else 60
    edge = max(0.0, min(1.0, (p.overall - next_up) / 8.0))
    return max(0.0, player_points(office, p)) * (1.0 + d.trades.need * edge)


def together(office: FrontOffice, worth: Sequence[float]) -> float:
    """What the user's pieces come to: many small ones less than their sum, and only the best few
    count."""
    s = office.gm.trades.stack
    best = sorted((v for v in worth if v > 0), reverse=True)[: office.gm.trades.pieces]
    good = sum(v ** s for v in best) ** (1 / s)
    return float(good) + sum(v for v in worth if v < 0)


def _answer_user(office: FrontOffice, offer: Trade, club: str) -> TradeAnswer:
    no = short_side(office, offer)
    if no is not None:
        return TradeAnswer(False, no, 0.0, 0.0)
    if not office.offseason:
        for i in offer.players:
            p = office.pros[i]
            if p.injury_weeks >= office.gm.trades.hurt:
                return TradeAnswer(False, f"The {club} won't take {p.name} while he is out for "
                                          f"{p.injury_weeks} weeks.", 0.0, 0.0)
    gives = sum(user_gets(office, offer.other, office.pros[i]) for i in offer.other_players) \
        + sum(pick_points(office, office.picks[k]) for k in offer.other_picks)
    gets = together(office, [user_sends(office, offer.other, office.pros[i])
                             for i in offer.players]
                    + [pick_points(office, office.picks[k]) for k in offer.picks])
    short = gives * (1 + office.defs.trades.margin) - gets
    if short <= 0:
        return TradeAnswer(True, f"The {club} accept.", gets, gives)
    new = [office.pros[i].name for i in offer.players if i in office.fresh]
    if gets <= 0.35 * gives:
        why = f" {' and '.join(new)} only just signed: any club could have had him." if new else ""
        return TradeAnswer(False, f"The {club} aren't interested: that is far from enough.{why}",
                           gets, gives)
    return TradeAnswer(False, f"The {club} want more: about {_as_pick(office, short)} on top.",
                       gets, gives)


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


# --- The AI's trades ------------------------------------------------------------------------------


def _package(office: FrontOffice, team: int, points: float) -> tuple[int, ...] | None:
    """One or two of a club's picks worth ``points``, or a little more."""
    held = sorted((k for k in office.picks.values() if k.team == team and k.player is None
                   and k.year <= office.year + 1
                   and (k.year > office.year or office.meta.get("drafted") != office.year)),
                  key=lambda k: k.id)
    worth = [(pick_points(office, k), k) for k in held]
    best: tuple[float, tuple[int, ...]] | None = None
    for i, (a, k) in enumerate(worth):
        if points <= a <= points * 1.25 + 60 and (best is None or a < best[0]):
            best = (a, (k.id,))
        for b, other in worth[i + 1:]:
            if points <= a + b <= points * 1.15 + 40 and (best is None or a + b < best[0]):
                best = (a + b, (k.id, other.id))
    return None if best is None else best[1]


def ai_trades(office: FrontOffice, count: int, tag: str, user: int | None = None,
              on_trade: Callable[[Trade, Pro], None] | None = None) -> int:
    """About ``count`` trades between AI clubs: a club going nowhere, or with a good player behind a
    better one, sells him for picks to the club he helps most. ``tag`` names the random stream."""
    t = office.defs.trades
    rng = derive_random(office.seed, "nfl-trades", office.year, tag)
    deadline = not office.offseason
    everyone = clubs(office, user)
    goal = max(0, round(count * uniform(rng, 0.75, 1.25)))
    done = 0
    dealt: set[int] = set()
    busy: Counter[int] = Counter()  # each club's trades this time
    for _ in range(t.attempts):
        if done >= goal:
            break
        seller = everyone[min(len(everyone) - 1, int(rng.random() * len(everyone)))]
        which, luck = rng.random(), rng.random()
        if busy[seller] >= t.each:
            continue
        poor = winning(office, seller) < 0.45
        found = []
        for i in sorted(office.rosters[seller]):
            p = office.pros[i]
            if p.contract is None or p.contract.kind in ("practice", "tag") or i in dealt \
                    or p.slot != ACTIVE or p.injury_weeks > 0 \
                    or p.position in ("K", "P", "LS", "FB"):
                continue
            n = max(1, office.defs.starters[p.position])
            rank = office.depth(seller, p.position).index(p)
            blocked = rank >= n and p.overall >= 74
            fading = poor and office.age(p) >= 27 and p.overall >= 77
            if (blocked or fading) and not (p.position == "QB" and rank == 0):
                found.append(p)
        if not found:
            continue
        p = found[min(len(found) - 1, int(which * len(found)))]
        points = player_points(office, p)
        if points < t.min_value or points > 0.8 * t.top:
            continue
        buyers = []
        for b in everyone:
            if b == seller or busy[b] >= t.each or (deadline and winning(office, b) < 0.45):
                continue
            ahead = gain(office, b, p)
            if ahead >= 2:
                buyers.append((-(ahead + 4 * winning(office, b)), b))
        if not buyers:
            continue
        buyers.sort()
        buyer = buyers[min(len(buyers) - 1, int(luck * min(4, len(buyers))))][1]
        n = max(1, office.defs.starters[p.position])
        others = [q for q in office.depth(seller, p.position) if q.id != p.id]
        next_up = others[n - 1].overall if len(others) >= n else 60
        asks = points * (1.0 + t.margin) * (1.0 + t.need * max(-1.0, min(1.0, (p.overall - next_up)
                                                                        / 8.0)))
        if asks > points * _wanted(office, buyer, p) * 1.1:
            continue
        picks = _package(office, buyer, asks)
        if picks is None:
            continue
        offer = Trade(buyer, seller, picks=picks, other_players=(p.id,))
        full = len(office.active(buyer)) >= office.roster_limit()
        spare = spare_man(office, buyer, p.position) if full else None
        office.overbook = 1 if spare is not None else 0  # he makes room when the trade is made
        made = evaluate_trade(office, offer).ok and office.try_apply(offer)
        office.overbook = 0
        if made:
            if spare is not None:
                office.apply(Release(buyer, spare.id))
            dealt.add(p.id)
            busy.update((buyer, seller))
            done += 1
            if on_trade is not None:
                on_trade(offer, p)
    return done


def move_up(office: FrontOffice, on_clock: Pick, buyers: Sequence[int]) -> bool:
    """On draft day: the first of ``buyers`` (clubs picking a little later) that can pay for the
    pick on the clock with its own next pick and a little more gets it."""
    price = pick_points(office, on_clock)
    for b in buyers:
        held = sorted((k for k in office.picks.values()
                       if k.team == b and k.player is None and k.year <= on_clock.year + 1),
                      key=lambda k: (k.year, k.overall or 0, k.id))
        if not held or held[0].overall is None or on_clock.overall is None \
                or held[0].overall <= on_clock.overall:
            continue
        rest = price * (1 + office.defs.trades.margin) - pick_points(office, held[0])
        extra = [(pick_points(office, k), k.id) for k in held[1:]
                 if rest <= pick_points(office, k) <= rest * 1.5 + 80]
        if not extra:
            continue
        offer = Trade(b, on_clock.team, picks=(held[0].id, min(extra)[1]),
                      other_picks=(on_clock.id,))
        if office.try_apply(offer):
            return True
    return False


def describe(office: FrontOffice, trade: Trade, p: Pro) -> tuple[str, str]:
    """The news story of a trade for a player: (headline, body)."""
    buyer, seller = office.teams.by_id[trade.team], office.teams.by_id[trade.other]
    price = " and ".join(a["text"] for a in office.assets((), trade.picks))
    deal = p.contract
    owed = "" if deal is None else (f" His deal runs through {deal.end} at "
                                    f"{money(deal.average)} a year.")
    return (f"The {buyer.nickname} trade for {p.position} {p.name}",
            f"The {seller.name} send him to {buyer.school} for {price}.{owed}")


def worth_words(office: FrontOffice, points: float) -> str:
    """Roughly what something is worth in a trade, as a pick: "a 3rd-round pick"."""
    if points < office.defs.trades.min_value:
        return "little"
    if points >= 1.15 * slot_points(office, 1):
        return "more than the first pick"
    if points >= slot_points(office, 5):
        return "a top-5 pick"
    return _as_pick(office, points)
