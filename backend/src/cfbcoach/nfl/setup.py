"""The front office of a league that has none (docs/NFL.md, N3): a new world, or a career from
before it (``ensure_front_office``, once). Every player under contract, the next drafts' picks, each
club's cap, and, for a career met in mid-season, its 53, practice squad and injured reserve.

**The contracts** are made up from front_office.yaml's market, never copied from anywhere: a
player's first years on the rookie scale at the slot his class's order gives him (undrafted past the
last pick), the others on veteran deals signed up to a few seasons ago at the market of that day.
Then each club's books are brought to its own cap room, drawn for the club: veterans' deals shrink
on a roster too dear for its cap, and a cheap roster's books hold dead money from players gone
before the career began.

Streams: ``nfl-contract`` (a player's), ``nfl-books`` (a club's).
"""

import math
from dataclasses import dataclass, replace
from datetime import date

from sqlalchemy import Connection

from cfbcoach.core.rng import derive_random, normal, randint, uniform
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.careers import levels
from cfbcoach.nfl.contracts import Contract, usual_terms
from cfbcoach.nfl.office import PRACTICE, RESERVE, FrontOffice, Pro, read_meta
from cfbcoach.nfl.squads import choose_active
from cfbcoach.nfl.teams import has_nfl, load_nfl_teams


@dataclass(frozen=True, slots=True)
class _Deal:
    """How a veteran's deal came about: kept so a club's books can be scaled."""
    p: Pro
    average: int
    start: int
    roll: float


def ensure_front_office(conn: Connection, *, seed: int, season: int, day: date,
                        played: bool = False) -> bool:
    """Give the league a front office when it has none. ``played``: the season is under way (or
    over), so the rosters are the season's. True when something was written (not committed)."""
    if read_meta(conn) or not has_nfl(conn):
        return False
    office = FrontOffice.load(conn, seed=seed, season=season, day=day,
                              teams=load_nfl_teams(conn, season))
    if not office.pros:
        return False
    office.year = season
    office.offseason = True
    rated = [t.overall or 70 for t in office.teams.by_id.values()]
    middle = sum(rated) / len(rated)
    office.meta["pct"] = {str(t.id): round(max(0.15, min(0.85, 0.5 + 0.05 * (
        (t.overall or 70) - middle))), 3) for t in office.teams.by_id.values()}
    make_contracts(office)
    for year in range(season + 1, season + 1 + office.defs.draft.future_years):
        for rnd in range(1, office.defs.draft.rounds + 1):
            for t in sorted(office.rosters):
                office.add_pick(year=year, rnd=rnd, original=t)
    if played:
        settle(office)
    office.meta["levels"] = {p: round(v, 3) for p, v in levels(office).items()}
    office.save(conn)
    return True


# --- Contracts ------------------------------------------------------------------------------------


def _slots(office: FrontOffice, years_pro: int) -> dict[int, int]:
    """A draft class's players by the slot each was probably taken at: by how good he is now, give
    or take."""
    found = [p for p in office.pros.values() if p.years_pro == years_pro]

    def rank(p: Pro) -> float:
        rng = derive_random(office.seed, "nfl-contract", p.key, "slot")
        return -(p.overall + 0.3 * (p.potential - p.overall) + normal(rng, 0.0, 2 + years_pro))

    return {p.id: i for i, p in enumerate(sorted(found, key=lambda p: (rank(p), p.id)), start=1)}


def _rookie_deal(office: FrontOffice, p: Pro, slot: int) -> Contract | None:
    """His rookie deal, while it still runs."""
    d = office.defs
    assert p.team is not None
    start = office.season - p.years_pro
    signed = f"{start}-05-08"
    last_pick = 257
    if slot > last_pick:
        deal = deals.undrafted(p.id, p.team, start=start, signed=signed, defs=d)
    else:
        deal = deals.rookie(p.id, p.team, slot, start=start, signed=signed, defs=d)
        if slot <= 32 and p.years_pro >= d.rookies.years - 1:
            taken = derive_random(office.seed, "nfl-contract", p.key, "option").random()
            if taken < d.generation.option_share:
                share = d.market.top_share[p.position] * d.rookies.option_rate
                price = round(share * d.cap.cap(start + d.rookies.years) / 1000) * 1000
                deal = deals.with_option(deal, price)
    return deal if deal.end >= office.season else None


