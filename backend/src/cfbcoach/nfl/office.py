"""The NFL's front office (docs/NFL.md, N3): the league's players, contracts, cap, picks and squads
in memory, and every move a club can make.

``FrontOffice.load(conn, ...)`` reads the league once; the moves change it; ``save(conn)`` writes
back what changed (not committed). A move is an **action**, a small frozen dataclass (``Sign``,
``Release``, ``Trade``, ...). ``propose(action)`` answers with a ``Verdict``: whether it can be
done, if not why (a sentence for the page), and what it does to the cap; ``apply(action)`` does it,
or raises ``Refused`` with the same sentence. The AI clubs make their moves through ``apply`` too,
so a rule lives in one place and a user's club plays by it.

**The cap.** A league year is named by its season (the 2027 league year opens in March 2027). From
its opening to the final cutdown (``offseason``) only the 51 highest cap hits count in full (the
others count their bonus money); in the season every contract counts. Dead money and the room
carried over are the club's own (``nfl_dead_money``, ``nfl_cap``).

**Rosters.** Up to 90 in the offseason; in the season 53 active, a practice squad of 16
(``slot`` "practice") and injured reserve ("reserve", not counted in the 53).

**The user's club** (N4b, nfl/gm.py). While the user himself acts, ``acting`` is his club, and a few
rules more hold for it (``leagues/nfl/gm.yaml``), so that nothing can be farmed: what a free agent
or his own player asks (``wants``), players he let go who won't come back that year, bids instead
of signings while free agency's waves are on, no trades after the deadline, no money pushed into
next year beyond what next year's cap can bear, and his cap worked out to the dollar. For the AI's
clubs, and for his own while his assistant acts for it, ``acting`` is None and none of it applies.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from sqlalchemy import Connection, bindparam, delete, func, insert, select, update

from cfbcoach.core.rng import derive_random, normal
from cfbcoach.defs.nfl_front import FrontOfficeDef, interpolate, load_front_office
from cfbcoach.defs.nfl_gm import GmDef, load_gm
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl.contracts import Contract, Terms
from cfbcoach.nfl.tables import (
    nfl_cap,
    nfl_contract,
    nfl_dead_money,
    nfl_pick,
    nfl_player_state,
    nfl_slot,
    nfl_transaction,
)
from cfbcoach.nfl.teams import NflTeams
from cfbcoach.persistence.schema import game_meta, player
from cfbcoach.world.generate import load_generation
from cfbcoach.world.leagues import pro_player
from cfbcoach.world.nfl import FREE_AGENT, age_on, season_day

META_KEY = "nfl-front"
ACTIVE, PRACTICE, RESERVE = "active", "practice", "reserve"
RETIRED = "retired"
WEEKS = 18  # a season's pay weeks


class Refused(Exception):
    """A move that can't be made; the message says why, for the page."""


# --- The league's things --------------------------------------------------------------------------


@dataclass(slots=True)
class Pro:
    id: int
    key: str
    name: str
    position: str
    team: int | None
    overall: int
    potential: int
    trait: str
    born: date
    years_pro: int
    status: str
    jersey: int | None
    slot: str = ACTIVE
    injury_weeks: int = 0
    contract: Contract | None = None


@dataclass(slots=True)
class Pick:
    id: int
    year: int
    round: int
    original: int
    team: int
    compensatory: bool = False
    round_pick: int | None = None
    overall: int | None = None
    player: int | None = None


# --- Actions --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Sign:
    """Sign a free agent (``terms`` None: the minimum for a year)."""
    team: int
    player: int
    terms: Terms | None = None


@dataclass(frozen=True, slots=True)
class ReSign:
    """A new deal for one of the club's own in the last season of his: before free agency opens."""
    team: int
    player: int
    terms: Terms


@dataclass(frozen=True, slots=True)
class FranchiseTag:
    team: int
    player: int


@dataclass(frozen=True, slots=True)
class PickUpOption:
    """A first-rounder's fifth year."""
    team: int
    player: int


@dataclass(frozen=True, slots=True)
class Release:
    team: int
    player: int


@dataclass(frozen=True, slots=True)
class Restructure:
    """Turn some of this year's salary into bonus, spread over the years left."""
    team: int
    player: int


@dataclass(frozen=True, slots=True)
class Claim:
    """Claim a player off waivers, with his contract."""
    team: int
    player: int


@dataclass(frozen=True, slots=True)
class PracticeSquad:
    """Sign a free agent to the practice squad (in the season)."""
    team: int
    player: int


@dataclass(frozen=True, slots=True)
class Promote:
    """A practice-squad player to the active roster."""
    team: int
    player: int


@dataclass(frozen=True, slots=True)
class InjuredReserve:
    team: int
    player: int


@dataclass(frozen=True, slots=True)
class Activate:
    """A player back from injured reserve."""
    team: int
    player: int


@dataclass(frozen=True, slots=True)
class Trade:
    """``team`` sends ``players`` and ``picks`` (pick ids) to ``other`` for ``other_players`` and
    ``other_picks``."""
    team: int
    other: int
    players: tuple[int, ...] = ()
    picks: tuple[int, ...] = ()
    other_players: tuple[int, ...] = ()
    other_picks: tuple[int, ...] = ()


Action = (Sign | ReSign | FranchiseTag | PickUpOption | Release | Restructure | Claim
          | PracticeSquad | Promote | InjuredReserve | Activate | Trade)


@dataclass(frozen=True, slots=True)
class Verdict:
    """The answer to a proposed action."""
    ok: bool
    reason: str | None = None  # why not
    cap_change: int = 0  # what it adds to the club's cap charge this league year
    dead_money: int = 0  # dead money it leaves, this year and next
    room_after: int | None = None
    cap_next: int = 0  # what it adds to what the club owes next league year


@dataclass
class _Changes:
    pros: set[int] = field(default_factory=set)
    slots: set[int] = field(default_factory=set)
    ended: dict[int, str] = field(default_factory=dict)  # contract id -> how it ended
    changed: set[int] = field(default_factory=set)  # contract ids rewritten in place
    dead: list[dict[str, Any]] = field(default_factory=list)
    caps: list[dict[str, Any]] = field(default_factory=list)
    picks: set[int] = field(default_factory=set)
    new_picks: list[Pick] = field(default_factory=list)
    log: list[dict[str, Any]] = field(default_factory=list)


def money(amount: float) -> str:
    """"$14.3M" or "$885K"."""
    if abs(amount) >= 999_500:
        return f"${amount / 1_000_000:.1f}M"
    return f"${round(amount / 1000)}K"


