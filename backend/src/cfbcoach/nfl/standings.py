"""NFL standings: division and conference tables with ties (a tie counts half a win), and the
NFL's tiebreaking procedures, which seed the playoffs.

Teams level on winning percentage are separated one at a time: the procedure finds the best of
the tied group, places it, and starts again from step 1 with the rest (the NFL: "when the first
place team has been identified, the remaining tied clubs revert to the first step"). A step that
leaves some teams level and drops others starts again from step 1 with those still level (two
left: the two-club steps).

**Division** (clubs in the same division):
1. head-to-head (the best percentage in games among the clubs);
2. division record; 3. common games; 4. conference record;
5. strength of victory (the combined percentage of the teams beaten);
6. strength of schedule (of every opponent); 7. a coin toss (a stream per tied group).

**Wild card and seeding** (clubs in different divisions): first every division's tied clubs are cut
to its best (the division order), then:
1. head-to-head, if the two played; with three or more, only a sweep: one club beat each of the
   others (it goes first) or lost to each of the others (it is dropped);
2. conference record; 3. common games, at least four (season.yaml); 4. strength of victory;
5. strength of schedule; 6. a coin toss.

The four division winners are seeds 1-4 by record (ties by the wild-card steps), the best three
others 5-7. Everything is the regular season's games only.
"""

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from cfbcoach.core.rng import derive_random, randint

EPS = 1e-9


@dataclass(frozen=True)
class NflResult:
    """A final regular-season game."""

    home: str
    away: str
    home_score: int
    away_score: int
    week: int = 0
    date: str = ""

    @property
    def tie(self) -> bool:
        return self.home_score == self.away_score

    @property
    def winner(self) -> str | None:
        if self.tie:
            return None
        return self.home if self.home_score > self.away_score else self.away

    def score_of(self, team: str) -> tuple[int, int]:
        """(``team``'s points, its opponent's)."""
        if team == self.home:
            return self.home_score, self.away_score
        return self.away_score, self.home_score

    def opponent(self, team: str) -> str:
        return self.away if team == self.home else self.home


@dataclass
class WLT:
    w: int = 0
    l: int = 0  # noqa: E741
    t: int = 0

    def add(self, points: int, against: int) -> None:
        if points > against:
            self.w += 1
        elif points < against:
            self.l += 1
        else:
            self.t += 1

    @property
    def games(self) -> int:
        return self.w + self.l + self.t

    @property
    def pct(self) -> float:
        """Winning percentage, a tie counting half; .000 with no games."""
        return (self.w + 0.5 * self.t) / self.games if self.games else 0.0

    def text(self) -> str:
        return f"{self.w}-{self.l}" + (f"-{self.t}" if self.t else "")


@dataclass
class TeamRecord:
    team: str
    overall: WLT = field(default_factory=WLT)
    division: WLT = field(default_factory=WLT)
    conference: WLT = field(default_factory=WLT)
    home: WLT = field(default_factory=WLT)
    away: WLT = field(default_factory=WLT)
    points_for: int = 0
    points_against: int = 0
    marks: list[str] = field(default_factory=list)  # W, L or T, game by game

    @property
    def streak(self) -> str:
        if not self.marks:
            return ""
        last = self.marks[-1]
        n = 0
        for m in reversed(self.marks):
            if m != last:
                break
            n += 1
        return f"{last}{n}"


Step = Callable[[list[str]], dict[str, float] | None]


