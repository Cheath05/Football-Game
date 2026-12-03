"""A season's regular-season schedule for every FBS and FCS team.

1. **Fixed games.** Non-conference rivalries (Army-Navy on its own date, neutral sites where
   real), first, so a conference never pairs two teams that already meet.
2. **Conference games.** Each conference's pairings: a round robin when every team plays all the
   others, otherwise a random graph in which every team has exactly its count, holding the
   protected pairs and the conference's rivalries (Havel-Hakimi with random tie-breaks,
   restarted when it paints itself into a corner). Divisions play a round robin inside and
   cross over for the rest. Then the Pac-12's flex-week rematches and an independent's partner
   games (Notre Dame's ACC opponents).
3. **Non-conference games.** Each FBS team's number of FCS opponents is drawn by its class; power
   teams short of power opponents (the CFP's standard) meet each other first; then every open
   slot is paired by weight (the kind of team, and distance), a random walk of swaps clearing
   any dead end; FCS teams fill up with FCS opponents.
4. **Openers.** A few neutral-site kickoff games, and when Week 0 is exempt-only (2026), the few
   games that use it.
5. **Home and away.** Protected pairs and rivalries alternate by season, FBS teams host FCS ones
   and power teams mostly host Group of Six ones; conference games are balanced, then chains of
   games are flipped until every team's home games are in its class's range.
6. **Weeks.** Fixed weeks first; then the game with the fewest free weeks left goes to its
   cheapest one (conference games later, non-conference games early, rivalry week kept for
   rivals). A game left with no free week gets one from a Kempe-chain swap (two weeks traded
   along an alternating chain of games) or by ejecting the games in its way.

Every FBS team plays ``fbs_games`` (12) with 1 to ``max_byes`` open weeks; every FCS team plays
``fcs_games`` (11) inside the FCS regular season. All randomness comes from the stream passed
in, drawn in a fixed order, so the same stream gives the same schedule.
"""

import heapq
import math
import random
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from cfbcoach.core.rng import derive_random, pick_weighted, randint
from cfbcoach.defs.season import DateRule, RivalryDef, SchedulingDef, SeasonConfig, TeamClass
from cfbcoach.defs.world import WorldDefs
from cfbcoach.season.calendar import SeasonCalendar, resolve_date, season_calendar

GameKind = Literal["conference", "rivalry", "non-conference", "guarantee", "kickoff", "flex"]
Level = Literal["FBS", "FCS"]
ATTEMPTS = 5  # whole-schedule tries (each carrying on down the same stream) before giving up


class SchedulingError(Exception):
    pass


@dataclass(frozen=True)
class ScheduleTeam:
    key: str
    conference: str
    level: Level
    tier: str  # P4, G6, IND or FCS
    prestige: float = 50.0
    latitude: float = 0.0
    longitude: float = 0.0


@dataclass(frozen=True)
class ScheduledGame:
    week: int
    date: date
    home: str  # with neutral, the nominal home team
    away: str
    neutral: bool
    conference_game: bool  # counts in the conference standings
    kind: GameKind
    name: str | None = None  # a rivalry's name
    site: str | None = None  # a neutral site


# How a game came about: it decides the game's kind and how freely it may change.
_Origin = Literal["conference", "rivalry", "flex", "partner", "power", "open", "fcs", "fcs-open"]
_HostRule = Literal["fixed", "preferred", "free"]


@dataclass
class _Game:
    a: str
    b: str
    origin: _Origin
    conference_game: bool = False
    name: str | None = None
    site: str | None = None  # neutral when set
    week: int | None = None
    fixed_week: bool = False
    off_grid: date | None = None  # played off the weekly grid (Army-Navy)
    home: str | None = None
    host_rule: _HostRule = "free"
    kickoff: bool = False

    def other(self, team: str) -> str:
        return self.b if team == self.a else self.a


def _pair(a: str, b: str) -> frozenset[str]:
    return frozenset((a, b))


def _distance_km(a: ScheduleTeam, b: ScheduleTeam) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a.latitude, a.longitude, b.latitude, b.longitude))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


# ---------------------------------------------------------------------------- entry points


def schedule_teams(world: WorldDefs) -> tuple[ScheduleTeam, ...]:
    """Every FBS and FCS team of the world as the scheduler takes them."""
    tiers = {c.key: c.tier for c in world.conferences}
    fbs = (ScheduleTeam(t.key, t.conference, "FBS", tiers[t.conference], t.prestige,
                        t.latitude, t.longitude) for t in world.fbs)
    fcs = (ScheduleTeam(t.key, t.conference, "FCS", "FCS", 50.0, t.latitude, t.longitude)
           for t in world.fcs)
    return (*fbs, *fcs)


def season_schedule(seed: int, season: int, world: WorldDefs,
                    config: SeasonConfig) -> tuple[ScheduledGame, ...]:
    """The world's schedule for ``season`` from the career's seed: the usual entry point."""
    return generate_schedule(season, schedule_teams(world),
                             season_calendar(config.calendar, season), config.scheduling,
                             config.rivalries, derive_random(seed, "schedule", season))


