"""Bowl selection (data/config/postseason/bowls.yaml): which teams play in which bowl, once the
playoff field is known.

Six wins make a team bowl-eligible (as the NCAA counts them); if too few teams have six, the best
5-7 teams fill in, by record and then ranking. Playoff teams are left out. Bowls then pick in the
lineup's order. Each side of a bowl takes the next team in line for its tie-in: a conference in
its standings order, or a group such as the schools that left the Pac-12, who keep its old bowls
for 2026. When the primary tie-in has nobody left, the side falls back on its secondary ones.

A side weighs only the next few teams in line (its tier's window). Among them it avoids a
regular-season rematch or a same-conference game when it can, and a lower bowl takes the one
nearest home. Slots no tie-in fills are filled from the teams left, best first, by the same rules.
If there are too few teams for every bowl, the last bowls in the order aren't played.

Everything comes from plain inputs. Teams the ranking doesn't order are ordered by record, then by
a tie-break drawn from the career's seed, so a season always makes the same picks.
"""

import heapq
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from cfbcoach.core.rng import derive_random
from cfbcoach.defs.postseason import BowlDef, LineupDef, Point, TierDef
from cfbcoach.postseason.geo import miles

AT_LARGE = "at-large"
"""A side filled from the teams left rather than by a tie-in."""


@dataclass(frozen=True)
class BowlGame:
    bowl: str  # the bowl's key
    name: str
    date: date
    teams: tuple[str, str]  # by side, in bowls.yaml's order of tie-ins
    via: tuple[str, str]  # the tie-in that filled each side, or "at-large"


@dataclass(frozen=True)
class BowlSelection:
    season: int
    games: tuple[BowlGame, ...]  # in selection order
    unplayed: tuple[str, ...]  # bowls with too few teams left to fill them
    left_out: tuple[str, ...]  # bowl-eligible teams without a bowl, best first

    def bowl_of(self, team: str) -> BowlGame | None:
        for game in self.games:
            if team in game.teams:
                return game
        return None


def select_bowls(lineup: LineupDef, season: int, *, standings: Mapping[str, Sequence[str]],
                 records: Mapping[str, tuple[int, int]], ranking: Sequence[str],
                 cfp_teams: Collection[str], seed: int,
                 opponents: Mapping[str, Collection[str]] | None = None,
                 locations: Mapping[str, Point] | None = None,
                 ineligible: Collection[str] = ()) -> BowlSelection:
    """``season``'s bowl games, from ``lineup`` (``defs.bowls.lineup_for(season)``).

    ``standings``: every FBS conference's teams in standings order, best first (the independents
    under their own key); ``records``: each team's (wins, losses), counted as for bowl eligibility;
    ``ranking``: the final ranking, best first (the committee's Top 25 or longer; the teams it
    leaves out come after, by record); ``cfp_teams``: the playoff field; ``seed``: the career's
    seed. Optional: ``opponents`` (each team's regular-season opponents, title games included),
    ``locations`` (each team's (latitude, longitude)) and ``ineligible`` (teams barred from bowls).
    """
    return _Selection(lineup, season, standings, records, ranking, seed, opponents or {},
                      locations or {}).run(set(cfp_teams) | set(ineligible))


