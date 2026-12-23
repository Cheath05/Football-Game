"""The AI clubs' contracts (docs/NFL.md, N3), each step through the office's actions
(nfl/office.py), so a club plays by the same rules a user's does. ``user`` is a club whose moves are
the user's own: the AI leaves it alone (None: there is none, or his assistant acts for it). Each
step is a function of one club (``options_of``, ``resign_of``, ...), which the user's assistant
calls for his club alone (nfl/gm.py).

In date order: ``options`` and ``resign`` (February), ``tags`` (by the tag window's end), then the
new league year (``open_league_year``: contracts run out, unused room carries over, clubs over the
cap come under it), ``wave`` (free agency), and ``extend`` (stars, in August).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from cfbcoach.core.rng import derive_random, normal
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl.contracts import Terms, usual_terms
from cfbcoach.nfl.office import (
    PRACTICE,
    FranchiseTag,
    FrontOffice,
    PickUpOption,
    Pro,
    Refused,
    Release,
    ReSign,
    Restructure,
    Sign,
)

REPLACEMENT = 60  # the overall anyone can find on the street


@dataclass(frozen=True, slots=True)
class Offer:
    """A club's offer to a free agent in a wave (the user's come in as these)."""
    team: int
    player: int
    terms: Terms


@dataclass(frozen=True, slots=True)
class Outcome:
    """How one of the user's offers went in a wave."""
    player: int
    result: str  # signed, lost (to ``team``), refused (too little), blocked (``reason``)
    team: int | None = None
    average: int | None = None
    reason: str = ""


def clubs(office: FrontOffice, user: int | None) -> list[int]:
    """The AI's clubs, in a fixed order."""
    return [t for t in sorted(office.rosters) if t != user]


def winning(office: FrontOffice, team: int) -> float:
    """The club's winning percentage last season (.500 before the first)."""
    return float((office.meta.get("pct") or {}).get(str(team), 0.5))


