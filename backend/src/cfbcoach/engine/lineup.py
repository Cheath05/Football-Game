"""Who plays: every player's composites, the automatic depth chart, rotation, and the eleven a
formation or a front puts on the field.

**Composites** (composites.yaml) are weighted averages of a few ratings, on the ratings' 0-99
scale. Every player gets all of them, worked out once per player and set of ratings and reused
from game to game (``CompositeSpec.values``), so a season's games don't recompute them.

**The depth chart** ranks each position's players by a position composite (``depth``) and keeps
the top ``chart`` of them; a position short of players borrows from its ``fallback`` positions.
Charts never share a player, so a lineup never has anyone twice.

**Rotation** shares snaps between a starter and a backup (RB1 and RB2, the defensive line, the
third and fourth receivers...). Each pair has a share, and an accumulator decides the snaps, so
over a game the backup plays exactly his share, spread evenly, with no random draws.
"""

from collections.abc import Callable, Mapping

from cfbcoach.defs.loader import DefinitionError
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.engine.config import CompositesDef, Formation, Front
from cfbcoach.engine.inputs import PlayerInput, TeamInput
from cfbcoach.engine.state import N_STATS

# The composites the engine reads, in the order a player's values are kept.
COMPOSITES: tuple[str, ...] = (
    "acc_s", "acc_m", "acc_d", "poise", "on_run", "arm", "decide", "fake", "escape",
    "vision", "elusive", "power", "speed", "security",
    "route_s", "route_m", "route_d", "hands", "traffic",
    "pass_block", "run_block", "lead_block",
    "pass_rush", "run_stop", "tackling", "pursuit", "man", "zone", "press", "ball", "hit",
    "leg", "aim", "returns", "snap",
)
_INJURY = ATTRIBUTE_KEYS.index("injury")
OFFENSE_POSITIONS = frozenset({"QB", "RB", "FB", "WR", "TE", "OT", "OG", "C"})
# Resting the starters (garbage time): how far down each position's chart the second string is.
SECOND_STRING = {"QB": 1, "RB": 1, "FB": 1, "WR": 3, "TE": 1, "OT": 2, "OG": 2, "C": 1,
                 "EDGE": 2, "DT": 2, "LB": 3, "CB": 2, "S": 2}
DEFENSE_POSITIONS = frozenset({"EDGE", "DT", "LB", "CB", "S"})
_CACHE_LIMIT = 60_000  # players' composites kept (a whole world is about 12,000)