def generate_schedule(season: int, teams: Sequence[ScheduleTeam], calendar: SeasonCalendar,
                      rules: SchedulingDef, rivalries: Sequence[RivalryDef],
                      rng: random.Random) -> tuple[ScheduledGame, ...]:
    """The full regular season, sorted by week, date, then home team. ``rng`` is the season's
    schedule stream, ``derive_random(seed, "schedule", season)``. Rivalries naming a team not in
    ``teams`` are left out."""
    problem: SchedulingError | None = None
    for _ in range(ATTEMPTS):
        try:
            return _Builder(season, teams, calendar, rules, rivalries, rng).build()
        except SchedulingError as exc:
            problem = exc
    raise SchedulingError(f"no schedule for {season} in {ATTEMPTS} tries: {problem}")


# ---------------------------------------------------------------------------- the builder


class _Builder:
    def __init__(self, season: int, teams: Sequence[ScheduleTeam], calendar: SeasonCalendar,
                 rules: SchedulingDef, rivalries: Sequence[RivalryDef],
                 rng: random.Random) -> None:
        self.season = season
        self.calendar = calendar
        self.rules = rules
        self.rng = rng
        self.teams = {t.key: t for t in sorted(teams, key=lambda t: t.key)}
        self.keys = list(self.teams)  # sorted; sets of keys are never iterated
        self.fbs = [k for k in self.keys if self.teams[k].level == "FBS"]
        self.fcs = [k for k in self.keys if self.teams[k].level == "FCS"]
        self.conf_rules = rules.conference_rules(season)
        missing = sorted({self.teams[k].conference for k in self.keys} - set(self.conf_rules))
        if missing:
            raise SchedulingError(f"no scheduling rules for conferences {missing}")
        self.members: dict[str, list[str]] = defaultdict(list)
        for k in self.keys:
            self.members[self.teams[k].conference].append(k)
        self.rivalries = [r for r in rivalries
                          if r.played_in(season) and all(t in self.teams for t in r.teams)]
        self.games: list[_Game] = []
        self.met: set[frozenset[str]] = set()
        self.count: dict[str, int] = defaultdict(int)

    def build(self) -> tuple[ScheduledGame, ...]:
        inside, outside = self.split_rivalries()
        for rivalry in outside:
            self.rivalry_game(rivalry)
        for conf in sorted(self.members):
            self.conference_games(conf, inside.get(conf, []))
        for conf in sorted(self.members):
            if self.conf_rules[conf].flex_week:
                self.flex_week(conf)
        for team, partner in sorted(self.rules.partners.items()):
            if team in self.teams:
                self.partner_games(team, partner.conference, partner.games)
        self.nonconference_games()
        self.openers()
        self.orient()
        self.place()
        return self.output()

    # ------------------------------------------------------------------ helpers

    def cls(self, key: str) -> TeamClass:
        team = self.teams[key]
        if team.level == "FCS":
            return "fcs"
        if team.tier == "P4" or key in self.rules.power_independents:
            return "power"
        return "group"

    def same_conference(self, a: str, b: str) -> bool:
        """Conference mates; independents (a 'conference' with no games) have none."""
        conf = self.teams[a].conference
        return conf == self.teams[b].conference and self.conf_rules[conf].games > 0

    def add(self, game: _Game) -> _Game:
        self.games.append(game)
        self.met.add(_pair(game.a, game.b))
        self.count[game.a] += 1
        self.count[game.b] += 1
        return game

    def season_host(self, first: str, second: str) -> str:
        return first if self.season % 2 == 0 else second

    def open_slots(self, key: str) -> int:
        target = self.rules.fbs_games if self.teams[key].level == "FBS" else self.rules.fcs_games
        return target - self.count[key]

    def distance_weight(self, a: str, b: str) -> float:
        p = self.rules.pairing
        km = _distance_km(self.teams[a], self.teams[b])
        return p.distance_floor + (1.0 - p.distance_floor) * math.exp(-km / p.distance_km)

    def rivalry_week(self, rivalry: RivalryDef) -> int | date | None:
        """The week number a rivalry is fixed to, a date off the weekly grid, or None."""
        if self.season in rivalry.weeks:
            return rivalry.weeks[self.season]
        rule = rivalry.week
        if rule is None:
            return None
        if rule == "last":
            return self.calendar.last_week.number
        if rule == "fcs-last":
            return self.calendar.fcs_last_week
        if rule == "army-navy":
            return self.calendar.army_navy
        if isinstance(rule, int):
            return rule
        assert isinstance(rule, DateRule)
        return self.calendar.week_number(resolve_date(rule, self.season, self.calendar.dates))

    def fix_week(self, game: _Game, rivalry: RivalryDef) -> None:
        week = self.rivalry_week(rivalry)
        if isinstance(week, date):
            game.off_grid, game.week, game.fixed_week = week, self.calendar.week_number(week), True
        elif week is not None:
            if not self.calendar.weeks[0].number <= week <= self.calendar.last_week.number:
                raise SchedulingError(f"{rivalry.key}: week {week} isn't in the regular season")
            game.week, game.fixed_week = week, True

    # ------------------------------------------------------------------ rivalries, conferences

    def split_rivalries(self) -> tuple[dict[str, list[RivalryDef]], list[RivalryDef]]:
        inside: dict[str, list[RivalryDef]] = defaultdict(list)
        outside: list[RivalryDef] = []
        for r in self.rivalries:
            if self.same_conference(*r.teams) and r.conference_game:
                inside[self.teams[r.teams[0]].conference].append(r)
            else:
                outside.append(r)
        return inside, outside

    def rivalry_game(self, rivalry: RivalryDef) -> None:
        a, b = rivalry.teams
        if _pair(a, b) in self.met:
            raise SchedulingError(f"{rivalry.key}: {a} and {b} already meet")
        game = _Game(a, b, "rivalry", name=rivalry.name, site=rivalry.site_in(self.season))
        self.fix_week(game, rivalry)
        if rivalry.alternate:
            game.home, game.host_rule = self.season_host(a, b), "fixed"
        self.add(game)

    def conference_games(self, conf: str, rivalries: list[RivalryDef]) -> None:
        rule = self.conf_rules[conf]
        members = self.members[conf]
        if rule.games == 0:
            return
        degree = {t: rule.games for t in members}
        if rule.fewer is not None:
            fewer = [t for t in rule.fewer.teams if t in degree]
            pool = [t for t in members if t not in fewer]
            for _ in range(min(rule.fewer.count, len(pool))):
                fewer.append(pool.pop(randint(self.rng, 0, len(pool) - 1)))
            for t in fewer:
                degree[t] = rule.fewer.games
        named = {_pair(*r.teams): r for r in rivalries}
        protected = {_pair(*p): p for p in rule.protected if p[0] in degree and p[1] in degree}
        forced = list(protected.values())
        forced += [r.teams for key, r in named.items() if key not in protected]

        def allowed(a: str, b: str) -> bool:  # not two teams that already meet (Army-Navy)
            return _pair(a, b) not in self.met

        if rule.divisions is not None:
            division = {t: d for d, ts in rule.divisions.items() for t in ts}
            inside = [(a, b) for ts in rule.divisions.values()
                      for i, a in enumerate(ts) for b in ts[i + 1:]]
            seen = {_pair(*p) for p in inside}
            cross = {t: degree[t] - (len(rule.divisions[division[t]]) - 1) for t in members}
            pairs = inside + _random_graph(
                members, cross, [p for p in forced if _pair(*p) not in seen],
                lambda a, b: division[a] != division[b] and allowed(a, b), self.rng)
        elif all(d == len(members) - 1 for d in degree.values()):
            pairs = [(a, b) for i, a in enumerate(members) for b in members[i + 1:]]
        else:
            pairs = _random_graph(members, degree, forced, allowed, self.rng)

        for a, b in pairs:
            key = _pair(a, b)
            game = _Game(a, b, "conference", conference_game=True)
            host: str | None = None
            rivalry = named.get(key)
            if rivalry is not None:
                game.name, game.site = rivalry.name, rivalry.site_in(self.season)
                self.fix_week(game, rivalry)
                if rivalry.alternate:
                    host = self.season_host(*rivalry.teams)
            if host is None and key in protected:
                host = self.season_host(*protected[key])
            if host is not None:
                game.home, game.host_rule = host, "fixed"
            self.add(game)

    def flex_week(self, conf: str) -> None:
        """The last week's rematches inside the conference, outside its standings."""
        pool = list(self.members[conf])
        last = self.calendar.last_week.number
        while pool:
            a = pool.pop(0)
            b = pool.pop(randint(self.rng, 0, len(pool) - 1))
            self.games.append(_Game(a, b, "flex", week=last, fixed_week=True))
            self.count[a] += 1
            self.count[b] += 1

    def partner_games(self, team: str, conf: str, games: int) -> None:
        have = sum(1 for g in self.games if team in (g.a, g.b)
                   and self.teams[g.other(team)].conference == conf)
        pool = [t for t in self.members[conf] if _pair(team, t) not in self.met]
        for _ in range(max(0, games - have)):
            weights = [float(max(0, self.open_slots(t))) for t in pool]
            if sum(weights) <= 0:
                raise SchedulingError(f"{team} can't find {games} {conf} opponents")
            pick = pick_weighted(self.rng, pool, weights)
            pool.remove(pick)
            self.add(_Game(team, pick, "partner"))

    # ------------------------------------------------------------------ non-conference

    def nonconference_games(self) -> None:
        short = [k for k in self.keys if self.open_slots(k) < 0]
        if short:
            raise SchedulingError(f"more conference and fixed games than a season holds: {short}")
        fcs_count = self.fcs_counts()
        fbs_slots = {k: self.open_slots(k) - fcs_count[k] for k in self.fbs}
        self.power_games(fbs_slots)
        pairing = self.rules.pairing
        weights = {("power", "power"): pairing.power_power,
                   ("group", "power"): pairing.power_group,
                   ("group", "group"): pairing.group_group}

        def fbs_weight(a: str, b: str) -> float:
            ca, cb = sorted((self.cls(a), self.cls(b)))
            return weights[ca, cb] * self.distance_weight(a, b)

        for a, b in self.pair_slots(self.fbs, fbs_slots, fbs_weight):
            self.add(_Game(a, b, "open"))
        self.fcs_opponents(fcs_count)
        fcs_slots = {k: self.open_slots(k) for k in self.fcs}
        for a, b in self.pair_slots(self.fcs, fcs_slots,
                                    lambda a, b: pairing.fcs_fcs * self.distance_weight(a, b)):
            self.add(_Game(a, b, "fcs-open"))

    def power_games_played(self, key: str) -> int:
        return sum(1 for g in self.games
                   if key in (g.a, g.b) and self.cls(g.other(key)) == "power")

    def power_need(self, key: str) -> int:
        if self.cls(key) != "power":
            return 0
        return max(0, self.rules.classes["power"].power_games_min - self.power_games_played(key))

    def fcs_counts(self) -> dict[str, int]:
        """How many FCS opponents each FBS team plays: drawn by class, never at the cost of the
        power standard, and an even total so the FCS side pairs up too."""
        counts: dict[str, int] = {}
        room = {k: self.open_slots(k) - self.power_need(k) for k in self.fbs}
        for k in self.fbs:
            rule = self.rules.classes[self.cls(k)]
            options = sorted(rule.fcs_games)
            n = pick_weighted(self.rng, options, [rule.fcs_games[c] for c in options])
            counts[k] = 0 if k in self.rules.no_fcs else max(0, min(n, room[k]))
        if sum(counts.values()) % 2:
            order = sorted(self.fbs, key=lambda k: self.rng.random())
            for step in (-1, 1):
                for k in order:
                    n = counts[k] + step
                    weight = self.rules.classes[self.cls(k)].fcs_games.get(n, 0.0)
                    if weight > 0 and 0 <= n <= room[k] and k not in self.rules.no_fcs:
                        counts[k] = n
                        return counts
            raise SchedulingError("FBS teams' FCS opponents can't pair up")
        return counts

    def power_games(self, fbs_slots: dict[str, int]) -> None:
        """Power teams short of the power-opponent standard meet each other first."""
        power = [k for k in self.fbs if self.cls(k) == "power"]
        need = {k: min(self.power_need(k), fbs_slots[k]) for k in power}
        prio = {k: self.rng.random() for k in power}
        while True:
            open_ = [k for k in power if need[k] > 0]
            if not open_:
                return
            t = max(open_, key=lambda k: (need[k], prio[k]))
            cands = [u for u in power if u != t and fbs_slots[u] > 0
                     and not self.same_conference(t, u) and _pair(t, u) not in self.met]
            if not cands:
                need[t] = 0  # a target, not a law: leave it short rather than fail
                continue
            weights = [(3.0 if need[u] > 0 else 1.0) * self.distance_weight(t, u) for u in cands]
            u = pick_weighted(self.rng, cands, weights)
            self.add(_Game(t, u, "power"))
            for k in (t, u):
                need[k] = max(0, need[k] - 1)
                fbs_slots[k] -= 1

    def fcs_opponents(self, counts: dict[str, int]) -> None:
        cap = {f: min(self.rules.fcs_fbs_games_max, self.open_slots(f)) for f in self.fcs}
        order = sorted((k for k in self.fbs if counts[k] > 0), key=lambda k: self.rng.random())
        for k in order:
            for _ in range(counts[k]):
                cands = [f for f in self.fcs if cap[f] > 0 and _pair(k, f) not in self.met]
                if not cands:
                    raise SchedulingError("FCS teams can't take more FBS games")
                f = pick_weighted(self.rng, cands, [self.distance_weight(k, f) for f in cands])
                cap[f] -= 1
                self.add(_Game(k, f, "fcs"))

    def pair_slots(self, teams: list[str], remaining: dict[str, int],
                   weight: Callable[[str, str], float]) -> list[tuple[str, str]]:
        """Pairs filling every team's remaining slots, never conference mates or teams that
        already meet. The team with the most slots left goes first and picks a partner by
        weight times the partner's slots left (so no group is left holding all the open slots,
        as in the configuration model). A dead end is cleared by a random walk: the stuck team
        takes a partner from an existing pair, leaving that pair's other team short instead."""
        if sum(remaining.values()) % 2:
            raise SchedulingError("open slots don't pair up (an odd total)")
        pairs: list[tuple[str, str]] = []
        prio = {k: self.rng.random() for k in teams}

        def allowed(a: str, b: str) -> bool:
            return a != b and _pair(a, b) not in self.met and not self.same_conference(a, b)

        for _ in range(40 * sum(remaining.values()) + 1000):
            open_ = [k for k in teams if remaining[k] > 0]
            if not open_:
                return pairs
            t = max(open_, key=lambda k: (remaining[k], prio[k]))
            cands = [u for u in open_ if allowed(t, u)]
            if cands:
                u = pick_weighted(self.rng, cands, [weight(t, u) * remaining[u] for u in cands])
                pairs.append((t, u))
                self.met.add(_pair(t, u))
                remaining[t] -= 1
                remaining[u] -= 1
                continue
            swaps = [i for i, (x, y) in enumerate(pairs)
                     if t not in (x, y) and (allowed(t, x) or allowed(t, y))]
            if not swaps:
                raise SchedulingError(f"{t} has no possible opponent left")
            order = sorted(swaps, key=lambda i: self.rng.random())
            settled = self.settle(t, order, pairs, open_, remaining, allowed)
            if settled:
                continue
            x, y = pairs.pop(order[0])  # no swap settles it: move the shortage on
            self.met.discard(_pair(x, y))
            if not allowed(t, x):
                x, y = y, x
            pairs.append((t, x))
            self.met.add(_pair(t, x))
            remaining[t] -= 1
            remaining[y] += 1
        raise SchedulingError("non-conference pairing didn't finish")

    def settle(self, t: str, order: list[int], pairs: list[tuple[str, str]], open_: list[str],
               remaining: dict[str, int], allowed: Callable[[str, str], bool]) -> bool:
        """One swap that clears ``t``'s dead end: ``t`` takes x from a pair (x, y) and y takes
        a team with a slot open (``t`` itself when it has two)."""
        for i in order:
            for x, y in (pairs[i], pairs[i][::-1]):
                if not allowed(t, x):
                    continue
                for u in open_:
                    if u == x or (u == t and remaining[t] < 2) or not allowed(y, u):
                        continue
                    pairs[i] = (t, x)
                    pairs.append((y, u))
                    self.met.discard(_pair(x, y))
                    self.met.update((_pair(t, x), _pair(y, u)))
                    remaining[t] -= 1
                    remaining[u] -= 1
                    return True
        return False

    # ------------------------------------------------------------------ openers

    def fixed_weeks(self) -> dict[str, set[int]]:
        out: dict[str, set[int]] = defaultdict(set)
        for g in self.games:
            if g.fixed_week and g.off_grid is None and g.week is not None:
                for t in (g.a, g.b):
                    if g.week in out[t]:
                        raise SchedulingError(f"{t} has two fixed games in week {g.week}")
                    out[t].add(g.week)
        return out

    def grid_counts(self) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for g in self.games:
            if g.off_grid is None:
                counts[g.a] += 1
                counts[g.b] += 1
        return counts

    def openers(self) -> None:
        fixed = self.fixed_weeks()
        kick = self.rules.kickoff
        venues = sorted(kick.venues, key=lambda v: self.rng.random())
        cands = [g for g in self.games if g.origin in ("power", "open")
                 and self.cls(g.a) == self.cls(g.b) == "power"]
        for i in range(kick.games):
            pool = [g for g in cands if kick.week not in fixed[g.a] | fixed[g.b]]
            if not pool:
                break
            weights = [(self.teams[g.a].prestige + self.teams[g.b].prestige) ** 2 for g in pool]
            game = pick_weighted(self.rng, pool, weights)
            game.kickoff, game.site = True, venues[i % len(venues)]
            game.week, game.fixed_week = kick.week, True
            fixed[game.a].add(kick.week)
            fixed[game.b].add(kick.week)
            cands.remove(game)
        if self.calendar.week0_open:
            return
        first = self.calendar.weeks[0].number
        grid = self.grid_counts()
        pool = [g for g in self.games
                if g.origin in ("power", "open", "partner") and not g.fixed_week
                and first not in fixed[g.a] | fixed[g.b]
                and grid[g.a] == grid[g.b] == self.rules.fbs_games]
        for _ in range(self.rules.week0_games):
            if not pool:
                break
            game = pool[randint(self.rng, 0, len(pool) - 1)]
            game.week, game.fixed_week = first, True
            pool = [g for g in pool if not {g.a, g.b} & {game.a, game.b}]

    # ------------------------------------------------------------------ home and away

    def orient(self) -> None:
        guarantee = self.rules.pairing.guarantee_home
        for g in self.games:
            if g.host_rule == "fixed" or g.origin == "flex":
                continue
            ca, cb = self.cls(g.a), self.cls(g.b)
            if "fcs" in (ca, cb) and ca != cb:  # FBS teams host FCS ones
                g.home, g.host_rule = (g.a if ca != "fcs" else g.b), "fixed"
            elif {ca, cb} == {"power", "group"} and g.origin != "rivalry":
                power, group = (g.a, g.b) if ca == "power" else (g.b, g.a)
                g.home = power if self.rng.random() < guarantee else group
                g.host_rule = "preferred"
            else:
                g.home = g.a if self.rng.random() < 0.5 else g.b
        for conf in sorted(self.members):
            self.balance_conference(conf)
        hosts = {_pair(g.a, g.b): g.home for g in self.games if g.conference_game}
        for g in self.games:
            if g.origin == "flex":  # the team that visited in the conference game hosts
                host = hosts.get(_pair(g.a, g.b))
                g.home = g.other(host) if host is not None else g.a
                g.host_rule = "fixed"
        self.balance_totals()

    def balance_conference(self, conf: str) -> None:
        """Each team's conference home and away games within one of each other."""
        games = [g for g in self.games if g.conference_game and g.site is None
                 and self.teams[g.a].conference == conf]
        free = [g for g in games if g.host_rule != "fixed"]
        if not free:
            return
        home: dict[str, int] = defaultdict(int)
        played: dict[str, int] = defaultdict(int)
        for g in games:
            assert g.home is not None
            home[g.home] += 1
            played[g.a] += 1
            played[g.b] += 1

        def excess(t: str) -> int:  # home minus away
            return 2 * home[t] - played[t]

        for _ in range(4 * len(games)):
            moved = False
            for t in self.members[conf]:
                if excess(t) >= 2:
                    moved = _flip_chain(t, free, lambda y: excess(y) < 0, home, from_home=True)
                elif excess(t) <= -2:
                    moved = _flip_chain(t, free, lambda y: excess(y) > 0, home, from_home=False)
                if moved:
                    break
            if not moved:
                return

    def balance_totals(self) -> None:
        """Every team's home games into its class's range, flipping chains of free
        non-conference games first, then guarantee games, then conference games."""
        home: dict[str, int] = defaultdict(int)
        for g in self.games:
            if g.site is None:
                assert g.home is not None
                home[g.home] += 1
        bounds = {k: self.rules.classes[self.cls(k)].home for k in self.keys}
        flippable = [g for g in self.games if g.site is None and g.host_rule != "fixed"]
        levels = [
            [g for g in flippable if g.host_rule == "free" and not g.conference_game],
            [g for g in flippable if not g.conference_game],
            flippable,
        ]
        for games in levels:
            for _ in range(len(self.keys)):
                moved = False
                for k in self.keys:
                    lo, hi = bounds[k]
                    if home[k] > hi:
                        tests: tuple[Callable[[str], bool], ...] = (
                            lambda y: home[y] < bounds[y][0], lambda y: home[y] < bounds[y][1])
                        moved |= any(_flip_chain(k, games, test, home, from_home=True)
                                     for test in tests)
                    elif home[k] < lo:
                        tests = (lambda y: home[y] > bounds[y][1],
                                 lambda y: home[y] > bounds[y][0])
                        moved |= any(_flip_chain(k, games, test, home, from_home=False)
                                     for test in tests)
                if not moved:
                    break

    # ------------------------------------------------------------------ weeks

    def available_weeks(self) -> dict[str, list[int]]:
        first, last = self.calendar.weeks[0].number, self.calendar.last_week.number
        grid = self.grid_counts()
        in_week0 = {t for g in self.games if g.fixed_week and g.week == first
                    for t in (g.a, g.b)}
        out: dict[str, list[int]] = {}
        for k in self.keys:
            if self.teams[k].level == "FCS":
                weeks = list(range(first, self.calendar.fcs_last_week + 1))
            else:
                open0 = self.calendar.week0_open or k in in_week0
                weeks = list(range(first if open0 else first + 1, last + 1))
                if (len(weeks) - grid[k] > self.rules.max_byes and k not in in_week0
                        and weeks[0] == first):
                    weeks = weeks[1:]  # Army and Navy: Week 0 would be a third open date
                if not 1 <= len(weeks) - grid[k] <= self.rules.max_byes:
                    raise SchedulingError(f"{k}: {grid[k]} games in {len(weeks)} weeks")
            if grid[k] > len(weeks):
                raise SchedulingError(f"{k}: {grid[k]} games in {len(weeks)} weeks")
            out[k] = weeks
        return out

    def place(self) -> None:
        avail = {k: set(v) for k, v in self.available_weeks().items()}
        rules = self.rules.placement
        last = self.calendar.last_week.number
        grid = [i for i, g in enumerate(self.games) if g.off_grid is None]
        allowed: dict[int, list[int]] = {}
        cost: dict[int, dict[int, float]] = {}
        busy: dict[str, dict[int, int]] = defaultdict(dict)
        for i in grid:
            g = self.games[i]
            weeks = sorted(avail[g.a] & avail[g.b])
            if g.fixed_week:
                if g.week not in weeks:
                    raise SchedulingError(f"{g.a}-{g.b} can't be played in week {g.week}")
                assert g.week is not None
                weeks = [g.week]
                for t in (g.a, g.b):
                    if g.week in busy[t]:
                        raise SchedulingError(f"{t} has two fixed games in week {g.week}")
                    busy[t][g.week] = i
            allowed[i] = weeks
            cost[i] = {}
            for w in weeks:
                if g.conference_game:
                    c = rules.early_conference_cost if w < rules.conference_from else 0.0
                else:
                    c = rules.nonconference_week_cost * w
                    if w == last and g.origin not in ("flex", "rivalry"):
                        c += rules.nonconference_last_week_cost
                cost[i][w] = c + rules.jitter * self.rng.random()
        todo = [i for i in grid if not self.games[i].fixed_week]
        _Placer(self.games, allowed, cost, busy, self.rng).run(todo)

    # ------------------------------------------------------------------ output

    def output(self) -> tuple[ScheduledGame, ...]:
        out = []
        for g in self.games:
            assert g.week is not None and g.home is not None
            out.append(ScheduledGame(
                week=g.week, date=g.off_grid or self.calendar.week(g.week).saturday,
                home=g.home, away=g.other(g.home), neutral=g.site is not None,
                conference_game=g.conference_game, kind=self.kind(g), name=g.name,
                site=g.site))
        return tuple(sorted(out, key=lambda s: (s.week, s.date, s.home, s.away)))

    def kind(self, g: _Game) -> GameKind:
        if g.conference_game:
            return "conference"
        if g.origin in ("flex", "rivalry"):
            return g.origin
        if g.kickoff:
            return "kickoff"
        assert g.home is not None
        host, guest = self.cls(g.home), self.cls(g.other(g.home))
        if (host, guest) in (("power", "group"), ("power", "fcs"), ("group", "fcs")):
            return "guarantee"
        return "non-conference"