def saving(office: FrontOffice, team: int) -> int:
    """The cap room the club keeps in hand: some always, and more for a club that is saving (for
    three years at a time), which is what spreads the league's payrolls."""
    f = office.defs.free_agency
    key = office.teams.by_id[team].key
    roll = derive_random(office.seed, "nfl-thrift", key, office.year // 3).random()
    return round((f.reserve + f.thrift * roll ** 2) * office.defs.cap.cap(office.year))


def gain(office: FrontOffice, team: int, p: Pro, *, signed_for: int | None = None) -> float:
    """How much better he is than the last man the club would start without him. ``signed_for``:
    count only teammates under contract that year."""
    n = max(1, office.defs.starters[p.position])
    others = [q for q in office.depth(team, p.position) if q.id != p.id and q.slot != PRACTICE
              and (signed_for is None or (q.contract is not None and q.contract.end >= signed_for))]
    floor = others[n - 1].overall if len(others) >= n else REPLACEMENT
    return p.overall - max(REPLACEMENT, floor)


def _deal(office: FrontOffice, p: Pro, average: int, season: int, *what: object) -> Terms:
    roll = derive_random(office.seed, "nfl-terms", season, p.key, *what).random()
    return usual_terms(p.position, office.age(p) + season - office.year, average, season, roll,
                       office.defs)


# --- Before free agency ---------------------------------------------------------------------------


def options(office: FrontOffice, user: int | None = None) -> int:
    """First-rounders' fifth-year options, picked up when he is worth most of the price."""
    return sum(options_of(office, team) for team in clubs(office, user))


def option_due(office: FrontOffice, p: Pro) -> bool:
    """Whether his club decides on his fifth-year option this winter."""
    c = p.contract
    return not (c is None or c.kind != "rookie" or c.pick is None or c.pick > 32
                or c.years != office.defs.rookies.years or c.years_left(office.year) != 2)


def options_of(office: FrontOffice, team: int) -> int:
    done = 0
    for i in sorted(office.rosters[team]):
        p = office.pros[i]
        if option_due(office, p) and office.market(p, office.year + 2) \
                >= 0.8 * office.option_price(p.position):
            done += office.try_apply(PickUpOption(team, i))
    return done


def coming_room(office: FrontOffice, team: int) -> int:
    """The room the club should have next league year, once it has filled its roster."""
    year = office.year + 1
    d = office.defs
    cap = d.cap.cap(year)
    carried = min(max(0, office.room(team)), round(d.cap.rollover_max * cap))
    signed = sum(1 for i in office.rosters[team] if (c := office.pros[i].contract) is not None
                 and c.end >= year)
    fill = max(0, d.cap.top - signed) * deals.minimum_salary(1, year, d)
    return cap + carried - office.committed(team, year) - fill


def expiring(office: FrontOffice, team: int) -> list[Pro]:
    """The club's players in the last season of their deals, the most valuable first."""
    found = [p for i in office.rosters[team] if (p := office.pros[i]).contract is not None
             and p.contract is not None and p.contract.end == office.year
             and p.contract.kind != "practice"]
    return sorted(found, key=lambda p: (-office.share(p), -p.overall, p.id))


def keenness(office: FrontOffice, team: int, p: Pro) -> float:
    """How likely the club is to want him back (0-1): better than who would play instead, and
    not old."""
    r = office.defs.resign
    ahead = gain(office, team, p, signed_for=office.year + 1)
    late = max(0, office.age(p) + 1 - 29) if p.position not in ("QB", "K", "P", "LS") else 0
    return max(0.0, min(0.95, r.keep + r.need * min(8.0, max(-10.0, ahead)) - r.age * late))


def resign(office: FrontOffice, user: int | None = None) -> int:
    """Clubs keep some of their own before free agency."""
    return sum(resign_of(office, team) for team in clubs(office, user))


def resign_of(office: FrontOffice, team: int) -> int:
    done = 0
    d = office.defs
    room = coming_room(office, team) - saving(office, team)
    for p in expiring(office, team):
        if office.share(p) <= 0:
            continue
        rng = derive_random(office.seed, "nfl-resign", office.year, p.key)
        wants, mood = rng.random(), normal(rng, 1.0, 0.05)
        if wants >= keenness(office, team, p):
            continue
        average = max(office.ask(p), round(office.market(p, office.year + 1) * mood))
        terms = _deal(office, p, average, office.year + 1, "resign")
        hit = deals.veteran(p.id, team, terms, start=office.year + 1, signed="",
                            years_pro=p.years_pro + 1, defs=d).hit(office.year + 1)
        if hit > room:
            continue
        if office.try_apply(ReSign(team, p.id, terms)):
            room -= hit
            done += 1
    return done


def tags(office: FrontOffice, user: int | None = None) -> int:
    """The franchise tag, for a star a club couldn't sign."""
    return sum(tag_of(office, team) for team in clubs(office, user))


def tag_of(office: FrontOffice, team: int) -> int:
    r = office.defs.resign
    for p in expiring(office, team):
        if p.overall < r.tag_overall or p.position in ("K", "P", "LS", "FB"):
            continue
        price = office.tag_price(p.position)
        roll = derive_random(office.seed, "nfl-tag", office.year, p.key).random()
        if office.market(p, office.year + 1) < r.tag_value * price or roll >= r.tag_chance \
                or price > coming_room(office, team):
            continue
        if office.try_apply(FranchiseTag(team, p.id)):
            return 1
    return 0


# --- The new league year --------------------------------------------------------------------------


def open_league_year(office: FrontOffice, user: int | None = None) -> None:
    """The league year turns: unused room carries over (to a limit), contracts that are up make
    free agents, clubs keep their young minimum players, the draft three years out opens, and
    clubs over the new cap come under it."""
    d = office.defs
    old = office.year
    unused = {t: max(0, office.room(t)) for t in office.rosters}
    office.year = old + 1
    office.offseason = True
    office.week = 0
    office.ask_level = 1.0
    office.rerated()
    last: dict[str, int] = {}
    up: list[tuple[int, Pro]] = []
    for team in sorted(office.rosters):
        for i in sorted(office.rosters[team]):
            p = office.pros[i]
            if p.slot != "active":
                office.set_slot(p, "active")
            if p.contract is None or p.contract.end < office.year:
                office.expire(p)
                last[str(p.id)] = team
                up.append((team, p))
    office.meta["last_team"] = last
    cap = d.cap.cap(office.year)
    for team in sorted(office.rosters):
        office.set_cap(team, office.year, min(unused[team], round(d.cap.rollover_max * cap)))
    for original in sorted(office.rosters):
        for rnd in range(1, d.draft.rounds + 1):
            office.add_pick(year=office.year + d.draft.future_years, rnd=rnd, original=original)
    casualties(office, user)
    comply(office, user)
    # Exclusive rights and futures deals: young players on the minimum mostly stay.
    for team, p in up:
        if team == user or p.years_pro >= 3 or office.share(p) > 0.004:
            continue
        ahead = sum(q.overall >= p.overall for q in office.depth(team, p.position))
        roll = derive_random(office.seed, "nfl-rights", office.year, p.key).random()
        if ahead < d.roster.camp[p.position] - 2 and roll < 0.7:
            office.try_apply(Sign(team, p.id))


def _worth(office: FrontOffice, p: Pro) -> int:
    """What he is worth over what he costs this year (negative: a cap casualty)."""
    assert p.contract is not None
    return office.market(p) - p.contract.hit(office.year)


def _core(office: FrontOffice, p: Pro) -> bool:
    """One of the players a club builds on, let go only when nothing else will do."""
    return p.overall >= office.defs.resign.extend_overall and office.age(p) <= 33


def casualties(office: FrontOffice, user: int | None = None) -> int:
    """March's cuts: veterans who cost far more than they are worth, where a cut saves money."""
    d = office.defs
    over = round(d.resign.cut_over * d.cap.cap(office.year))
    done = 0
    for team in clubs(office, user):
        for i in sorted(office.rosters[team]):
            p = office.pros[i]
            if p.contract is None or _core(office, p) or _worth(office, p) > -over:
                continue
            saves = -office.propose(Release(team, i)).cap_change
            if saves >= d.resign.cut_saves * p.contract.hit(office.year):
                done += office.try_apply(Release(team, i))
    return done


def comply(office: FrontOffice, user: int | None = None, slack: float = 0.0) -> int:
    """Clubs over the cap restructure their best players' deals and let go of those who cost far
    more than they are worth, until they fit with ``slack`` (a share of the cap) to spare."""
    want = round(slack * office.defs.cap.cap(office.year))
    return sum(fit_under(office, team, want) for team in clubs(office, user))


def fit_under(office: FrontOffice, team: int, want: int = 0) -> int:
    """One club's way under the cap, with ``want`` dollars to spare (``comply``)."""
    moves = 0
    for _ in range(60):
        if office.room(team) >= want:
            break
        roster = [p for i in sorted(office.rosters[team]) if (p := office.pros[i]).contract]
        # The worst deals first: a cut that saves money and wastes little. Its best players are
        # let go only when nothing else will do.
        cuts: list[tuple[float, int, Pro]] = []
        core = {p.id for p in roster if _core(office, p)}
        for p in roster:
            if p.id in core:
                continue
            v = office.propose(Release(team, p.id))
            if v.cap_change < -500_000 and _worth(office, p) < 0:
                cuts.append((_worth(office, p) + 0.5 * v.dead_money, p.id, p))
        keep = _to_restructure(office, team, 78, 4_000_000)
        if cuts and min(cuts)[0] < -1_500_000:
            done = office.try_apply(Release(team, min(cuts)[2].id))
        elif keep:
            done = office.try_apply(Restructure(team, keep[0].id))
        elif cuts:
            done = office.try_apply(Release(team, min(cuts)[2].id))
        else:
            saves = sorted((p.id in core, p.overall, p.id) for p in roster
                           if office.propose(Release(team, p.id)).cap_change < 0)
            done = bool(saves) and office.try_apply(Release(team, saves[0][2]))
        if not done:
            break
        moves += 1
    return moves


def _to_restructure(office: FrontOffice, team: int, overall: int, base: int) -> list[Pro]:
    """Its players whose salary this year could become bonus, the biggest first."""
    found = [p for i in sorted(office.rosters[team]) if (p := office.pros[i]).contract is not None
             and p.contract.years_left(office.year) >= 2 and office.age(p) <= 33
             and p.overall >= overall and p.contract.base_in(office.year) > base]
    return sorted(found, key=lambda p: (-(p.contract.base_in(office.year) if p.contract else 0),
                                        p.id))


def make_room(office: FrontOffice, team: int, want: int) -> int:
    """In the season, a club short of players restructures deals until it can pay for ``want``."""
    moves = 0
    for p in _to_restructure(office, team, 0, office.defs.roster.help):
        if office.room(team) >= want:
            break
        moves += office.try_apply(Restructure(team, p.id))
    return moves


# --- Free agency ----------------------------------------------------------------------------------


def _bid(office: FrontOffice, team: int, p: Pro, ask: int, base: int) -> float:
    """What a club would pay a year (0: not interested)."""
    f = office.defs.free_agency
    ahead = gain(office, team, p)
    if ahead < f.min_gain:
        return 0.0
    lift = 0.94 + f.gain * min(6.0, ahead)
    noise = normal(derive_random(office.seed, "nfl-bid", office.year, team, p.key), 0.0, f.noise)
    return base * max(f.bid[0], min(f.bid[1], lift + noise))


def budgets(office: FrontOffice, number: int, user: int | None = None) -> dict[int, int]:
    """What each AI club may spend in a wave."""
    spend = office.defs.free_agency.waves[number].spend
    return {t: round(max(0, office.room(t) - saving(office, t)) * spend)
            for t in clubs(office, user)}


def liking(office: FrontOffice, team: int, average: float) -> float:
    """What an offer is worth to a player: its money, and a little for a club that wins."""
    return average * (1 + office.defs.free_agency.winning * (winning(office, team) - 0.5) * 2)


def interest(office: FrontOffice, number: int, p: Pro, budget: dict[int, int]
             ) -> list[tuple[float, int, int]]:
    """The AI clubs that would bid for him as a wave begins: (what each bid is worth to him, the
    club, its average a year), the best first."""
    d = office.defs
    ask = office.ask(p)
    base = max(ask, round(office.market(p) * d.free_agency.waves[number].ask))
    most = max(ask, round(d.market.most * d.market.top_share[p.position] * d.cap.cap(office.year)))
    found = []
    for t, left in budget.items():
        if left < ask * 0.55:
            continue
        bid = min(most, _bid(office, t, p, ask, base))
        if bid >= ask:
            found.append((liking(office, t, bid), t, round(bid)))
    return sorted(found, key=lambda b: (-b[0], b[1]))


def wave(office: FrontOffice, number: int, user: int | None = None,
         offers: Sequence[Offer] = (), told: Callable[[Outcome], None] | None = None) -> int:
    """One wave of free agency: the best players left take their best offer, richest market first.
    A user's ``offers`` stand beside the clubs' bids; ``told`` hears how each went. Returns how
    many signed."""
    d = office.defs
    f = d.free_agency
    w = f.waves[number]
    office.ask_level = w.ask
    cap = d.cap.cap(office.year)
    budget = budgets(office, number, user)
    say = told or (lambda _: None)
    signed = dict.fromkeys(budget, 0)
    mine: dict[int, Offer] = {o.player: o for o in offers}
    pool = sorted((p for i in office.free if (p := office.pros[i]) and i not in office.waivers
                   and (office.share(p) >= max(w.share, 0.0005) or i in mine)),
                  key=lambda p: (-office.share(p), -p.overall, p.id))
    done = 0
    for p in pool:
        ask = office.ask(p)
        base = max(ask, round(office.market(p) * w.ask))
        most = max(ask, round(d.market.most * d.market.top_share[p.position] * cap))
        best: tuple[float, int, int] | None = None  # (what it is worth to him, team, average)
        for t, left in budget.items():
            if signed[t] >= f.signings or left < ask * 0.55:
                continue
            bid = min(most, _bid(office, t, p, ask, base))
            if bid < ask:
                continue
            liked = bid * (1 + f.winning * (winning(office, t) - 0.5) * 2)
            if best is None or liked > best[0] or (liked == best[0] and t < best[1]):
                best = (liked, t, round(bid))
        offer = mine.get(p.id)
        if offer is not None:
            how = _hear(office, offer, p, best)
            say(how)
            if how.result == "signed":
                done += 1
                continue
        if best is None:
            continue
        team, average = best[1], best[2]
        terms = _deal(office, p, average, office.year, "free-agent")
        before = office.used(team)
        room = d.free_agency.carry + 5 - len(office.rosters[team])
        if room <= 0 or office.committed(team, office.year + 1) > cap * 1.0 and terms.years > 1:
            terms = Terms(1, average, terms.bonus_share, terms.guaranteed_share)
        try:
            office.apply(Sign(team, p.id, terms))
        except Refused:
            continue
        budget[team] -= max(0, office.used(team) - before)
        signed[team] += 1
        done += 1
    return done


def _hear(office: FrontOffice, offer: Offer, p: Pro,
          best: tuple[float, int, int] | None) -> Outcome:
    """The user's offer to ``p`` beside the ``best`` of the AI clubs': he signs, or why not."""
    acting, office.acting, office.hearing = office.acting, offer.team, True
    try:
        verdict = office.propose(Sign(offer.team, p.id, offer.terms))
        if not verdict.ok:
            short = offer.terms.average < office.wants(p, offer.terms)
            return Outcome(p.id, "refused" if short else "blocked",
                           best[1] if best is not None else None,
                           best[2] if best is not None else None, verdict.reason or "")
        if best is not None and liking(office, offer.team, offer.terms.average) < best[0]:
            return Outcome(p.id, "lost", best[1], best[2])
        office.apply(Sign(offer.team, p.id, offer.terms))
        return Outcome(p.id, "signed", offer.team, offer.terms.average)
    finally:
        office.acting, office.hearing = acting, False


def extend(office: FrontOffice, user: int | None = None) -> int:
    """Stars going into the last season of their deals get new ones in August."""
    return sum(extend_of(office, team) for team in clubs(office, user))


def extend_of(office: FrontOffice, team: int) -> int:
    r = office.defs.resign
    done = 0
    room = coming_room(office, team) - 2 * saving(office, team)
    for p in expiring(office, team)[:4]:
        if p.overall < r.extend_overall or office.age(p) > 30:
            continue
        rng = derive_random(office.seed, "nfl-extend", office.year, p.key)
        if rng.random() >= r.extend:
            continue
        average = max(office.ask(p), round(office.market(p, office.year + 1)
                                           * normal(rng, 1.0, 0.05)))
        terms = _deal(office, p, average, office.year + 1, "extend")
        hit = round(average * 0.8)
        if hit <= room and office.try_apply(ReSign(team, p.id, terms)):
            room -= hit
            done += 1
    return done
