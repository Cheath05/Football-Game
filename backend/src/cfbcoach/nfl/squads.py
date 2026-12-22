"""The AI clubs' rosters (docs/NFL.md, N3): filling up for camp, the final cutdown to 53 with waiver
claims and practice squads, and the season's week-to-week moves (injured reserve, players promoted
or signed where a club is thin). ``user``: a club the AI leaves alone.
"""

from collections import Counter

from cfbcoach.nfl.market import clubs, comply, make_room, winning
from cfbcoach.nfl.office import (
    ACTIVE,
    PRACTICE,
    RESERVE,
    Activate,
    Claim,
    FrontOffice,
    InjuredReserve,
    PracticeSquad,
    Pro,
    Promote,
    Release,
    Sign,
)


def keep_score(office: FrontOffice, p: Pro) -> float:
    """What a club weighs when it cuts: how good he is, and for the young, how good he may be."""
    youth = office.defs.roster.youth if office.age(p) < 27 else 0.0
    return p.overall + youth * min(12, max(0, p.potential - p.overall))


def worst_first(office: FrontOffice) -> list[int]:
    """The clubs by last season's record, the worst first (the waiver order)."""
    return sorted(office.rosters, key=lambda t: (winning(office, t), t))


def _pool(office: FrontOffice) -> dict[str, list[Pro]]:
    """Free agents by position, the best to keep first."""
    out: dict[str, list[Pro]] = {p: [] for p in office.defs.roster.plan}
    for i in office.free:
        if i not in office.waivers:
            out[office.pros[i].position].append(office.pros[i])
    for found in out.values():
        found.sort(key=lambda p: (-keep_score(office, p), p.id))
    return out


def fill(office: FrontOffice, target: int, user: int | None = None) -> int:
    """Clubs sign the best free agents left for the minimum, a man a round, where they are
    shortest against camp's shape, until they have ``target`` players."""
    camp = office.defs.roster.camp
    pool = _pool(office)
    order = [t for t in worst_first(office) if t != user]
    counts = {t: Counter(office.pros[i].position for i in office.rosters[t]) for t in order}
    done = 0
    while order:
        still: list[int] = []
        for t in order:
            if len(office.rosters[t]) >= target:
                continue
            short = sorted((p for p in camp if counts[t][p] < camp[p] and pool[p]),
                           key=lambda p: (counts[t][p] / camp[p],
                                          -keep_score(office, pool[p][0]), p))
            for position in short:
                man = pool[position].pop(0)
                if office.try_apply(Sign(t, man.id)):
                    counts[t][position] += 1
                    done += 1
                    still.append(t)
                    break
        order = still
    return done