class CompositeSpec:
    """composites.yaml compiled: each composite's (rating index, weight) terms with the weights
    normalised, the position composites for the depth chart, and the chart rules."""

    def __init__(self, d: CompositesDef, offset: Mapping[str, float] | None = None,
                 stretch: float = 1.0, centre: Mapping[str, float] | None = None) -> None:
        missing = sorted(set(COMPOSITES) - set(d.composites))
        extra = sorted(set(d.composites) - set(COMPOSITES))
        if missing or extra:
            raise DefinitionError(f"composites.yaml: missing {missing}, unknown {extra}")
        index = {k: i for i, k in enumerate(ATTRIBUTE_KEYS)}
        terms = []
        for name in COMPOSITES:
            weights = {k: w for k, w in d.composites[name].items() if w > 0}
            total = sum(weights.values())
            terms.append(tuple(sorted((index[k], w / total) for k, w in weights.items())))
        self.terms: tuple[tuple[tuple[int, float], ...], ...] = tuple(terms)
        position = {k: i for i, k in enumerate(COMPOSITES)}
        self.depth: dict[str, tuple[tuple[int, float], ...]] = {}
        for pos, weights in d.depth.items():
            total = sum(w for w in weights.values() if w > 0)
            self.depth[pos] = tuple(sorted((position[k], w / total)
                                           for k, w in weights.items() if w > 0))
        self.chart = dict(d.chart)
        self.fallback = {pos: tuple(v) for pos, v in d.fallback.items()}
        self.rotation: tuple[tuple[str, int, int, float], ...] = tuple(
            (pos, a, b, share) for pos, a, b, share in d.rotation)
        self._cache: dict[tuple[int, tuple[int, ...]], tuple[float, ...]] = {}
        # A league's rating scale moved onto College Football's (tuning.yaml ``ratings``): each
        # composite's distance from the league's ``centre`` times ``stretch``, plus ``offset``
        # rating points. None (college football) leaves the composites as they are.
        self.offset: tuple[float, ...] | None = None
        self.stretch = stretch
        self.centre: tuple[float, ...] = ()
        for name, table in (("offset", offset), ("centre", centre)):
            unknown = sorted(set(table or {}) - set(COMPOSITES))
            if unknown:
                raise DefinitionError(f"ratings.{name}: unknown composites {unknown}")
        if offset or stretch != 1.0:
            if stretch != 1.0 and (centre is None or set(centre) != set(COMPOSITES)):
                raise DefinitionError("ratings.stretch needs a centre for every composite")
            self.offset = tuple(float((offset or {}).get(k, 0.0)) for k in COMPOSITES)
            self.centre = tuple(float((centre or {}).get(k, 0.0)) for k in COMPOSITES)

    def values(self, p: PlayerInput) -> tuple[float, ...]:
        """``p``'s composites in COMPOSITES order (sums in a fixed order: the same on every
        platform)."""
        key = (p.id, p.ratings)
        got = self._cache.get(key)
        if got is None:
            r = p.ratings
            got = tuple(sum(w * r[i] for i, w in terms) for terms in self.terms)
            if self.offset is not None:
                k = self.stretch - 1.0
                got = tuple(v + o + k * (v - c)
                            for v, o, c in zip(got, self.offset, self.centre, strict=True))
            if len(self._cache) >= _CACHE_LIMIT:
                self._cache.clear()
            self._cache[key] = got
        return got

    def depth_score(self, comp: tuple[float, ...], pos: str) -> float:
        return sum(w * comp[i] for i, w in self.depth[pos])


class Man:
    """A player in a game: who he is, his composites, whether he's out, and his statistics
    (``st``, indexed by the constants in ``state.py``)."""

    __slots__ = ("comp", "id", "injury", "jersey", "name", "out", "overall", "pos", "side", "st",
                 *COMPOSITES)

    def __init__(self, p: PlayerInput, side: int, comp: tuple[float, ...]) -> None:
        self.id = p.id
        self.name = p.name
        self.pos = p.pos
        self.jersey = p.jersey
        self.side = side
        self.overall = p.overall
        self.injury = p.ratings[_INJURY]
        self.out = False
        self.st = [0] * N_STATS
        self.comp = comp
        (self.acc_s, self.acc_m, self.acc_d, self.poise, self.on_run, self.arm, self.decide,
         self.fake, self.escape, self.vision, self.elusive, self.power, self.speed,
         self.security, self.route_s, self.route_m, self.route_d, self.hands, self.traffic,
         self.pass_block, self.run_block, self.lead_block, self.pass_rush, self.run_stop,
         self.tackling, self.pursuit, self.man, self.zone, self.press, self.ball, self.hit,
         self.leg, self.aim, self.returns, self.snap) = comp

    def ref(self) -> dict[str, object]:
        """The report's PlayerRef."""
        return {"id": self.id, "name": self.name, "pos": self.pos, "jersey": self.jersey}

    def __repr__(self) -> str:
        return f"Man({self.id} {self.name} {self.pos})"


