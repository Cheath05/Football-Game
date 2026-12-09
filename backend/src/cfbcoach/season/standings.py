"""Conference standings with the common FBS tiebreakers.

Teams are ranked by conference winning percentage (records differ in length: in 2026 some ACC
teams play 8 conference games and some 9). Teams level on it are separated one at a time: the
procedure finds the best of the tied group, places it, and starts again with the rest, as the
conferences do when seeding. A step that splits a tie without settling it starts the procedure
again for the teams still level; a tie down to two uses the two-team steps.

Two teams: head-to-head; record against common conference opponents; record against the
highest-placed common opponent, working down the standings; the overall winning percentage (so
the better record is higher when the conference's own steps can't split them); the combined
conference winning percentage of their conference opponents; a rating passed in (the
conferences use a computer-ranking composite here); then a seeded draw.

Before the conference's first game (no conference games among the teams yet) the table is
ordered by overall winning percentage instead, then the same steps.

Three or more: as above, except that head-to-head counts only when every tied team played every
other one (the combined record in those games).

"Placed" uses winning percentage, so opponents level with each other count as one group, as
the conferences' "record against the tied teams as a group" rule asks.
"""

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from cfbcoach.core.rng import derive_random
from cfbcoach.season.results import GameResult


@dataclass(frozen=True)
class StandingRow:
    team: str
    position: int  # 1 is first (inside its division when the conference has divisions)
    division: str | None
    conference_wins: int
    conference_losses: int
    wins: int
    losses: int
    points_for: int
    points_against: int
    streak: str  # "W3", "L1"; "" before the first game
    tiebreak: str | None  # the rule that put it above the teams it was level with

    @property
    def conference_pct(self) -> float:
        return _pct(self.conference_wins, self.conference_losses)


def _pct(wins: int, losses: int) -> float:
    """Winning percentage; with no games, .500 (between a 1-0 and an 0-1 team)."""
    return wins / (wins + losses) if wins + losses else 0.5


# A step gives each tied team a value (higher is better), or None when it doesn't apply.
Step = Callable[[list[str]], dict[str, float] | None]


class _Conference:
    """The conference games among ``teams`` and what the tiebreakers read from them."""

    def __init__(self, teams: Sequence[str], results: Sequence[GameResult],
                 ratings: Mapping[str, float] | None, draw_seed: int) -> None:
        self.teams = list(teams)
        members = set(teams)
        self.games = [r for r in results
                      if r.conference and r.home in members and r.away in members]
        self.wins: dict[str, int] = defaultdict(int)
        self.losses: dict[str, int] = defaultdict(int)
        self.beat: dict[tuple[str, str], int] = defaultdict(int)  # (winner, loser) -> times
        self.opponents: dict[str, list[str]] = defaultdict(list)  # one entry per game
        for g in self.games:
            self.wins[g.winner] += 1
            self.losses[g.loser] += 1
            self.beat[g.winner, g.loser] += 1
            self.opponents[g.home].append(g.away)
            self.opponents[g.away].append(g.home)
        self.ratings = ratings
        self.draw_seed = draw_seed
        self.overall_wins: dict[str, int] = defaultdict(int)
        self.overall_losses: dict[str, int] = defaultdict(int)
        for r in results:
            for t in (r.home, r.away):
                if t in members:
                    if r.winner == t:
                        self.overall_wins[t] += 1
                    else:
                        self.overall_losses[t] += 1

    @property
    def by_overall(self) -> bool:
        """No conference game played yet: the table goes by overall records."""
        return not self.games

    def pct(self, team: str) -> float:
        return _pct(self.wins[team], self.losses[team])

    def overall_pct(self, team: str) -> float:
        return _pct(self.overall_wins[team], self.overall_losses[team])

    def played(self, a: str, b: str) -> bool:
        return self.beat[a, b] + self.beat[b, a] > 0

    def record_against(self, team: str, opponents: Sequence[str]) -> float:
        wins = sum(self.beat[team, o] for o in opponents)
        losses = sum(self.beat[o, team] for o in opponents)
        return _pct(wins, losses)

    # ---------------------------------------------------------------- the steps

    def head_to_head(self, group: list[str]) -> dict[str, float] | None:
        if len(group) == 2:
            a, b = group
            if not self.played(a, b):
                return None
            return {a: self.beat[a, b], b: self.beat[b, a]}
        if not all(self.played(a, b) for i, a in enumerate(group) for b in group[i + 1:]):
            return None
        return {t: self.record_against(t, [o for o in group if o != t]) for t in group}

    def common_opponents(self, group: list[str]) -> list[str]:
        """Conference teams outside the group that every team in it played."""
        tied = set(group)
        return [o for o in self.teams
                if o not in tied and all(self.played(t, o) for t in group)]

    def against_common(self, group: list[str]) -> dict[str, float] | None:
        common = self.common_opponents(group)
        if not common:
            return None
        return {t: self.record_against(t, common) for t in group}

    def against_highest_placed(self, group: list[str]) -> dict[str, float] | None:
        """Down the standings, a level of opponents at a time, until one separates them."""
        common = self.common_opponents(group)
        levels: dict[float, list[str]] = defaultdict(list)
        for o in common:
            levels[self.pct(o)].append(o)
        for level in sorted(levels, reverse=True):
            values = {t: self.record_against(t, levels[level]) for t in group}
            if len(set(values.values())) > 1:
                return values
        return None

    def overall(self, group: list[str]) -> dict[str, float] | None:
        return {t: self.overall_pct(t) for t in group}

    def opponents_pct(self, group: list[str]) -> dict[str, float] | None:
        values: dict[str, float] = {}
        for t in group:
            wins = sum(self.wins[o] for o in self.opponents[t])
            losses = sum(self.losses[o] for o in self.opponents[t])
            values[t] = _pct(wins, losses)
        return values

    def rating(self, group: list[str]) -> dict[str, float] | None:
        if self.ratings is None or any(t not in self.ratings for t in group):
            return None
        return {t: self.ratings[t] for t in group}

    def draw(self, group: list[str]) -> dict[str, float] | None:
        # Keyed by the team, so a team's draw doesn't depend on who else is tied.
        return {t: derive_random(self.draw_seed, "standings-draw", t).random() for t in group}

    @property
    def steps(self) -> tuple[tuple[str, Step], ...]:
        return (
            ("head-to-head", self.head_to_head),
            ("common opponents", self.against_common),
            ("highest-placed common opponent", self.against_highest_placed),
            ("overall record", self.overall),
            ("opponents' record", self.opponents_pct),
            ("rating", self.rating),
            ("draw", self.draw),
        )

    # ---------------------------------------------------------------- ordering

    def best_of(self, group: list[str]) -> tuple[str, str]:
        """The team the tiebreakers put first among ``group`` (2 or more), and the rule."""
        for name, step in self.steps:
            values = step(group)
            if values is None:
                continue
            top = max(values.values())
            leaders = [t for t in group if values[t] == top]
            if len(leaders) == 1:
                return leaders[0], name
            if len(leaders) < len(group):
                return self.best_of(leaders)  # a reduced tie starts the procedure again
        return min(group), "draw"  # only when two draws collide exactly

    def order(self, teams: Sequence[str]) -> list[tuple[str, str | None]]:
        """``teams`` in standings order, each with the tiebreak that placed it, if one did."""
        levels: dict[float, list[str]] = defaultdict(list)
        for t in teams:
            levels[self.overall_pct(t) if self.by_overall else self.pct(t)].append(t)
        ordered: list[tuple[str, str | None]] = []
        for level in sorted(levels, reverse=True):
            remaining = sorted(levels[level])
            while len(remaining) > 1:
                top, rule = self.best_of(remaining)
                ordered.append((top, rule))
                remaining.remove(top)
            ordered.extend((t, None) for t in remaining)
        return ordered