def choose_active(office: FrontOffice, team: int) -> list[Pro]:
    """The 53 a club would keep: its plan at each position, then the best of the rest."""
    r = office.defs.roster
    pros = [office.pros[i] for i in sorted(office.rosters[team])
            if office.pros[i].slot != RESERVE]
    by: dict[str, list[Pro]] = {}
    for p in sorted(pros, key=lambda p: (-keep_score(office, p), p.id)):
        by.setdefault(p.position, []).append(p)
    kept: list[Pro] = []
    rest: list[Pro] = []
    for position, found in by.items():
        # The best by overall always make it: starters aren't cut for a prospect.
        n = r.plan[position]
        starters = sorted(found, key=lambda p: (-p.overall, p.id))[:max(1, (n + 1) // 2)] if n \
            else []
        order = starters + [p for p in found if p not in starters]
        kept += order[:n]
        rest += order[n:r.most[position]]
    rest.sort(key=lambda p: (-keep_score(office, p), p.id))
    return (kept + rest)[: r.active]


def cutdown(office: FrontOffice, user: int | None = None) -> None:
    """The final cutdown: injured reserve, 53 players, waivers in the order of last season's
    records, and the practice squads. The season's cap rule starts (every contract counts)."""
    r = office.defs.roster
    office.offseason = False
    office.week = 0
    office.ask_level = 0.3
    for t in office.rosters:
        office.recount(t)
    mine = clubs(office, user)
    for t in mine:
        for i in sorted(office.rosters[t]):
            p = office.pros[i]
            if p.injury_weeks >= r.ir_weeks and p.slot == ACTIVE:
                office.set_slot(p, RESERVE)
        kept = {p.id for p in choose_active(office, t)}
        for i in sorted(office.rosters[t]):
            if i not in kept and office.pros[i].slot == ACTIVE:
                office.apply(Release(t, i))
    _claims(office, user)
    office.waivers.clear()
    _practice_squads(office, user)
    comply(office, user)
    for t in mine:
        top_up(office, t)


def _claims(office: FrontOffice, user: int | None) -> None:
    """The best players waived, claimed by the first club in line they would help."""
    r = office.defs.roster
    made: Counter[int] = Counter()
    waived = sorted((office.pros[i] for i in office.waivers),
                    key=lambda p: (-keep_score(office, p), p.id))[:60]
    for p in waived:
        for t in worst_first(office):
            if t == user or made[t] >= r.claims:
                continue
            others = [q for q in office.depth(t, p.position) if q.slot == ACTIVE]
            if not others or len(others) < r.plan[p.position]:
                continue
            last = min(others, key=lambda q: (keep_score(office, q), q.id))
            if keep_score(office, p) < keep_score(office, last) + 2:
                continue
            if last.contract is not None and last.contract.average > 4_000_000:
                continue
            contract = office.waivers[p.id]
            if contract.team_id == t:
                continue
            office.apply(Release(t, last.id))
            if office.try_apply(Claim(t, p.id)):
                made[t] += 1
                break


def _practice_squads(office: FrontOffice, user: int | None) -> None:
    """Each club's own cuts first, the young ones, then the best left at any position."""
    r = office.defs.roster
    order = [t for t in worst_first(office) if t != user]
    counts: dict[int, Counter[str]] = {t: Counter() for t in order}
    size = dict.fromkeys(order, 0)
    for t in order:
        for i in office.rosters[t]:
            if office.pros[i].slot == PRACTICE:
                counts[t][office.pros[i].position] += 1
                size[t] += 1
    pool = _pool(office)
    most = {p: max(1, round(n / 3)) for p, n in r.most.items()}
    ranked = sorted((p for found in pool.values() for p in found
                     if p.position not in ("K", "P", "LS", "FB")),
                    key=lambda p: (-(keep_score(office, p) - (3 if p.years_pro > 2 else 0)), p.id))
    taken: set[int] = set()
    while order:
        still = []
        for t in order:
            if size[t] >= r.practice:
                continue
            for p in ranked:
                if p.id in taken or counts[t][p.position] >= most[p.position]:
                    continue
                if office.try_apply(PracticeSquad(t, p.id)):
                    taken.add(p.id)
                    counts[t][p.position] += 1
                    size[t] += 1
                    still.append(t)
                    break
        order = still


def spare_man(office: FrontOffice, team: int, position: str) -> Pro | None:
    """The man a club would let go to make room: the last at a position where it has more than its
    plan, never where it is short."""
    r = office.defs.roster
    active = office.active(team)
    counts = Counter(p.position for p in active)
    found = [p for p in active if p.position != position
             and counts[p.position] > max(r.thin[p.position], r.plan[p.position] - 1)
             and (p.contract is None or p.contract.average < 4_000_000)]
    return min(found, key=lambda p: (keep_score(office, p), p.id), default=None)


def add_at(office: FrontOffice, team: int, position: str, pool: dict[str, list[Pro]]) -> bool:
    """One more healthy player at a position: up from the practice squad, or signed off the
    street."""
    if len(office.active(team)) >= office.roster_limit():
        spare = spare_man(office, team, position)
        if spare is None:
            return False
        office.apply(Release(team, spare.id))
        office.waivers.pop(spare.id, None)
    squad = [p for p in office.depth(team, position) if p.slot == PRACTICE and p.injury_weeks == 0]
    street = next((p for p in pool.get(position, [])
                   if p.team is None and p.injury_weeks == 0), None)
    if squad and (street is None or squad[0].overall >= street.overall - 3):
        return office.try_apply(Promote(team, squad[0].id))
    if street is not None:
        pool[position].remove(street)
        return office.try_apply(Sign(team, street.id))
    return False


def top_up(office: FrontOffice, team: int, pool: dict[str, list[Pro]] | None = None) -> int:
    """The healthy players a club must have at each position, and most of a full roster."""
    r = office.defs.roster
    found = pool if pool is not None else _pool(office)
    done = 0
    short = r.active - len(office.active(team))
    if short > 1:
        done += make_room(office, team, short * r.help)
    for position, need in r.thin.items():
        for _ in range(need):
            healthy = sum(p.slot == ACTIVE and p.injury_weeks == 0
                          for p in office.depth(team, position))
            if healthy >= need or not add_at(office, team, position, found):
                break
            done += 1
    counts = Counter(p.position for p in office.active(team))
    size = sum(counts.values())
    for position in sorted(r.plan, key=lambda p: (counts[p] - r.plan[p], p)):
        if size >= r.active - 1:
            break
        if counts[position] < r.most[position] and add_at(office, team, position, found):
            size += 1
            done += 1
    return done


def week_moves(office: FrontOffice, user: int | None = None, *,
               resting: frozenset[int] = frozenset()) -> int:
    """A week's moves in the season: players back from injured reserve, the badly hurt onto it, and
    help where a club is thin. ``resting``: clubs whose season is over."""
    r = office.defs.roster
    pool = _pool(office)
    done = 0
    for t in clubs(office, user):
        if t in resting:
            continue
        for i in sorted(office.rosters[t]):
            p = office.pros[i]
            if p.slot == ACTIVE and p.injury_weeks >= r.ir_weeks:
                done += office.try_apply(InjuredReserve(t, i))
        for i in sorted(office.rosters[t]):
            p = office.pros[i]
            if p.slot != RESERVE or p.injury_weeks > 0:
                continue
            if len(office.active(t)) >= r.active:
                spare = spare_man(office, t, "")
                if spare is None or keep_score(office, spare) >= keep_score(office, p):
                    continue
                office.apply(Release(t, spare.id))
                office.waivers.pop(spare.id, None)
            done += office.try_apply(Activate(t, i))
        done += top_up(office, t, pool)
        squad = sum(office.pros[i].slot == PRACTICE for i in office.rosters[t])
        if squad < r.practice - 4:
            for position in sorted(r.plan, key=lambda p: (-r.plan[p], p)):
                if squad >= r.practice - 1:
                    break
                man = next((p for p in pool[position] if p.team is None), None)
                if man is not None and position not in ("K", "P", "LS", "FB") \
                        and office.try_apply(PracticeSquad(t, man.id)):
                    pool[position].remove(man)
                    squad += 1
                    done += 1
    office.waivers.clear()
    return done