class Roster:
    """A team's players for one game: the depth chart, rotation, lineups and specialists."""

    __slots__ = ("acc", "charts", "coverage", "eff", "kr", "men", "pr", "side", "spec",
                 "_returners", "_rot_def", "_rot_off")

    def __init__(self, team: TeamInput, side: int, spec: CompositeSpec) -> None:
        if not team.players:
            raise ValueError(f"{team.key}: no players")
        self.side = side
        self.spec = spec
        self.men = [Man(p, side, spec.values(p)) for p in team.players]
        by_pos: dict[str, list[Man]] = {pos: [] for pos in POSITION_KEYS}
        for m in self.men:
            by_pos[m.pos].append(m)
        self.charts: dict[str, list[Man]] = {}
        stored = dict(team.depth)
        if stored:
            self._stored(stored)
        else:
            for pos in POSITION_KEYS:
                ranked = sorted(by_pos[pos], key=self._rank(pos))
                self.charts[pos] = ranked[: spec.chart[pos]]
        for pos in POSITION_KEYS:
            self._fill(pos)
        self.eff: dict[str, list[Man]] = {pos: list(c) for pos, c in self.charts.items()}
        self.acc = [0.0] * len(spec.rotation)
        self._rot_off = self._rotation(OFFENSE_POSITIONS)
        self._rot_def = self._rotation(DEFENSE_POSITIONS)
        self.kr: Man = self.men[0]
        self.pr: Man = self.men[0]
        self.coverage: list[Man] = []
        self._returners = team.returners
        self._specials()

    def _stored(self, stored: dict[str, tuple[int, ...]]) -> None:
        """A stored depth chart: each position's listed players who are here, in order, up to
        its size; a player listed twice keeps his first place (positions in POSITION_KEYS'
        order). The rest is filled the automatic way (``_fill``)."""
        by_id = {m.id: m for m in self.men}
        taken: set[int] = set()
        for pos in POSITION_KEYS:
            line: list[Man] = []
            for pid in stored.get(pos, ()):
                m = by_id.get(pid)
                if m is not None and pid not in taken and len(line) < self.spec.chart[pos]:
                    line.append(m)
                    taken.add(pid)
            self.charts[pos] = line

    # --- The chart -----------------------------------------------------------------------------

    def _rank(self, pos: str) -> Callable[[Man], tuple[float, int, int]]:
        """Best first at ``pos``: its position composite, then overall, then id."""
        spec = self.spec

        def key(m: Man) -> tuple[float, int, int]:
            return (-spec.depth_score(m.comp, pos), -m.overall, m.id)
        return key

    def _charted(self) -> set[int]:
        return {m.id for chart in self.charts.values() for m in chart}

    def _fill(self, pos: str) -> None:
        """Fill ``pos``'s chart up to its size with players nobody has charted: its own spares
        first, then its fallback positions', then anyone's, best first at ``pos``."""
        need = self.spec.chart[pos] - len(self.charts[pos])
        if need <= 0:
            return
        charted = self._charted()
        for group in ((pos,), self.spec.fallback[pos], tuple(POSITION_KEYS)):
            pool = [m for m in self.men if m.pos in group and not m.out and m.id not in charted]
            pool.sort(key=self._rank(pos))
            for m in pool[:need]:
                self.charts[pos].append(m)
                charted.add(m.id)
            need = self.spec.chart[pos] - len(self.charts[pos])
            if need <= 0:
                return

    def _rotation(self, unit: frozenset[str]) -> tuple[tuple[str, tuple[tuple[int, int, int,
                                                                              float], ...]], ...]:
        by_pos: dict[str, list[tuple[int, int, int, float]]] = {}
        for i, (pos, a, b, share) in enumerate(self.spec.rotation):
            if pos in unit:
                by_pos.setdefault(pos, []).append((i, a, b, share))
        return tuple((pos, tuple(entries)) for pos, entries in by_pos.items())

    def rotate(self, offense: bool) -> None:
        """The next snap's rotation for the unit going out: each backup comes in on his share of
        the snaps."""
        acc = self.acc
        charts, eff = self.charts, self.eff
        for pos, entries in (self._rot_off if offense else self._rot_def):
            chart = charts[pos]
            line = chart  # copied only on a snap someone rotates in (eff is never changed in place)
            n = len(chart)
            for i, a, b, share in entries:
                v = acc[i] + share
                if v >= 1.0:
                    v -= 1.0
                    if b < n:
                        if line is chart:
                            line = list(chart)
                        line[a], line[b] = line[b], line[a]
                acc[i] = v
            eff[pos] = line

    def at(self, pos: str, spot: int, used: list[Man]) -> Man:
        """The player at ``pos``'s ``spot`` this snap, or a spare when the chart is too short."""
        line = self.eff[pos]
        if spot < len(line):
            return line[spot]
        return self._spare(pos, used)

    def _spare(self, pos: str, used: list[Man]) -> Man:
        taken = {m.id for m in used}
        for group in (self.spec.fallback[pos], tuple(POSITION_KEYS)):
            for p in group:
                for m in reversed(self.eff[p]):
                    if m.id not in taken and not m.out:
                        return m
        for m in self.men:  # a team down to its last men: anyone not already out there
            if m.id not in taken:
                return m
        return self.men[0]

    # --- Lineups -------------------------------------------------------------------------------

    def offense(self, formation: Formation, rest: bool = False) -> list[Man]:
        """The eleven for ``formation``: QB, LT, LG, C, RG, RT, then X, Z, SLOT, Y, RB. With
        ``rest``, the second string."""
        if rest:
            out: list[Man] = []
            for pos, spot in (("QB", 0), ("OT", 0), ("OG", 0), ("C", 0), ("OG", 1), ("OT", 1),
                              *formation.roles):
                out.append(self.at(pos, spot + SECOND_STRING[pos], out))
            return out
        eff = self.eff
        ot, og = eff["OT"], eff["OG"]
        out = []
        out.append(eff["QB"][0] if eff["QB"] else self._spare("QB", out))
        out.append(ot[0] if ot else self._spare("OT", out))
        out.append(og[0] if og else self._spare("OG", out))
        out.append(eff["C"][0] if eff["C"] else self._spare("C", out))
        out.append(og[1] if len(og) > 1 else self._spare("OG", out))
        out.append(ot[1] if len(ot) > 1 else self._spare("OT", out))
        for pos, spot in formation.roles:
            try:
                out.append(eff[pos][spot])
            except IndexError:  # a chart run short (injuries): a spare
                out.append(self._spare(pos, out))
        return out

    def defense(self, front: Front, rest: bool = False) -> list[Man]:
        """The eleven for ``front``, in its slots' order (with ``rest``, the second string)."""
        out: list[Man] = []
        if rest:
            for _, pos, spot in front.slots:
                out.append(self.at(pos, spot + SECOND_STRING[pos], out))
            return out
        eff = self.eff
        for _, pos, spot in front.slots:
            try:
                out.append(eff[pos][spot])
            except IndexError:  # a chart run short (injuries): a spare
                out.append(self._spare(pos, out))
        return out

    def specialist(self, pos: str) -> Man:
        line = self.charts[pos]
        return line[0] if line else self._spare(pos, [])

    # --- Specialists and injuries ------------------------------------------------------------

    def _specials(self) -> None:
        c = self.charts
        kr = c["RB"][1:3] + c["WR"][2:6] + c["CB"][1:5]
        pr = c["WR"][1:5] + c["CB"][1:5]
        self.kr = max(kr or c["RB"] or self.men, key=lambda m: (m.returns, -m.id))
        self.pr = max(pr or c["WR"] or self.men, key=lambda m: (m.returns, -m.id))
        kick, punt = self._returners
        for pid, slot in ((kick, "kr"), (punt, "pr")):  # the depth chart's returners, if here
            chosen = next((m for m in self.men if m.id == pid and not m.out), None)
            if chosen is not None:
                setattr(self, slot, chosen)
        cover = (c["LB"][2:6] + c["S"][2:5] + c["CB"][3:6] + c["RB"][2:4] + c["WR"][4:7]
                 + c["TE"][2:4])
        if len(cover) < 6:
            cover += c["LB"][:2] + c["S"][:2]
        self.coverage = cover or list(self.men)

    def remove(self, man: Man) -> None:
        """``man`` is out for the game: the next man up takes his place."""
        man.out = True
        for pos, chart in self.charts.items():
            if man in chart:
                chart.remove(man)
                self._fill(pos)
                self.eff[pos] = list(chart)
        self._specials()


def auto_depth(team: TeamInput, spec: CompositeSpec) -> dict[str, list[int]]:
    """The automatic depth chart the engine would play ``team`` with (no stored chart), each
    position's player ids best first, plus "KR" and "PR": what the career fills a chart from."""
    plain = TeamInput(team.key, team.school, team.nickname, team.abbr, team.color_primary,
                      team.color_secondary, team.level, team.players, team.offense, team.defense)
    roster = Roster(plain, 0, spec)
    chart = {pos: [m.id for m in line] for pos, line in roster.charts.items()}
    chart["KR"] = [roster.kr.id]
    chart["PR"] = [roster.pr.id]
    return chart