class _Selection:
    """One season's selection, with the orders and tests it shares between bowls."""

    def __init__(self, lineup: LineupDef, season: int, standings: Mapping[str, Sequence[str]],
                 records: Mapping[str, tuple[int, int]], ranking: Sequence[str], seed: int,
                 opponents: Mapping[str, Collection[str]], locations: Mapping[str, Point]):
        self.lineup = lineup
        self.season = season
        self.standings = standings
        self.records = records
        self.opponents = opponents
        self.locations = locations
        self.conference: dict[str, str] = {}
        for conference, teams in standings.items():
            for team in teams:
                if team in self.conference:
                    raise ValueError(f"{team} is in two conferences' standings")
                self.conference[team] = conference
        self.position = {team: i for i, team in enumerate(ranking)}
        # One draw per team from a stream named by the team, so no team's tie-break depends on
        # which others there are or the order they come in.
        self.tiebreak = {team: derive_random(seed, "bowl-selection", season, team).random()
                         for team in self.conference}

    def wins(self, team: str) -> int:
        return self.records.get(team, (0, 0))[0]

    def losses(self, team: str) -> int:
        return self.records.get(team, (0, 0))[1]

    def overall(self, team: str) -> tuple[float, float, float, str]:
        """``team``'s place in the overall order: the ranking, then the rest by record and
        tie-break (the key last, so the order is total)."""
        if team in self.position:
            return (0.0, float(self.position[team]), 0.0, team)
        played = self.wins(team) + self.losses(team)
        share = self.wins(team) / played if played else 0.0
        return (1.0, -share, self.tiebreak[team], team)

    def members(self, tie_in: str) -> list[str]:
        """Everyone ``tie_in`` (a group or a conference) can send, in its order: a conference's
        standings, with several conferences and extra teams merged by the overall order (which
        keeps each conference's own order)."""
        group = self.lineup.groups.get(tie_in)
        if group is None:
            return list(self.standings.get(tie_in, ()))
        lists = [[t for t in self.standings.get(c, ()) if t not in group.excluding]
                 for c in group.conferences]
        lists.append(sorted((t for t in group.teams if t in self.conference), key=self.overall))
        return list(dict.fromkeys(heapq.merge(*lists, key=self.overall)))

    def clash(self, team: str, other: str | None) -> bool:
        """Whether ``team`` against ``other`` is a rematch or a same-conference game."""
        if other is None:
            return False
        conference = self.conference.get(team)
        if (conference is not None and conference == self.conference.get(other)
                and conference not in self.lineup.rules.independents):
            return True
        return other in self.opponents.get(team, ()) or team in self.opponents.get(other, ())

    def away(self, team: str, bowl: BowlDef) -> float:
        home = self.locations.get(team)
        return math.inf if home is None else miles(home, bowl.point)

    def pick(self, lines: Sequence[tuple[str, Sequence[str]]], other: str | None, tier: TierDef,
             bowl: BowlDef) -> tuple[str, str] | None:
        """A side's team and the tie-in it came through, from ``lines`` (each tie-in's available
        teams in order, the primary first): the first tie-in with a team in its window that
        doesn't clash with ``other``. If every window clashes, the first tie-in with anyone left
        sends its best anyway, as a conference would."""
        for tie_in, line in lines:
            clean = [t for t in line[:tier.window] if not self.clash(t, other)]
            if clean:
                return self.best(clean, tier, bowl), tie_in
        for tie_in, line in lines:
            if line:
                return self.best(line[:tier.window], tier, bowl), tie_in
        return None

    def best(self, window: Sequence[str], tier: TierDef, bowl: BowlDef) -> str:
        """The first in line, or for a bowl that keeps teams near home the nearest (the first in
        line when it's a tie)."""
        if not tier.near_home:
            return window[0]
        away = [self.away(t, bowl) for t in window]
        return window[away.index(min(away))]

    def run(self, barred: set[str]) -> BowlSelection:
        rules = self.lineup.rules
        teams = [t for t in self.conference if t not in barred]
        eligible = sorted((t for t in teams if self.wins(t) >= rules.wins), key=self.overall)
        needed = 2 * len(self.lineup.bowls)
        fill_ins: list[str] = []
        if len(eligible) < needed:
            short = [t for t in teams if rules.fallback_wins <= self.wins(t) < rules.wins]
            short.sort(key=lambda t: (-self.wins(t), self.losses(t), self.overall(t)))
            fill_ins = short[:needed - len(eligible)]
        played = min(len(self.lineup.bowls), (len(eligible) + len(fill_ins)) // 2)
        bowls = self.lineup.bowls[:played]

        # The tie-ins pick first, from the eligible teams only.
        lines = {key: self.members(key) for b in bowls for side in b.sides for key in side}
        available = set(eligible)
        sides: dict[str, list[str | None]] = {b.key: [None, None] for b in bowls}
        via: dict[str, list[str]] = {b.key: [AT_LARGE, AT_LARGE] for b in bowls}
        for bowl in bowls:
            tier = rules.tier(bowl.tier)
            for side in (0, 1):
                choice = self.pick([(key, [t for t in lines[key] if t in available])
                                    for key in bowl.sides[side]],
                                   sides[bowl.key][1 - side], tier, bowl)
                if choice is not None:
                    sides[bowl.key][side], via[bowl.key][side] = choice
                    available.discard(choice[0])

        # Then the slots left, from the teams left, best first, the 5-7 teams last.
        remaining = [t for t in eligible if t in available] + fill_ins
        for bowl in bowls:
            tier = rules.tier(bowl.tier)
            for side in (0, 1):
                if sides[bowl.key][side] is None:
                    choice = self.pick([(AT_LARGE, remaining)], sides[bowl.key][1 - side], tier,
                                       bowl)
                    assert choice is not None  # there are teams enough for every bowl played
                    sides[bowl.key][side] = choice[0]
                    remaining.remove(choice[0])

        games = []
        for bowl in bowls:
            first, second = sides[bowl.key]
            assert first is not None and second is not None
            games.append(BowlGame(bowl.key, bowl.name, self.lineup.date_of(bowl, self.season),
                                  (first, second), (via[bowl.key][0], via[bowl.key][1])))
        left_out = tuple(t for t in remaining if t not in fill_ins)
        return BowlSelection(self.season, tuple(games),
                             tuple(b.key for b in self.lineup.bowls[played:]), left_out)