def conference_standings(teams: Sequence[str], results: Sequence[GameResult], *,
                         divisions: Mapping[str, Sequence[str]] | None = None,
                         ratings: Mapping[str, float] | None = None,
                         draw_seed: int = 0) -> tuple[StandingRow, ...]:
    """A conference's table. ``results`` may hold every game of the season: conference games
    between members (``conference=True``) rank the teams, and all of a team's games make its
    overall record, points and streak. With ``divisions`` (division -> teams, in display order),
    each division is ranked on its own. ``ratings`` (higher is better) is the last tiebreak
    before the draw; seed the draw per season and conference, for example
    ``derive_seed(seed, "standings", season, conference)``."""
    table = _Conference(teams, results, ratings, draw_seed)
    groups: list[tuple[str | None, Sequence[str]]] = (
        [(None, teams)] if divisions is None else list(divisions.items()))
    if divisions is not None:
        listed = sorted(t for members in divisions.values() for t in members)
        if listed != sorted(teams):
            raise ValueError("divisions must list every team once")
    rows: list[StandingRow] = []
    for division, members in groups:
        for position, (team, rule) in enumerate(table.order(members), start=1):
            rows.append(_row(team, position, division, table, results, rule))
    return tuple(rows)


def _row(team: str, position: int, division: str | None, table: _Conference,
         results: Sequence[GameResult], rule: str | None) -> StandingRow:
    games = sorted((r for r in results if r.involves(team)), key=lambda r: r.week)
    wins = sum(1 for g in games if g.winner == team)
    scored = sum(g.points(team)[0] for g in games)
    allowed = sum(g.points(team)[1] for g in games)
    streak = ""
    if games:
        won_last = games[-1].winner == team
        run = 0
        for g in reversed(games):
            if (g.winner == team) != won_last:
                break
            run += 1
        streak = f"{'W' if won_last else 'L'}{run}"
    return StandingRow(team=team, position=position, division=division,
                       conference_wins=table.wins[team], conference_losses=table.losses[team],
                       wins=wins, losses=len(games) - wins, points_for=scored,
                       points_against=allowed, streak=streak, tiebreak=rule)


def title_game_teams(teams: Sequence[str], results: Sequence[GameResult], *,
                     divisions: Mapping[str, Sequence[str]] | None = None,
                     ratings: Mapping[str, float] | None = None,
                     draw_seed: int = 0) -> tuple[str, str]:
    """The conference title game's teams, the higher seed (host) first: the top two, or with two
    divisions the division winners, the better one first by the same tiebreakers."""
    rows = conference_standings(teams, results, divisions=divisions, ratings=ratings,
                                draw_seed=draw_seed)
    if divisions is None:
        if len(rows) < 2:
            raise ValueError("a title game needs two teams")
        return rows[0].team, rows[1].team
    if len(divisions) != 2:
        raise ValueError("a title game between division winners needs exactly two divisions")
    a, b = (r.team for r in rows if r.position == 1)
    table = _Conference(teams, results, ratings, draw_seed)
    if table.pct(a) != table.pct(b):
        first = a if table.pct(a) > table.pct(b) else b
    else:
        first, _ = table.best_of(sorted((a, b)))
    return (a, b) if first == a else (b, a)