def _flip_chain(start: str, games: list[_Game], target: Callable[[str], bool],
                home: dict[str, int], *, from_home: bool) -> bool:
    """Find a chain of games from ``start`` to a team ``target`` accepts, each hosted by the
    team before it (or, without ``from_home``, by the team after it), and flip every host on it:
    ``start`` then hosts one game fewer (or more) and that team one more (or fewer), the teams
    between unchanged. Breadth first, so the shortest chain."""
    by_team: dict[str, list[_Game]] = defaultdict(list)
    for g in games:
        by_team[g.a].append(g)
        by_team[g.b].append(g)
    parent: dict[str, tuple[str, _Game] | None] = {start: None}
    queue = [start]
    for x in queue:
        for g in by_team[x]:
            y = g.other(x)
            if (g.home == x) != from_home or y in parent:
                continue
            parent[y] = (x, g)
            if not target(y):
                queue.append(y)
                continue
            node = y
            while (link := parent[node]) is not None:
                prev, game = link
                game.home = node if from_home else prev
                node = prev
            step = 1 if from_home else -1
            home[start] -= step
            home[y] += step
            return True
    return False


def _random_graph(nodes: list[str], degree: dict[str, int], forced: list[tuple[str, str]],
                  allowed: Callable[[str, str], bool], rng: random.Random,
                  attempts: int = 400) -> list[tuple[str, str]]:
    """Pairs giving every node exactly its degree and holding the forced pairs: Havel-Hakimi
    (the node with the most left takes those with the most left), ties broken at random."""
    for _ in range(attempts):
        pairs = list(forced)
        seen = {_pair(*p) for p in pairs}
        left = dict(degree)
        for a, b in forced:
            left[a] -= 1
            left[b] -= 1
        if any(v < 0 for v in left.values()):
            raise SchedulingError("a team has more forced pairs than conference games")
        prio = {n: rng.random() for n in nodes}
        while True:
            open_ = [n for n in nodes if left[n] > 0]
            if not open_:
                return pairs
            t = max(open_, key=lambda n: (left[n], prio[n]))
            cands = [u for u in open_ if u != t and _pair(t, u) not in seen and allowed(t, u)]
            if len(cands) < left[t]:
                break  # painted into a corner: start again
            draw = {u: rng.random() for u in cands}
            for u in sorted(cands, key=lambda u: (-left[u], draw[u]))[:left[t]]:
                pairs.append((t, u))
                seen.add(_pair(t, u))
                left[u] -= 1
            left[t] = 0
    raise SchedulingError("no pairing meets the conference's game counts")