class FrontOffice:
    """See the module's docstring."""

    def __init__(self, *, seed: int, season: int, day: date, teams: NflTeams,
                 pros: Mapping[int, Pro], picks: Mapping[int, Pick],
                 caps: Mapping[tuple[int, int], tuple[int, int]],
                 dead: Mapping[tuple[int, int], int],
                 meta: Mapping[str, Any], next_contract: int, next_pick: int) -> None:
        self.defs: FrontOfficeDef = load_front_office()
        self.seed, self.season, self.day, self.teams = seed, season, day, teams
        self.meta: dict[str, Any] = dict(meta)
        self.year: int = int(self.meta.get("league_year", season))
        self.offseason: bool = bool(self.meta.get("offseason", True))
        self.week: int = int(self.meta.get("week", 0))  # the NFL week played (0: before the season)
        self.pros: dict[int, Pro] = dict(pros)
        self.picks: dict[int, Pick] = dict(picks)
        self.caps = dict(caps)
        self.dead: dict[tuple[int, int], int] = defaultdict(int, dead)
        self.rosters: dict[int, set[int]] = {t: set() for t in sorted(teams.by_id)}
        self.free: set[int] = set()
        for p in self.pros.values():
            if p.team is None:
                self.free.add(p.id)
            elif p.team in self.rosters:
                self.rosters[p.team].add(p.id)
        self.gm: GmDef = load_gm()
        self.acting: int | None = None  # the user's club, while he acts himself
        self.fresh: set[int] = set()  # players it signed or re-signed lately: no trade value yet
        self.let_go: dict[int, int] = {}  # those it cut this league year: what each was paid a year
        self.form: dict[int, tuple[float, int]] = {}  # this season so far: (win share, games)
        self.hearing = False  # a wave of free agency is under way: the user's bids may sign
        self.overbook = 0  # players over the limit a trade may leave for a moment (nfl/trades.py)
        self.waivers: dict[int, Contract] = {}  # cut this step, waiting for claims
        self._next_contract, self._next_pick = next_contract, next_pick
        self._used: dict[int, int] = {}
        self._share: dict[int, float] = {}
        self._depth: dict[tuple[int, str], list[Pro]] = {}
        self._changes = _Changes()

    # --- Reading and writing ----------------------------------------------------------------------

    @classmethod
    def load(cls, conn: Connection, *, seed: int, season: int, day: date,
             teams: NflTeams) -> "FrontOffice":
        meta = read_meta(conn)
        states = {int(r.player_id): int(r.injury_weeks) for r in conn.execute(
            select(nfl_player_state.c.player_id, nfl_player_state.c.injury_weeks))}
        slots = {int(r.player_id): str(r.slot) for r in conn.execute(select(nfl_slot))}
        signed: dict[int, Contract] = {}
        for r in conn.execute(select(nfl_contract).where(nfl_contract.c.status == "active")):
            signed[int(r.player_id)] = contract_of(r)
        pros: dict[int, Pro] = {}
        for r in conn.execute(select(
                player.c.id, player.c.key, player.c.first_name, player.c.last_name,
                player.c.position, player.c.team_id, player.c.overall, player.c.potential,
                player.c.dev_trait, player.c.birth_date, player.c.years_pro, player.c.status,
                player.c.jersey).where(pro_player(), player.c.status.in_(("active", FREE_AGENT)))
                .order_by(player.c.id)):
            pid = int(r.id)
            pros[pid] = Pro(
                id=pid, key=r.key, name=f"{r.first_name} {r.last_name}", position=r.position,
                team=None if r.team_id is None else int(r.team_id), overall=int(r.overall),
                potential=int(r.potential), trait=r.dev_trait,
                born=date.fromisoformat(r.birth_date) if r.birth_date else date(season - 27, 1, 1),
                years_pro=int(r.years_pro), status=r.status,
                jersey=None if r.jersey is None else int(r.jersey), slot=slots.get(pid, ACTIVE),
                injury_weeks=states.get(pid, 0), contract=signed.get(pid))
        picks = {int(r.id): pick_of(r) for r in conn.execute(
            select(nfl_pick).where(nfl_pick.c.player_id.is_(None)).order_by(nfl_pick.c.id))}
        year = int(meta.get("league_year", season))
        caps = {(int(r.season), int(r.team_id)): (int(r.cap), int(r.rollover))
                for r in conn.execute(select(nfl_cap).where(nfl_cap.c.season >= year))}
        dead = {(int(s), int(t)): int(a) for s, t, a in conn.execute(
            select(nfl_dead_money.c.season, nfl_dead_money.c.team_id,
                   func.sum(nfl_dead_money.c.amount)).where(nfl_dead_money.c.season >= year)
            .group_by(nfl_dead_money.c.season, nfl_dead_money.c.team_id))}
        return cls(seed=seed, season=season, day=day, teams=teams, pros=pros, picks=picks,
                   caps=caps, dead=dead, meta=meta,
                   next_contract=int(conn.execute(select(func.max(nfl_contract.c.id))).scalar()
                                     or 0) + 1,
                   next_pick=int(conn.execute(select(func.max(nfl_pick.c.id))).scalar() or 0) + 1)

    def save(self, conn: Connection) -> None:
        """Write what changed (not committed)."""
        c, self._changes = self._changes, _Changes()
        changed = [self.pros[i] for i in sorted(c.pros)]
        if changed:
            conn.execute(update(player).where(player.c.id == bindparam("pid")).values(
                team_id=bindparam("tid"), status=bindparam("st"), jersey=bindparam("no"),
                years_pro=bindparam("yp")),
                [{"pid": p.id, "tid": p.team, "st": p.status, "no": p.jersey, "yp": p.years_pro}
                 for p in changed])
        for i in c.ended:
            c.changed.discard(i)
        if c.ended:
            conn.execute(update(nfl_contract).where(nfl_contract.c.id == bindparam("cid"))
                         .values(status=bindparam("how")),
                         [{"cid": i, "how": how} for i, how in sorted(c.ended.items())])
        rows = {p.contract.id: p.contract for p in self.pros.values()
                if p.contract is not None and p.contract.id in c.changed}
        # A deal both made and ended in this step was never stored: it isn't now either.
        if rows:
            for lot in _batches(sorted(rows)):
                conn.execute(delete(nfl_contract).where(nfl_contract.c.id.in_(lot)))
            conn.execute(insert(nfl_contract), [contract_row(rows[i]) for i in sorted(rows)])
        if c.slots:
            for lot in _batches(sorted(c.slots)):
                conn.execute(delete(nfl_slot).where(nfl_slot.c.player_id.in_(lot)))
            kept = [{"player_id": i, "slot": self.pros[i].slot} for i in sorted(c.slots)
                    if i in self.pros and self.pros[i].slot != ACTIVE
                    and self.pros[i].team is not None]
            if kept:
                conn.execute(insert(nfl_slot), kept)
        if c.dead:
            conn.execute(insert(nfl_dead_money), c.dead)
        for row in c.caps:
            conn.execute(delete(nfl_cap).where(nfl_cap.c.season == row["season"],
                                               nfl_cap.c.team_id == row["team_id"]))
        if c.caps:
            conn.execute(insert(nfl_cap), c.caps)
        if c.new_picks:
            conn.execute(insert(nfl_pick), [pick_row(p) for p in c.new_picks])
            c.picks -= {p.id for p in c.new_picks}
        if c.picks:
            conn.execute(update(nfl_pick).where(nfl_pick.c.id == bindparam("kid")).values(
                team_id=bindparam("tid"), round_pick=bindparam("rp"), overall=bindparam("ov"),
                player_id=bindparam("pid"), compensatory=bindparam("co")),
                [{"kid": p.id, "tid": p.team, "rp": p.round_pick, "ov": p.overall,
                  "pid": p.player, "co": p.compensatory}
                 for p in (self.picks[i] for i in sorted(c.picks))])
        if c.log:
            conn.execute(insert(nfl_transaction), c.log)
        self.meta |= {"league_year": self.year, "offseason": self.offseason, "week": self.week}
        write_meta(conn, self.meta)

    @property
    def moves(self) -> list[dict[str, Any]]:
        """The transactions since the last save."""
        return self._changes.log

    def log(self, kind: str, *, team: int | None = None, player: int | None = None,
            other: int | None = None, years: int | None = None, amount: int | None = None,
            detail: str = "", minor: bool = False) -> None:
        """A line for the Transactions page."""
        self._changes.log.append({
            "season": self.year, "date": self.day.isoformat(), "kind": kind, "team_id": team,
            "other_id": other, "player_id": player, "years": years, "amount": amount,
            "detail": detail, "minor": minor})

    # --- Players ----------------------------------------------------------------------------------

    def age(self, p: Pro) -> int:
        """His age in the league year's season (on July 1, as the game counts ages)."""
        return age_on(p.born, season_day(self.year))

    def share(self, p: Pro) -> float:
        """His market: the share of the cap his play is worth a year."""
        found = self._share.get(p.id)
        if found is None:
            found = deals.market_share(p.position, p.overall, p.potential, self.age(p), self.defs)
            self._share[p.id] = found
        return found

    def market(self, p: Pro, year: int | None = None) -> int:
        """The average a year of a fair deal for him."""
        y = self.year if year is None else year
        years = p.years_pro + max(0, y - self.season)
        return deals.market_value(self.share(p), years, y, self.defs)

    @property
    def ask_level(self) -> float:
        """What free agents ask, as a share of their market: less as the spring goes on."""
        return float(self.meta.get("ask", 1.0))

    @ask_level.setter
    def ask_level(self, value: float) -> None:
        self.meta["ask"] = value

    def ask(self, p: Pro) -> int:
        """The least he'd sign for: his market, his own idea of himself and, for a free agent, how
        long he has waited (``ask_level``)."""
        proud = 1.0 + normal(derive_random(self.seed, "nfl-ask", self.year, p.key), 0.0, 0.05)
        floor = deals.minimum_salary(p.years_pro, self.year, self.defs)
        level = self.ask_level if p.team is None else 1.0
        return max(floor, round(self.market(p) * level * max(0.85, min(1.15, proud))))

    def _structure(self, p: Pro, terms: Terms, season: int) -> float:
        """How the shape of the user's offer moves what a player wants a year (1.0: the usual deal
        for the money): less guaranteed than usual, or a single year for a good player, costs more;
        more guaranteed, a little less."""
        g = self.gm.terms
        share = terms.average / self.defs.cap.cap(season)
        usual = interpolate(self.defs.contracts.guaranteed, share)
        out = 1.0
        if usual > 0:
            sure = max(terms.guaranteed_share, terms.bonus_share)
            missing = (usual - sure) / usual
            out += g.no_guarantee * missing if missing > 0 \
                else max(-g.all_guaranteed, g.more_guarantee * (usual - sure))
        if terms.years == 1 and share >= g.one_year_from:
            out += g.one_year
        return out

    def tests_the_market(self, p: Pro) -> bool:
        """Whether one of the user's own would rather see what free agency brings (this season)."""
        roll = derive_random(self.seed, "nfl-gm-mood", self.year, p.key).random()
        return roll < self.gm.resign.tests_market

    def wants(self, p: Pro, terms: Terms | None = None) -> int:
        """The least the user can sign him for a year, for a deal shaped like ``terms`` (None: the
        usual shape). A free agent: his ask, never far under his market, and only a one-year deal
        comes cheaper when nobody signed him in the spring. One of his own: next year's market, as
        much more as his mood says, a little less from a club that wins."""
        level = self.ask_level if p.team is None else 1.0
        season = self.year if p.team is None else self.year + 1
        if p.team is None:
            f = self.gm.free_agents
            level = max(level, f.lowest)
            if terms is not None and terms.years > 1 and level < f.long_deals:
                level = 1.0
            proud = 1.0 + normal(derive_random(self.seed, "nfl-ask", self.year, p.key), 0.0, 0.05)
            asks = self.market(p) * level * max(f.floor, min(1.15, proud))
        else:
            r = self.gm.resign
            roll = derive_random(self.seed, "nfl-gm-resign", self.year, p.key).random()
            won = float((self.meta.get("pct") or {}).get(str(p.team), 0.5))
            mood = r.mood[0] + (r.mood[1] - r.mood[0]) * roll - r.winning * (won - 0.5) * 2
            asks = self.market(p, season) * max(0.95, mood)
            if self.tests_the_market(p):
                asks *= 1 + r.test_premium
        years = p.years_pro + max(0, season - self.season)
        floor = deals.minimum_salary(years, season, self.defs)
        shape = 1.0 if terms is None or asks <= floor * 1.25 else self._structure(p, terms, season)
        return max(floor, round(asks * shape))

    def depth(self, team: int, position: str) -> list[Pro]:
        """A club's players at a position, best first (practice squad and reserve too)."""
        key = (team, position)
        found = self._depth.get(key)
        if found is None:
            found = sorted((self.pros[i] for i in self.rosters[team]
                            if self.pros[i].position == position),
                           key=lambda p: (-p.overall, p.id))
            self._depth[key] = found
        return found

    def rerated(self) -> None:
        """Overalls or ages changed: forget what was worked out from them."""
        self._share.clear()
        self._depth.clear()

    def name(self, team: int | None) -> str:
        return "" if team is None or team not in self.teams.by_id else self.teams.by_id[team].name

    # --- The cap ----------------------------------------------------------------------------------

    def limit(self, team: int, year: int | None = None) -> int:
        """The club's cap: the league's and what it carried over."""
        y = self.year if year is None else year
        cap, rollover = self.caps.get((y, team), (self.defs.cap.cap(y), 0))
        return cap + rollover

    def used(self, team: int) -> int:
        """Its cap charge this league year, dead money included (the top-51 rule applied)."""
        found = self._used.get(team)
        if found is None:
            found = self.dead[(self.year, team)]
            hits: list[tuple[int, int]] = []
            for i in self.rosters[team]:
                c = self.pros[i].contract
                if c is not None:
                    hits.append((c.hit(self.year), c.bonus_in(self.year)))
            if self.offseason:
                hits.sort(reverse=True)
                top = self.defs.cap.top
                found += sum(h for h, _ in hits[:top]) + sum(b for _, b in hits[top:])
            else:
                found += sum(h for h, _ in hits)
            self._used[team] = found
        return found

    def room(self, team: int) -> int:
        return self.limit(team) - self.used(team)

    def committed(self, team: int, year: int) -> int:
        """What it already owes in a coming league year."""
        return self.dead[(year, team)] + sum(
            c.hit(year) for i in self.rosters[team] if (c := self.pros[i].contract) is not None)

    def charge_if(self, team: int, *, out: Iterable[int] = (), dead: int = 0,
                  into: Iterable[tuple[int, int]] = ()) -> int:
        """The club's cap charge this year without the players ``out``, with ``dead`` money more
        and the hits (hit, its bonus part) ``into``: the top-51 rule and all."""
        gone = set(out)
        hits = [(c.hit(self.year), c.bonus_in(self.year)) for i in self.rosters[team]
                if i not in gone and (c := self.pros[i].contract) is not None]
        hits += into
        total = self.dead[(self.year, team)] + dead
        if not self.offseason:
            return total + sum(h for h, _ in hits)
        hits.sort(reverse=True)
        top = self.defs.cap.top
        return total + sum(h for h, _ in hits[:top]) + sum(b for _, b in hits[top:])

    def sunk(self, team: int, year: int) -> int:
        """The least a coming league year can cost the club, whoever it cuts in March: its dead
        money, each player at the cheaper of keeping and cutting him, and minimum players enough
        for the cap's count."""
        total = self.dead[(year, team)]
        kept = 0
        for i in self.rosters[team]:
            c = self.pros[i].contract
            if c is None or c.end < year:
                continue
            total += min(c.hit(year), sum(c.dead(year, late=False)))
            kept += c.hit(year) <= sum(c.dead(year, late=False))
        return total + max(0, self.defs.cap.top - kept) * deals.minimum_salary(0, year, self.defs)

    def _prudent(self, team: int, adds: int) -> None:
        """The user can't owe more next year than its cap can bear (his AI rivals never come near
        it): no sequence of deals may leave a club that can't be made legal in March."""
        if team != self.acting or adds <= 0:
            return
        y = self.year + 1
        most = round(self.gm.sunk_most * self.defs.cap.cap(y))
        after = self.sunk(team, y) + adds
        if after > most:
            raise Refused(f"that would leave {money(after)} on the {y} cap that can't be got out "
                          f"of: {money(most)} is the most an owner allows")

    def _touch(self, team: int | None, position: str | None = None) -> None:
        if team is None:
            return
        self._used.pop(team, None)
        if position is not None:
            self._depth.pop((team, position), None)

    @property
    def late(self) -> bool:
        """From June 1 of the league year on (the season's autumn and winter too)."""
        return self.day >= date.fromisoformat(f"{self.year}-{self.defs.cap.june_1}")

    @property
    def earned(self) -> float:
        """The share of the season's pay already earned."""
        return 0.0 if self.offseason else min(1.0, max(0, self.week - 1) / WEEKS)

    @property
    def rest(self) -> float:
        """The share of the season still to be paid."""
        return 1.0 - self.earned

    def active(self, team: int) -> list[Pro]:
        """Its players who count against the roster limit."""
        return [p for i in sorted(self.rosters[team]) if (p := self.pros[i]).slot == ACTIVE]

    def roster_limit(self) -> int:
        return self.defs.roster.offseason if self.offseason else self.defs.roster.active

    # --- Moving players (no rules: the actions check them) ----------------------------------------

    def _join(self, p: Pro, team: int, contract: Contract, slot: str = ACTIVE) -> None:
        contract = replace(contract, id=self._next_contract, team_id=team, player_id=p.id)
        self._next_contract += 1
        if p.team is not None:
            self._leave(p, "ended")
        self.free.discard(p.id)
        self.waivers.pop(p.id, None)
        p.team, p.status, p.contract = team, "active", contract
        self.rosters[team].add(p.id)
        self._number(p)
        if p.slot != slot or slot != ACTIVE:
            p.slot = slot
            self._changes.slots.add(p.id)
        self._changes.changed.add(contract.id)
        self._changes.pros.add(p.id)
        self._touch(team, p.position)

    def _leave(self, p: Pro, how: str) -> int | None:
        """Off his club's books and roster; returns the club."""
        team = p.team
        if team is not None:
            self.rosters[team].discard(p.id)
            self._touch(team, p.position)
        if p.contract is not None:
            self._changes.ended[p.contract.id] = how
            p.contract = None
        if p.slot != ACTIVE:
            p.slot = ACTIVE
            self._changes.slots.add(p.id)
        p.team, p.status = None, FREE_AGENT
        self.free.add(p.id)
        self._changes.pros.add(p.id)
        return team

    def _rewrite(self, p: Pro, contract: Contract) -> None:
        """His deal changed in place."""
        p.contract = contract
        self._changes.changed.add(contract.id)
        self._touch(p.team)

    def _dead(self, team: int, p: Pro | None, amounts: tuple[int, int], reason: str) -> None:
        for year, amount in zip((self.year, self.year + 1), amounts, strict=True):
            if amount > 0:
                self.dead[(year, team)] += amount
                self._changes.dead.append({
                    "season": year, "team_id": team, "player_id": None if p is None else p.id,
                    "amount": amount, "reason": reason})
        self._used.pop(team, None)

    def _number(self, p: Pro) -> None:
        """A jersey for his new club: his own when it is free."""
        assert p.team is not None
        taken = {self.pros[i].jersey for i in self.rosters[p.team] if i != p.id}
        if p.jersey is not None and p.jersey not in taken:
            return
        spans = load_generation().jerseys[p.position]
        wanted = [n for lo, hi in spans for n in range(lo, hi + 1) if n not in taken] \
            or [n for n in range(100) if n not in taken] or [99]
        rng = derive_random(self.seed, "nfl-jersey", self.year, p.key, p.team)
        p.jersey = wanted[min(len(wanted) - 1, int(rng.random() * len(wanted)))]

    def set_slot(self, p: Pro, slot: str) -> None:
        if p.slot != slot:
            p.slot = slot
            self._changes.slots.add(p.id)

    def set_cap(self, team: int, year: int, rollover: int) -> None:
        cap = self.defs.cap.cap(year)
        self.caps[(year, team)] = (cap, rollover)
        self._changes.caps.append({"season": year, "team_id": team, "cap": cap,
                                   "rollover": rollover})
        self._touch(team)

    def give(self, p: Pro, team: int, contract: Contract, slot: str = ACTIVE) -> None:
        """A deal made outside the actions: rookies, and the contracts of a league that had none."""
        self._join(p, team, contract, slot)

    def attach(self, p: Pro, contract: Contract) -> None:
        """His first known deal, for a player already on his club."""
        assert p.team is not None
        if p.contract is not None:
            self._changes.changed.discard(p.contract.id)
            self._changes.ended[p.contract.id] = "ended"
        p.contract = replace(contract, id=self._next_contract, team_id=p.team, player_id=p.id)
        self._next_contract += 1
        self._changes.changed.add(p.contract.id)
        self._touch(p.team)

    def recount(self, team: int) -> None:
        """Forget the club's worked-out cap charge."""
        self._used.pop(team, None)

    def detach(self, p: Pro) -> None:
        """Off his club with nothing owed (a league met with too many players on a roster)."""
        self._leave(p, "ended")

    def charge(self, team: int, amount: int, reason: str) -> None:
        """Dead money from before the career."""
        self._dead(team, None, (amount, 0), reason)

    def expire(self, p: Pro) -> int | None:
        """His contract ran out: a free agent."""
        return self._leave(p, "expired")

    def retire(self, p: Pro) -> int | None:
        """He leaves the game (after a season he was paid for it; the rest of his bonus counts)."""
        team, c = p.team, p.contract
        self._leave(p, "ended")
        if team is not None and c is not None:
            left = c.bonus_after(self.year)
            self._dead(team, p, (c.bonus_in(self.year) + left, 0) if self.offseason
                       else (c.hit(self.year), left), "retired")
        self.free.discard(p.id)
        p.status = RETIRED
        return team

    def joins(self, p: Pro) -> None:
        """A new pro (a drafted player or an undrafted free agent)."""
        self.pros[p.id] = p
        self.free.add(p.id)

    def add_pick(self, *, year: int, rnd: int, original: int, compensatory: bool = False) -> Pick:
        pick = Pick(self._next_pick, year, rnd, original, original, compensatory)
        self._next_pick += 1
        self.picks[pick.id] = pick
        self._changes.new_picks.append(pick)
        return pick

    def touch_pick(self, pick: Pick) -> None:
        self._changes.picks.add(pick.id)

    def touch_pro(self, p: Pro) -> None:
        self._changes.pros.add(p.id)

    # --- Actions ----------------------------------------------------------------------------------

    def propose(self, action: Action) -> Verdict:
        """Whether ``action`` can be done now, and what it would do to the cap."""
        try:
            check: Callable[[Any], Verdict] = getattr(self, f"_check_{type(action).__name__}")
            return check(action)
        except Refused as no:
            return Verdict(False, str(no))

    def apply(self, action: Action) -> Verdict:
        """Do it (``Refused`` when ``propose`` would say no)."""
        verdict = self.propose(action)
        if not verdict.ok:
            raise Refused(verdict.reason or "that can't be done")
        do: Callable[[Any], None] = getattr(self, f"_do_{type(action).__name__}")
        do(action)
        return verdict

    def try_apply(self, action: Action) -> bool:
        """The AI's way: True when it was done."""
        try:
            self.apply(action)
        except Refused:
            return False
        return True

    def _pro(self, pid: int) -> Pro:
        p = self.pros.get(pid)
        if p is None or p.status not in ("active", FREE_AGENT):
            raise Refused("that player isn't in the league")
        return p

    def _own(self, team: int, pid: int) -> tuple[Pro, Contract]:
        p = self._pro(pid)
        if p.team != team or p.contract is None:
            raise Refused(f"{p.name} isn't under contract with the {self.name(team)}")
        return p, p.contract

    def _available(self, pid: int) -> Pro:
        p = self._pro(pid)
        if p.team is not None:
            raise Refused(f"{p.name} plays for the {self.name(p.team)}")
        if p.id in self.waivers:
            raise Refused(f"{p.name} is on waivers: put in a claim")
        return p

    def _space(self, team: int) -> None:
        if len(self.active(team)) >= self.roster_limit():
            raise Refused(f"the roster is full ({self.roster_limit()} players): make room first")

    def _affords(self, team: int, change: int, dead: int = 0, later: int = 0) -> Verdict:
        after = self.room(team) - change
        if after < 0 and change > 0:
            raise Refused(f"that is {money(-after)} over the salary cap")
        return Verdict(True, None, change, dead, after, later)

    def _change(self, team: int, change: int, *, out: Iterable[int] = (), dead: int = 0,
                into: Iterable[tuple[int, int]] = ()) -> int:
        """``change`` for the AI (its quick sums); for the user's club, the charge worked out."""
        if team != self.acting:
            return change
        return self.charge_if(team, out=out, dead=dead, into=into) - self.used(team)

    def added(self, team: int, hit: int, bonus: int = 0) -> int:
        """What a new cap hit adds to the club's charge (in the offseason only the top 51 count, so
        a small one may add nothing, or push another out)."""
        if not self.offseason:
            return hit
        hits = sorted(((c.hit(self.year), c.bonus_in(self.year)) for i in self.rosters[team]
                       if (c := self.pros[i].contract) is not None), reverse=True)
        top = self.defs.cap.top
        if len(hits) < top:
            return hit
        low, low_bonus = hits[top - 1]
        return bonus if hit <= low else hit - low + low_bonus

    def _deal(self, action: Sign) -> Contract:
        p = self.pros[action.player]
        stamp = self.day.isoformat()
        if action.terms is None:
            return deals.minimum_deal(p.id, action.team, start=self.year, signed=stamp,
                                      years_pro=p.years_pro, share=self.rest, defs=self.defs)
        return deals.veteran(p.id, action.team, action.terms, start=self.year, signed=stamp,
                             years_pro=p.years_pro, defs=self.defs)

    def _terms_ok(self, p: Pro, terms: Terms) -> None:
        if not 1 <= terms.years <= 5:
            raise Refused("a deal is 1 to 5 years")
        if not 0 <= terms.bonus_share <= 1 or not 0 <= terms.guaranteed_share <= 1:
            raise Refused("the bonus and the guarantees are shares of the deal, 0 to 100%")
        longest = deals.max_years(p.position, self.age(p), self.defs)
        if terms.years > longest:
            raise Refused(f"at {self.age(p)}, {p.name} would only get "
                          f"{longest} {'year' if longest == 1 else 'years'}")
        wants = self.ask(p) if self.acting is None else self.wants(p, terms)
        if terms.average < wants:
            shape = "" if self.acting is None or wants <= self.wants(p) else " for a deal like that"
            raise Refused(f"{p.name} wants about {money(wants)} a year{shape}")

    @property
    def waves_on(self) -> bool:
        """Free agency has opened and its waves aren't over: free agents hear every offer."""
        last = f"wave-{len(self.defs.free_agency.waves) - 1}"
        return self.offseason and self.year > self.season and last not in self.meta.get("steps", [])

    def in_demand(self, p: Pro) -> bool:
        """Whether a free agent is good enough to wait for the clubs' offers in a wave."""
        return self.share(p) >= self.gm.free_agents.waits

    def _may_sign(self, p: Pro) -> None:
        """What only the user is told about a free agent."""
        paid = self.let_go.get(p.id, 0)
        if paid > 1.5 * deals.minimum_salary(p.years_pro, self.year, self.defs):
            raise Refused(f"you let {p.name} go this year: he won't come back before next March")
        if self.waves_on and not self.hearing and self.in_demand(p):
            raise Refused(f"{p.name} hears every club's offer when the next wave signs: put in a "
                          "bid")

    def _check_Sign(self, a: Sign) -> Verdict:
        p = self._available(a.player)
        if a.team == self.acting:
            self._may_sign(p)
        self._space(a.team)
        if a.terms is not None:
            self._terms_ok(p, a.terms)
        elif a.team == self.acting and self.wants(p) > 1.25 * deals.minimum_salary(
                p.years_pro, self.year, self.defs):
            raise Refused(f"{p.name} wants about {money(self.wants(p))} a year")
        elif self.offseason and self.ask(p) > deals.minimum_salary(p.years_pro, self.year,
                                                                   self.defs) * 1.25:
            raise Refused(f"{p.name} wants about {money(self.ask(p))} a year")
        deal = self._deal(a)
        self._prudent(a.team, min(deal.hit(self.year + 1), sum(deal.dead(self.year + 1,
                                                                          late=False))))
        return self._affords(a.team, self.added(a.team, deal.hit(self.year),
                                                deal.bonus_in(self.year)),
                             later=deal.hit(self.year + 1))

    def _do_Sign(self, a: Sign) -> None:
        p = self.pros[a.player]
        deal = self._deal(a)
        last = self.meta.get("last_team", {}).pop(str(p.id), None)
        self._join(p, a.team, deal)
        if a.team == self.acting:
            self.fresh.add(p.id)
        self.log("signed", team=a.team, player=p.id, other=last, years=deal.years,
                 amount=deal.average, minor=deal.kind == "minimum")

    def _check_ReSign(self, a: ReSign) -> Verdict:
        p, contract = self._own(a.team, a.player)
        if contract.kind == "practice":
            raise Refused(f"{p.name} is on the practice squad")
        if contract.years_left(self.year) > 1:
            raise Refused(f"{p.name} is signed through {contract.end}")
        self._terms_ok(p, a.terms)
        new = deals.veteran(p.id, a.team, a.terms, start=self.year + 1,
                            signed=self.day.isoformat(), years_pro=p.years_pro + 1, defs=self.defs)
        coming = self.committed(a.team, self.year + 1) + new.hit(self.year + 1)
        if coming > self.defs.cap.cap(self.year + 1) + max(0, self.room(a.team)):
            raise Refused(f"the {self.year + 1} cap can't take it")
        y = self.year + 1
        self._prudent(a.team, min(new.hit(y), sum(new.dead(y, late=False))))
        return Verdict(True, None, 0, 0, self.room(a.team), new.hit(y))

    def _do_ReSign(self, a: ReSign) -> None:
        """His last season is played out on the old deal; the new one is added to it."""
        p, old = self._own(a.team, a.player)
        new = deals.veteran(p.id, a.team, a.terms, start=self.year + 1,
                            signed=self.day.isoformat(), years_pro=p.years_pro + 1, defs=self.defs)
        i = self.year - old.start
        joined = replace(new, start=self.year, base=(old.base[i], *new.base),
                         bonus=(old.bonus[i], *new.bonus),
                         guaranteed=(old.guaranteed[i], *new.guaranteed))
        self._changes.ended[old.id] = "ended"
        joined = replace(joined, id=self._next_contract)
        self._next_contract += 1
        self._rewrite(p, joined)
        if a.team == self.acting:
            self.fresh.add(p.id)
        self.log("resigned", team=a.team, player=p.id, years=a.terms.years, amount=a.terms.average)

    def tag_price(self, position: str) -> int:
        """The franchise tag next season: the average of the position's top cap hits."""
        hits = sorted((c.hit(self.year) for p in self.pros.values()
                       if p.position == position and (c := p.contract) is not None), reverse=True)
        top = hits[: self.defs.resign.tag_top]
        price = sum(top) / len(top) if top else 0.0
        return max(deals.minimum_salary(7, self.year + 1, self.defs),
                   round(price * (1 + self.defs.cap.growth) / 1000) * 1000)

    @property
    def tag_window(self) -> bool:
        """Whether the user can use the tag now: from the season's end until the window closes."""
        steps = self.meta.get("steps", [])
        return self.year == self.season and "retirements" in steps and "tags" not in steps

    def tag_for(self, p: Pro) -> int:
        """His tag's price: a player tagged a second year running costs the user a fifth more."""
        price = self.tag_price(p.position)
        again = p.team == self.acting and p.contract is not None and p.contract.kind == "tag"
        return round(price * (1 + self.gm.tag_again) / 1000) * 1000 if again else price

    def tagged(self, team: int) -> int | None:
        """The player the club tagged this offseason, if any."""
        for i in sorted(self.rosters[team]):
            c = self.pros[i].contract
            if c is not None and c.kind == "tag" and c.end == self.year + 1:
                return i
        return None

    def _check_FranchiseTag(self, a: FranchiseTag) -> Verdict:
        p, contract = self._own(a.team, a.player)
        if contract.years_left(self.year) > 1:
            raise Refused(f"{p.name} is signed through {contract.end}")
        if contract.kind == "practice":
            raise Refused(f"{p.name} is on the practice squad")
        if (tagged := self.tagged(a.team)) is not None:
            raise Refused(f"the tag went to {self.pros[tagged].name}: a club has one a year")
        if a.team == self.acting and not self.tag_window:
            raise Refused("the franchise tag is for the two weeks after the Super Bowl")
        price = self.tag_for(p)
        coming = self.committed(a.team, self.year + 1) + price
        if coming > self.defs.cap.cap(self.year + 1) + max(0, self.room(a.team)):
            raise Refused(f"the {self.year + 1} cap can't take the {money(price)} tag")
        self._prudent(a.team, price)
        return Verdict(True, None, 0, 0, self.room(a.team), price)

    def _do_FranchiseTag(self, a: FranchiseTag) -> None:
        p, old = self._own(a.team, a.player)
        price = self.tag_for(p)
        i = self.year - old.start
        self._changes.ended[old.id] = "ended"
        tag = replace(old, id=self._next_contract, kind="tag", start=self.year,
                      signed=self.day.isoformat(), base=(old.base[i], price),
                      bonus=(old.bonus[i], 0), guaranteed=(old.guaranteed[i], price), pick=None)
        self._next_contract += 1
        self._rewrite(p, tag)
        self.log("tagged", team=a.team, player=p.id, years=1, amount=price)

    def option_price(self, position: str) -> int:
        d = self.defs
        share = d.market.top_share[position] * d.rookies.option_rate
        return max(deals.minimum_salary(4, self.year + 2, d),
                   round(share * d.cap.cap(self.year + 2) / 1000) * 1000)

    def _check_PickUpOption(self, a: PickUpOption) -> Verdict:
        p, contract = self._own(a.team, a.player)
        if contract.kind != "rookie" or contract.pick is None or contract.pick > 32:
            raise Refused("only a first-round pick's rookie deal has a fifth-year option")
        if contract.years != self.defs.rookies.years or contract.years_left(self.year) != 2:
            raise Refused("the option is decided after his third season")
        y = self.year + 1
        new = deals.with_option(contract, self.option_price(p.position))
        self._prudent(a.team, min(new.hit(y), sum(new.dead(y, late=False)))
                      - min(contract.hit(y), sum(contract.dead(y, late=False))))
        return Verdict(True, None, 0, 0, self.room(a.team))

    def _do_PickUpOption(self, a: PickUpOption) -> None:
        p, contract = self._own(a.team, a.player)
        price = self.option_price(p.position)
        self._rewrite(p, deals.with_option(contract, price))
        self.log("option", team=a.team, player=p.id, years=1, amount=price)

    def _check_Release(self, a: Release) -> Verdict:
        p, contract = self._own(a.team, a.player)
        now, after = contract.dead(self.year, late=self.late, earned=self.earned)
        change = self._change(a.team, now - contract.hit(self.year), out=(p.id,), dead=now)
        room = self.room(a.team) - change
        if a.team == self.acting and change > 0 and room < 0:
            raise Refused(f"his {money(now)} of dead money would put the club {money(-room)} over "
                          "the salary cap")
        if after:
            self._prudent(a.team, after - min(contract.hit(self.year + 1), sum(
                contract.dead(self.year + 1, late=False))))
        return Verdict(True, None, change, now + after, room, after - contract.hit(self.year + 1))

    def _do_Release(self, a: Release) -> None:
        p, contract = self._own(a.team, a.player)
        amounts = contract.dead(self.year, late=self.late, earned=self.earned)
        waived = p.years_pro < self.defs.waivers_seasons and contract.kind != "practice"
        if a.team == self.acting:
            self.let_go[p.id] = contract.average
        self._leave(p, "cut")
        self._dead(a.team, p, amounts, "cut")
        if waived:
            self.waivers[p.id] = contract
        self.log("waived" if waived else "released", team=a.team, player=p.id,
                 amount=sum(amounts) or None, minor=p.overall < 76)

    def _check_Restructure(self, a: Restructure) -> Verdict:
        p, contract = self._own(a.team, a.player)
        if contract.years_left(self.year) < 2:
            raise Refused(f"{p.name} is in the last year of his deal: nothing to spread it over")
        new = self._restructured(p, contract)
        saved = contract.hit(self.year) - new.hit(self.year)
        if saved <= 0:
            raise Refused(f"{p.name}'s salary is already the minimum")
        y = self.year + 1
        self._prudent(a.team, min(new.hit(y), sum(new.dead(y, late=False)))
                      - min(contract.hit(y), sum(contract.dead(y, late=False))))
        change = self._change(a.team, -saved, out=(p.id,),
                              into=((new.hit(self.year), new.bonus_in(self.year)),))
        return Verdict(True, None, change, 0, self.room(a.team) - change,
                       new.hit(y) - contract.hit(y))

    def _restructured(self, p: Pro, contract: Contract) -> Contract:
        floor = deals.minimum_salary(p.years_pro, self.year, self.defs)
        return deals.restructured(contract, self.year, self.defs.contracts.restructure, floor)

    def _do_Restructure(self, a: Restructure) -> None:
        p, contract = self._own(a.team, a.player)
        new = self._restructured(p, contract)
        self._rewrite(p, new)
        self.log("restructured", team=a.team, player=p.id,
                 amount=contract.hit(self.year) - new.hit(self.year), minor=True)

    def _check_Claim(self, a: Claim) -> Verdict:
        p = self._pro(a.player)
        contract = self.waivers.get(p.id)
        if contract is None:
            raise Refused(f"{p.name} isn't on waivers")
        if contract.team_id == a.team:
            raise Refused(f"the {self.name(a.team)} just waived him")
        self._space(a.team)
        return self._affords(a.team, self.added(
            a.team, round(contract.base_in(self.year) * self.rest)),
            later=contract.base_in(self.year + 1))

    def _do_Claim(self, a: Claim) -> None:
        p = self.pros[a.player]
        contract = self.waivers[p.id]
        if a.team == self.acting:
            self.fresh.add(p.id)
        self._join(p, a.team, deals.taken_on(contract, a.team, self.year, self.day.isoformat(),
                                             self.rest))
        self.log("claimed", team=a.team, player=p.id, other=contract.team_id,
                 minor=p.overall < 76)

    def _check_PracticeSquad(self, a: PracticeSquad) -> Verdict:
        r = self.defs.roster
        p = self._available(a.player)
        if self.offseason:
            raise Refused("practice squads are signed after the final cutdown")
        squad = [q for i in self.rosters[a.team] if (q := self.pros[i]).slot == PRACTICE]
        if len(squad) >= r.practice:
            raise Refused(f"the practice squad is full ({r.practice} players)")
        if p.overall > r.practice_best:
            raise Refused("he is too good for a practice squad: he wants a place on a roster")
        if p.years_pro > 2 and sum(q.years_pro > 2 for q in squad) >= r.practice_veterans:
            raise Refused(f"a practice squad has {r.practice_veterans} places for veterans")
        deal = deals.practice(p.id, a.team, start=self.year, signed="", share=self.rest,
                              defs=self.defs)
        return self._affords(a.team, deal.hit(self.year))

    def _do_PracticeSquad(self, a: PracticeSquad) -> None:
        p = self.pros[a.player]
        self._join(p, a.team, deals.practice(p.id, a.team, start=self.year, share=self.rest,
                                             signed=self.day.isoformat(), defs=self.defs), PRACTICE)
        self.log("practice", team=a.team, player=p.id, minor=True)

    def _check_Promote(self, a: Promote) -> Verdict:
        p, contract = self._own(a.team, a.player)
        if p.slot != PRACTICE:
            raise Refused(f"{p.name} isn't on the practice squad")
        self._space(a.team)
        pay = round(deals.minimum_salary(p.years_pro, self.year, self.defs) * self.rest)
        return self._affords(a.team, pay - round(contract.hit(self.year) * self.rest))

    def _do_Promote(self, a: Promote) -> None:
        p, contract = self._own(a.team, a.player)
        self._leave(p, "ended")
        paid = round(contract.hit(self.year) * self.earned)
        if paid:
            self._dead(a.team, p, (paid, 0), "practice squad")
        self._join(p, a.team, deals.minimum_deal(
            p.id, a.team, start=self.year, signed=self.day.isoformat(), years_pro=p.years_pro,
            share=self.rest, defs=self.defs))
        self.log("promoted", team=a.team, player=p.id, minor=True)

    def _check_InjuredReserve(self, a: InjuredReserve) -> Verdict:
        p, _ = self._own(a.team, a.player)
        if self.offseason or p.slot != ACTIVE:
            raise Refused(f"{p.name} isn't on the active roster")
        if p.injury_weeks < self.defs.roster.ir_weeks:
            raise Refused(f"injured reserve is for injuries of {self.defs.roster.ir_weeks} weeks "
                          "or more")
        return Verdict(True, None, 0, 0, self.room(a.team))

    def _do_InjuredReserve(self, a: InjuredReserve) -> None:
        self.set_slot(self.pros[a.player], RESERVE)
        self.log("reserve", team=a.team, player=a.player, minor=self.pros[a.player].overall < 80)

    def _check_Activate(self, a: Activate) -> Verdict:
        p, _ = self._own(a.team, a.player)
        if p.slot != RESERVE:
            raise Refused(f"{p.name} isn't on injured reserve")
        if p.injury_weeks > 0:
            raise Refused(f"{p.name} is out for {p.injury_weeks} more weeks")
        self._space(a.team)
        return Verdict(True, None, 0, 0, self.room(a.team))

    def _do_Activate(self, a: Activate) -> None:
        self.set_slot(self.pros[a.player], ACTIVE)
        self.log("activated", team=a.team, player=a.player,
                 minor=self.pros[a.player].overall < 80)

    # Trades: the rules here; whether the other club would is nfl/trades.py's ``evaluate_trade``.

    def trade_change(self, a: Trade, team: int) -> tuple[int, int]:
        """What a trade does to one of its clubs: (its cap charge's change, dead money left)."""
        out, into = (a.players, a.other_players) if team == a.team else (a.other_players, a.players)
        change = dead = this_year = 0
        for i in out:
            c = self.pros[i].contract
            assert c is not None
            now, after = c.traded_dead(self.year, late=self.late, earned=self.earned)
            change += now - c.hit(self.year)
            this_year += now
            dead += now + after
        hits = []
        for i in into:
            c = self.pros[i].contract
            assert c is not None
            hits.append((round(c.base_in(self.year) * self.rest), 0))
            change += hits[-1][0]
        return self._change(team, change, out=out, dead=this_year, into=hits), dead

    def _makes_way(self, team: int, n: int, out: Iterable[int],
                   into: Iterable[int]) -> list[Pro] | None:
        """The ``n`` men a club would let go for those a trade with the user brings: the last at
        positions where it has more than its plan (None: it hasn't so many)."""
        r = self.defs.roster
        gone = set(out)
        stay = [p for p in self.active(team) if p.id not in gone]
        counts = Counter(p.position for p in stay)
        counts.update(self.pros[i].position for i in into)
        found: list[Pro] = []
        for p in sorted(stay, key=lambda p: (p.overall, p.id)):
            if len(found) >= n:
                break
            if counts[p.position] > max(r.thin[p.position], r.plan[p.position] - 1) \
                    and (p.contract is None or p.contract.average < 4_000_000):
                found.append(p)
                counts[p.position] -= 1
        return found if len(found) >= n else None

    def _trade_next(self, a: Trade) -> int:
        """What a trade adds to what the user's club owes next year; refused when it is too much."""
        y, change, sunk = self.year + 1, 0, 0
        for i in a.players:
            c = self.pros[i].contract
            assert c is not None
            left = c.traded_dead(self.year, late=self.late, earned=self.earned)[1]
            change += left - c.hit(y)
            sunk += left - min(c.hit(y), sum(c.dead(y, late=False)))
        for i in a.other_players:
            c = self.pros[i].contract
            assert c is not None
            change += c.base_in(y)
            sunk += min(c.base_in(y), sum(c.guaranteed[max(0, y - c.start):]))
        self._prudent(a.team, sunk)
        return change

    def _check_Trade(self, a: Trade) -> Verdict:
        if a.team == a.other:
            raise Refused("a trade needs two clubs")
        if a.team == self.acting and not self.offseason \
                and self.meta.get("deadline") == self.season:
            raise Refused("the trade deadline has passed: trades open again with the new league "
                          "year in March")
        if not (a.players or a.picks) or not (a.other_players or a.other_picks):
            raise Refused("both clubs must give something")
        for team, ids, picks in ((a.team, a.players, a.picks),
                                 (a.other, a.other_players, a.other_picks)):
            for i in ids:
                p, contract = self._own(team, i)
                if contract.kind in ("practice", "tag"):
                    word = "on the practice squad" if contract.kind == "practice" else "tagged"
                    raise Refused(f"{p.name} is {word}: he can't be traded")
            for k in picks:
                pick = self.picks.get(k)
                if pick is None or pick.team != team or pick.player is not None:
                    raise Refused(f"the {self.name(team)} don't hold that pick")
        for team, out, into in ((a.team, a.players, a.other_players),
                                (a.other, a.other_players, a.players)):
            size = len(self.active(team)) - sum(self.pros[i].slot == ACTIVE for i in out) \
                + len(into)
            extra = size - self.roster_limit()
            if size > max(self.roster_limit() + self.overbook, len(self.active(team))) \
                    and not (a.team == self.acting and team == a.other
                             and self._makes_way(team, extra, out, into) is not None):
                raise Refused(f"the {self.name(team)} would have too many players")
            change, _ = self.trade_change(a, team)
            if change > 0 and self.room(team) - change < 0:
                raise Refused(f"the {self.name(team)} would be "
                              f"{money(change - self.room(team))} over the salary cap")
        change, dead = self.trade_change(a, a.team)
        later = self._trade_next(a) if a.team == self.acting else 0
        return Verdict(True, None, change, dead, self.room(a.team) - change, later)

    def _do_Trade(self, a: Trade) -> None:
        stamp = self.day.isoformat()
        over = len(self.active(a.other)) - sum(self.pros[i].slot == ACTIVE
                                               for i in a.other_players) \
            + len(a.players) - self.roster_limit()
        way = self._makes_way(a.other, over, a.other_players, a.players) or [] \
            if a.team == self.acting and over > 0 else []
        sent = (self.assets(a.players, a.picks), self.assets(a.other_players, a.other_picks))
        moves = [(i, a.team, a.other) for i in a.players]
        moves += [(i, a.other, a.team) for i in a.other_players]
        for i, seller, buyer in moves:
            p, contract = self._own(seller, i)
            self._leave(p, "traded")
            self._dead(seller, p, contract.traded_dead(self.year, late=self.late,
                                                       earned=self.earned), "traded")
            self._join(p, buyer, deals.taken_on(contract, buyer, self.year, stamp, self.rest))
        for ids, buyer in ((a.picks, a.other), (a.other_picks, a.team)):
            for k in ids:
                self.picks[k].team = buyer
                self.touch_pick(self.picks[k])
        best = max((i for i, _, _ in moves), key=lambda i: self.pros[i].overall, default=None)
        detail = json.dumps({"sent": sent[0], "received": sent[1]})
        self.log("traded", team=a.team, other=a.other, player=best, detail=detail)
        for i, seller, buyer in moves:
            if i != best:  # his own page's line; the trade itself is one row
                self.log("traded", team=seller, other=buyer, player=i, minor=True)
        for p in way:
            self._do_Release(Release(a.other, p.id))
            self.waivers.pop(p.id, None)

    def pick_name(self, pick: Pick) -> str:
        if pick.overall is not None:
            return f"{pick.year} pick {pick.overall}"
        word = {1: "1st", 2: "2nd", 3: "3rd"}.get(pick.round, f"{pick.round}th")
        own = "" if pick.original == pick.team else f" ({self.teams.by_id[pick.original].abbr})"
        return f"{pick.year} {word}{own}"

    def assets(self, players: Iterable[int], picks: Iterable[int]) -> list[dict[str, Any]]:
        """What one side of a trade gives, for the pages."""
        out: list[dict[str, Any]] = [
            {"player_id": i, "text": f"{self.pros[i].position} {self.pros[i].name}"}
            for i in players]
        return out + [{"player_id": None, "text": self.pick_name(self.picks[k])} for k in picks]