class NflStandings:
    """The season's standings from its regular-season results."""

    def __init__(self, divisions: Mapping[str, Sequence[str]],
                 conferences: Mapping[str, Sequence[str]], results: Sequence[NflResult], *,
                 seed: int, season: int, common_min: int = 4) -> None:
        self.divisions = {d: list(keys) for d, keys in divisions.items()}
        self.conferences = {c: list(ds) for c, ds in conferences.items()}
        self.division_of = {k: d for d, keys in divisions.items() for k in keys}
        self.conference_of = {k: c for c, ds in conferences.items() for d in ds
                              for k in divisions[d]}
        self.seed, self.season, self.common_min = seed, season, common_min
        self.results = sorted(results, key=lambda r: (r.week, r.date, r.home))
        self.records = {k: TeamRecord(k) for k in self.division_of}
        self.games: dict[str, list[NflResult]] = defaultdict(list)
        for r in self.results:
            for team in (r.home, r.away):
                if team not in self.records:
                    continue
                pts, opp = r.score_of(team)
                rec = self.records[team]
                rec.overall.add(pts, opp)
                (rec.home if team == r.home else rec.away).add(pts, opp)
                other = r.opponent(team)
                if self.division_of.get(other) == self.division_of[team]:
                    rec.division.add(pts, opp)
                if self.conference_of.get(other) == self.conference_of[team]:
                    rec.conference.add(pts, opp)
                rec.points_for += pts
                rec.points_against += opp
                rec.marks.append("W" if pts > opp else "L" if pts < opp else "T")
                self.games[team].append(r)
        self.reasons: dict[str, str] = {}  # the step that placed a team above those level with it
        self._division_orders: dict[str, list[str]] = {}

    # ------------------------------------------------------------------ what the steps read

    def pct(self, team: str) -> float:
        return self.records[team].overall.pct

    def _against(self, team: str, opponents: set[str]) -> WLT:
        out = WLT()
        for r in self.games[team]:
            if r.opponent(team) in opponents:
                out.add(*r.score_of(team))
        return out

    def _opponents(self, team: str) -> set[str]:
        return {r.opponent(team) for r in self.games[team]}

    def head_to_head(self, group: list[str]) -> dict[str, float] | None:
        members = set(group)
        records = {t: self._against(t, members - {t}) for t in group}
        if any(rec.games == 0 for rec in records.values()):
            return None
        return {t: rec.pct for t, rec in records.items()}

    def sweep(self, group: list[str]) -> dict[str, float] | None:
        """The wild card's head-to-head: with two clubs, their games; with more, a sweep only."""
        if len(group) == 2:
            return self.head_to_head(group)
        for t in group:
            others = [o for o in group if o != t]
            recs = [self._against(t, {o}) for o in others]
            if all(r.games and r.w == r.games for r in recs):
                return {o: (1.0 if o == t else 0.0) for o in group}
            if all(r.games and r.l == r.games for r in recs):
                return {o: (0.0 if o == t else 1.0) for o in group}
        return None

    def division_record(self, group: list[str]) -> dict[str, float]:
        return {t: self.records[t].division.pct for t in group}

    def conference_record(self, group: list[str]) -> dict[str, float]:
        return {t: self.records[t].conference.pct for t in group}

    def common_games(self, group: list[str], minimum: int) -> dict[str, float] | None:
        common = set.intersection(*(self._opponents(t) for t in group)) - set(group)
        if not common:
            return None
        records = {t: self._against(t, common) for t in group}
        if any(rec.games < max(1, minimum) for rec in records.values()):
            return None
        return {t: rec.pct for t, rec in records.items()}

    def strength_of_victory(self, group: list[str]) -> dict[str, float]:
        out = {}
        for t in group:
            beaten = WLT()
            for r in self.games[t]:
                if r.winner == t:
                    o = self.records[r.opponent(t)].overall
                    beaten.w, beaten.l, beaten.t = beaten.w + o.w, beaten.l + o.l, beaten.t + o.t
            out[t] = beaten.pct
        return out

    def strength_of_schedule(self, group: list[str]) -> dict[str, float]:
        out = {}
        for t in group:
            total = WLT()
            for r in self.games[t]:
                o = self.records[r.opponent(t)].overall
                total.w, total.l, total.t = total.w + o.w, total.l + o.l, total.t + o.t
            out[t] = total.pct
        return out

    # ------------------------------------------------------------------ the procedures

    def _division_steps(self) -> list[tuple[str, Step]]:
        return [("head-to-head", self.head_to_head),
                ("division record", self.division_record),
                ("common games", lambda g: self.common_games(g, 1)),
                ("conference record", self.conference_record),
                ("strength of victory", self.strength_of_victory),
                ("strength of schedule", self.strength_of_schedule)]

    def _wild_card_steps(self) -> list[tuple[str, Step]]:
        return [("head-to-head", self.sweep),
                ("conference record", self.conference_record),
                ("common games", lambda g: self.common_games(g, self.common_min)),
                ("strength of victory", self.strength_of_victory),
                ("strength of schedule", self.strength_of_schedule)]

    def _coin_toss(self, group: list[str]) -> str:
        ordered = sorted(group)
        rng = derive_random(self.seed, "nfl-tiebreak", self.season, *ordered)
        return ordered[randint(rng, 0, len(ordered) - 1)]

    def _best(self, group: list[str], steps: list[tuple[str, Step]]) -> tuple[str, str | None]:
        """The best of ``group`` (all level on percentage) and the step that decided it."""
        if len(group) == 1:
            return group[0], None
        for name, step in steps:
            values = step(group)
            if values is None:
                continue
            top = max(values.values())
            best = [t for t in group if values[t] >= top - EPS]
            if len(best) < len(group):
                if len(best) == 1:
                    return best[0], name
                return self._best(best, steps)[0], name
        return self._coin_toss(group), "coin toss"

    def _order(self, teams: Sequence[str], pick: Callable[[list[str]], tuple[str, str | None]]
               ) -> list[str]:
        """``teams`` best first: by percentage, then the procedure one team at a time."""
        if not self.results:  # before the season: the teams' own order
            return list(teams)
        out: list[str] = []
        by_pct: dict[float, list[str]] = defaultdict(list)
        for t in teams:
            by_pct[round(self.pct(t), 9)].append(t)
        for pct in sorted(by_pct, reverse=True):
            group = list(by_pct[pct])
            while group:
                best, reason = pick(group)
                if reason is not None and len(group) > 1:
                    self.reasons.setdefault(best, reason)
                out.append(best)
                group.remove(best)
        return out

    def division_order(self, division: str) -> list[str]:
        if division not in self._division_orders:
            steps = self._division_steps()
            self._division_orders[division] = self._order(
                self.divisions[division], lambda g: self._best(g, steps))
        return self._division_orders[division]

    def _wild_card_pick(self, group: list[str]) -> tuple[str, str | None]:
        """The wild-card procedure: each division's tied clubs cut to its best first."""
        tops: dict[str, str] = {}
        for t in group:
            d = self.division_of[t]
            place = self.division_order(d).index(t)
            if d not in tops or place < self.division_order(d).index(tops[d]):
                tops[d] = t
        cut = [t for t in group if tops[self.division_of[t]] == t]
        return self._best(cut, self._wild_card_steps())

    def division_winners(self, conference: str) -> list[str]:
        return [self.division_order(d)[0] for d in self.conferences[conference]]

    def conference_order(self, conference: str) -> list[str]:
        """Every team of the conference as seeded: the division winners 1-4, then the rest."""
        winners = self.division_winners(conference)
        rest = [t for d in self.conferences[conference] for t in self.division_order(d)
                if t not in winners]
        return self._order(winners, self._wild_card_pick) + self._order(rest,
                                                                        self._wild_card_pick)

    def seeds(self, conference: str, n: int = 7) -> list[str]:
        return self.conference_order(conference)[:n]

    def league_order(self) -> list[str]:
        """Every team by record (ties by the wild-card steps)."""
        return self._order(list(self.division_of), self._wild_card_pick)


def team_results(rows: Sequence[Any], key_of: Mapping[int, str]) -> list[NflResult]:
    """NflResults from ``nfl_game`` rows (final regular-season ones)."""
    return [NflResult(home=key_of[r.home_id], away=key_of[r.away_id],
                      home_score=int(r.home_score), away_score=int(r.away_score),
                      week=int(r.week), date=str(r.date)) for r in rows]