class _Placer:
    """Puts every game in a week: always the game with the fewest free weeks next, to its
    cheapest; a Kempe-chain swap or an ejection when it has none."""

    def __init__(self, games: list[_Game], allowed: dict[int, list[int]],
                 cost: dict[int, dict[int, float]], busy: dict[str, dict[int, int]],
                 rng: random.Random) -> None:
        self.games = games
        self.allowed = allowed
        self.cost = cost
        self.busy = busy
        self.rng = rng
        self.ejected: dict[int, int] = defaultdict(int)
        self.by_team: dict[str, list[int]] = defaultdict(list)
        for i in allowed:
            self.by_team[games[i].a].append(i)
            self.by_team[games[i].b].append(i)

    def options(self, i: int) -> list[int]:
        g = self.games[i]
        ba, bb = self.busy[g.a], self.busy[g.b]
        return [w for w in self.allowed[i] if w not in ba and w not in bb]

    def assign(self, i: int, week: int) -> None:
        g = self.games[i]
        g.week = week
        self.busy[g.a][week] = i
        self.busy[g.b][week] = i

    def unassign(self, i: int) -> None:
        g = self.games[i]
        assert g.week is not None
        del self.busy[g.a][g.week]
        del self.busy[g.b][g.week]
        g.week = None

    def run(self, todo: list[int]) -> None:
        """Place every game in ``todo``; the others in ``busy`` stay unless ejected."""
        tie = {i: self.rng.random() for i in todo}  # random tie-breaks, drawn in order
        heap: list[tuple[int, float, int]] = []

        def push(j: int) -> None:
            if j not in tie:  # an ejected game placed before this run
                tie[j] = self.rng.random()
            heapq.heappush(heap, (len(self.options(j)), tie[j], j))

        pending = dict.fromkeys(todo)  # ordered, for membership
        for i in todo:
            push(i)
        budget = 80 * len(todo) + 2000
        while pending:
            budget -= 1
            if budget < 0 or not heap:
                raise SchedulingError("the weeks couldn't be fitted")
            n, _, i = heapq.heappop(heap)
            if i not in pending:
                continue
            options = self.options(i)
            if len(options) != n:  # stale: back in with the current count
                push(i)
                continue
            del pending[i]
            touched = [i]
            if options:
                self.assign(i, min(options, key=lambda w: self.cost[i][w]))
            elif not self.kempe(i, touched):
                for j in self.eject(i):
                    pending[j] = None
                    touched.append(j)
            for j in touched:  # their neighbours lost or gained a week
                g = self.games[j]
                for t in (g.a, g.b):
                    for k in self.by_team[t]:
                        if k in pending:
                            push(k)

    def kempe(self, i: int, touched: list[int]) -> bool:
        """Free a week for game i by trading weeks x and y along the alternating chain from one
        of its teams: x is free for the other team, y free for this one."""
        g = self.games[i]
        for start, other in ((g.b, g.a), (g.a, g.b)):
            for x in self.allowed[i]:
                if x in self.busy[other] or x not in self.busy[start]:
                    continue
                for y in self.allowed[i]:
                    if y == x or y in self.busy[start]:
                        continue
                    chain = self.chain(start, x, y)
                    if chain is None or self.chain_end(start, chain) == other:
                        continue
                    if not self.can_swap(chain, x, y):
                        continue
                    self.swap(chain, x, y)
                    self.assign(i, x)
                    touched.extend(chain)
                    return True
        return False

    def chain(self, start: str, x: int, y: int) -> list[int] | None:
        """The games along the x/y alternating chain from ``start`` (its x game first)."""
        out: list[int] = []
        node, week, other_week = start, x, y
        for _ in range(len(self.games)):
            j = self.busy[node].get(week)
            if j is None:
                return out
            out.append(j)
            node = self.games[j].other(node)
            week, other_week = other_week, week
        return None

    def chain_end(self, start: str, chain: list[int]) -> str:
        node = start
        for j in chain:
            node = self.games[j].other(node)
        return node

    def can_swap(self, chain: list[int], x: int, y: int) -> bool:
        """Every game on the chain may move: not fixed, and allowed in its new week."""
        for j in chain:
            g = self.games[j]
            if g.fixed_week or (y if g.week == x else x) not in self.allowed[j]:
                return False
        return True

    def swap(self, chain: list[int], x: int, y: int) -> None:
        moves = [(j, y if self.games[j].week == x else x) for j in chain]
        for j, _ in moves:
            self.unassign(j)
        for j, week in moves:
            self.assign(j, week)

    def eject(self, i: int) -> list[int]:
        """Put game i in the week where it clashes least, sending the clashing games back."""
        g = self.games[i]
        best: tuple[float, int] | None = None
        for w in self.allowed[i]:
            clash = [self.busy[t].get(w) for t in (g.a, g.b)]
            if any(j is not None and self.games[j].fixed_week for j in clash):
                continue
            ids = sorted({j for j in clash if j is not None})
            score = sum(1.0 + 0.5 * self.ejected[j] for j in ids) + 0.5 * self.rng.random()
            if best is None or score < best[0]:
                best = (score, w)
        if best is None:
            raise SchedulingError(f"{g.a}-{g.b} has no week to go in")
        week = best[1]
        out = sorted({j for t in (g.a, g.b) if (j := self.busy[t].get(week)) is not None})
        for j in out:
            self.unassign(j)
            self.ejected[j] += 1
        self.assign(i, week)
        return out