# --- Rows -----------------------------------------------------------------------------------------


def _batches(ids: list[int], size: int = 900) -> list[list[int]]:
    return [ids[i:i + size] for i in range(0, len(ids), size)]


def _ints(raw: str) -> tuple[int, ...]:
    return tuple(int(x) for x in json.loads(raw))


def contract_of(r: Any) -> Contract:
    return Contract(id=int(r.id), player_id=int(r.player_id), team_id=int(r.team_id), kind=r.kind,
                    signed=r.signed, start=int(r.start), base=_ints(r.base), bonus=_ints(r.bonus),
                    guaranteed=_ints(r.guaranteed), signing_bonus=int(r.signing_bonus),
                    pick=None if r.pick is None else int(r.pick))


def contract_row(c: Contract) -> dict[str, Any]:
    def packed(values: tuple[int, ...]) -> str:
        return json.dumps(values, separators=(",", ":"))

    return {"id": c.id, "player_id": c.player_id, "team_id": c.team_id, "kind": c.kind,
            "signed": c.signed, "start": c.start, "years": c.years,
            "signing_bonus": c.signing_bonus, "base": packed(c.base), "bonus": packed(c.bonus),
            "guaranteed": packed(c.guaranteed), "pick": c.pick, "status": "active"}


def pick_of(r: Any) -> Pick:
    return Pick(id=int(r.id), year=int(r.year), round=int(r.round), original=int(r.original_id),
                team=int(r.team_id), compensatory=bool(r.compensatory),
                round_pick=None if r.round_pick is None else int(r.round_pick),
                overall=None if r.overall is None else int(r.overall),
                player=None if r.player_id is None else int(r.player_id))


def pick_row(p: Pick) -> dict[str, Any]:
    return {"id": p.id, "year": p.year, "round": p.round, "original_id": p.original,
            "team_id": p.team, "compensatory": p.compensatory, "round_pick": p.round_pick,
            "overall": p.overall, "player_id": p.player}


def read_meta(conn: Connection) -> dict[str, Any]:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == META_KEY)).scalar()
    found = json.loads(raw) if raw is not None else {}
    return found if isinstance(found, dict) else {}


def write_meta(conn: Connection, values: Mapping[str, Any]) -> None:
    conn.execute(game_meta.delete().where(game_meta.c.key == META_KEY))
    conn.execute(game_meta.insert(), [{"key": META_KEY, "value": json.dumps(values)}])