def _veteran(office: FrontOffice, deal: _Deal, factor: float) -> Contract:
    d = office.defs
    p = deal.p
    assert p.team is not None
    pro_then = max(0, p.years_pro - (office.season - deal.start))
    floor = deals.minimum_salary(pro_then, deal.start, d)
    most = d.market.most * d.market.top_share[p.position] * d.cap.cap(deal.start)
    average = max(floor, round(min(most, deal.average * factor) / 1000) * 1000)
    signed = f"{deal.start}-03-18"
    if average <= floor * 1.05:
        return deals.minimum_deal(p.id, p.team, start=office.season,
                                  signed=f"{office.season}-04-02", years_pro=p.years_pro, defs=d)
    age = office.age(p) - (office.season - deal.start)
    terms = usual_terms(p.position, age, average, deal.start, deal.roll, d)
    least = office.season - deal.start + 1
    if terms.years < least:
        terms = replace(terms, years=least)
    return deals.veteran(p.id, p.team, terms, start=deal.start, signed=signed, years_pro=pro_then,
                         defs=d)


def make_contracts(office: FrontOffice) -> None:
    """A contract for every player on a roster without one, and each club's cap room."""
    d = office.defs
    g = d.generation
    slots = {y: _slots(office, y) for y in range(d.rookies.years + 1)}
    for team in sorted(office.rosters):
        rng = derive_random(office.seed, "nfl-books", office.teams.by_id[team].key, office.season)
        fixed: list[tuple[Pro, Contract]] = []
        vets: list[_Deal] = []
        for i in sorted(office.rosters[team]):
            p = office.pros[i]
            if p.contract is not None:
                continue
            if p.years_pro in slots:
                rookie = _rookie_deal(office, p, slots[p.years_pro][p.id])
                if rookie is not None:
                    fixed.append((p, rookie))
                    continue
            own = derive_random(office.seed, "nfl-contract", p.key)
            ago = min(randint(own, 0, g.signed_ago_max), max(0, p.years_pro - 3))
            start = office.season - ago
            stray = normal(own, 1.0, g.deal_noise) * (1 - g.old_deal_discount) ** ago
            average = round(office.share(p) * d.cap.cap(start) * max(0.5, min(1.4, stray)))
            vets.append(_Deal(p, average, start, own.random()))
        room = max(g.room[0], min(g.room[1], normal(rng, g.room_mean, g.room_sd)))
        cap = d.cap.cap(office.season)
        target = round(cap * (1 - room))

        def total(factor: float, fixed: list[tuple[Pro, Contract]] = fixed,
                  vets: list[_Deal] = vets) -> int:
            """The club's charge (the season's rule: every contract) with its veterans' deals
            scaled."""
            hits = [c.hit(office.season) for _, c in fixed]
            hits += [_veteran(office, v, factor).hit(office.season) for v in vets]
            return sum(sorted(hits, reverse=True)[: d.roster.active]) \
                + round(d.practice_salary * d.cap.scale(office.season)) * d.roster.practice

        low, high = 0.35, g.stretch
        if total(high) <= target:
            factor = high
        else:
            for _ in range(14):
                factor = (low + high) / 2
                low, high = (factor, high) if total(factor) <= target else (low, factor)
            factor = low
        for p, c in fixed:
            office.attach(p, c)
        for v in vets:
            office.attach(v.p, _veteran(office, v, factor))
        office.set_cap(team, office.season, 0)
        spare = target - total(factor)
        if spare > 0:  # a cheap roster: part of its books are players already gone
            dead = min(round(spare * uniform(rng, 0.5, 0.9)), round(g.dead_max * cap))
            if dead >= deals.minimum_salary(0, office.season, office.defs):  # not a few thousand
                office.charge(team, math.floor(dead / 1000) * 1000, "earlier")


# --- A season under way ---------------------------------------------------------------------------


def settle(office: FrontOffice) -> None:
    """The season's rosters for a career met after the final cutdown: injured reserve, the best 53,
    a practice squad of the next 16; anyone past that is let go. Nothing is logged."""
    r = office.defs.roster
    office.offseason = False
    office.ask_level = 0.3
    for team in sorted(office.rosters):
        for p in office.active(team):
            if p.injury_weeks >= r.ir_weeks:
                office.set_slot(p, RESERVE)
        kept = {p.id for p in choose_active(office, team)}
        rest = sorted((p for p in office.active(team) if p.id not in kept),
                      key=lambda p: (-p.overall, p.id))
        for p in rest[: r.practice]:
            office.set_slot(p, PRACTICE)
            office.attach(p, deals.practice(p.id, team, start=office.year,
                                            signed=office.day.isoformat(), defs=office.defs))
        for p in rest[r.practice:]:
            office.detach(p)
        office.recount(team)


def under_way(season: int, day: date) -> bool:
    """Whether ``day`` is past the season's final cutdown and its first game."""
    return day >= nfl_calendar(season).kickoff
