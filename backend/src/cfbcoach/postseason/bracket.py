"""Single-elimination brackets drawn in lines, as the College Football Playoff and the FCS playoff
both draw theirs.

A bracket is a list of lines, top to bottom. Each line is a seed with a first-round bye and the
first-round game whose winner it meets ("1 v the 8/9 winner"). After that second round,
neighbouring lines' winners meet (lines 1 and 2, then 3 and 4, ...), then neighbouring pairs, up to
the final. Nothing is reseeded: a game's sides are the winners of the games before it, so the whole
bracket is fixed on selection day, as both playoffs' are.

Every team holds a slot, numbered from 1 (the best): its seed, or for the FCS's unseeded teams a
slot after the seeds. A game lists the better slot first, and that team hosts a campus game.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal

from cfbcoach.defs.postseason import round_sizes

SiteKind = Literal["campus", "bowl", "neutral"]
Line = tuple[int, int, int]
"""A line: the seed with the bye, then the two slots of the first-round game it waits for."""


@dataclass(frozen=True)
class Site:
    """Where a game is played. A campus game is at its ``host``'s stadium: the better slot's team,
    named as soon as no opponent it could meet would outrank it. A bowl or a neutral site names
    its venue."""

    kind: SiteKind
    host: str | None = None
    bowl: str | None = None  # the bowl's key (bowls.yaml)
    name: str | None = None  # "Vrbo Fiesta Bowl", "National Championship"
    stadium: str | None = None
    city: str | None = None
    state: str | None = None


@dataclass(frozen=True)
class Side:
    """One side of a game: a team drawn there, or the winner of an earlier game (``source``), known
    once that game is decided."""

    source: str | None = None
    team: str | None = None


@dataclass(frozen=True)
class Game:
    key: str  # "quarterfinals-2": the round's key and the game's place in it, from the top
    round: str
    number: int
    date: date
    site: Site
    sides: tuple[Side, Side]  # in bracket order, the upper line's first
    teams: tuple[str | None, str | None]  # the teams known so far, the better slot first
    winner: str | None = None


@dataclass(frozen=True)
class Bracket:
    slots: tuple[str, ...]  # the teams by slot: slots[0] holds slot 1
    rounds: tuple[str, ...]  # the round keys, first to last
    games: tuple[Game, ...]  # round by round, top to bottom

    def slot(self, team: str) -> int:
        """``team``'s slot: its seed, in a fully seeded bracket."""
        return self.slots.index(team) + 1

    def game(self, key: str) -> Game:
        for game in self.games:
            if game.key == key:
                return game
        raise KeyError(key)

    def round_games(self, round_key: str) -> tuple[Game, ...]:
        """A round's games, top to bottom."""
        return tuple(g for g in self.games if g.round == round_key)

    @property
    def final(self) -> Game:
        return self.games[-1]

    @property
    def champion(self) -> str | None:
        """The final's winner, once it is decided."""
        return self.games[-1].winner


@dataclass(frozen=True)
class RoundPlan:
    """How a round is staged: each game's date, and its site, top to bottom. A campus round leaves
    ``sites`` out: its hosts come from the teams."""

    key: str
    dates: tuple[date, ...]
    sites: tuple[Site, ...] | None = None


def paths(lines: Sequence[Line]) -> list[list[int]]:
    """For every game, round by round and top to bottom, the best slot that could reach it: the
    seed whose path it lies on. Bowl sites are handed out by these, in seed order."""
    first = [min(a, b) for _, a, b in lines]
    best = [first, [min(seed, low) for (seed, _, _), low in zip(lines, first, strict=True)]]
    while len(best[-1]) > 1:
        last = best[-1]
        best.append([min(last[i], last[i + 1]) for i in range(0, len(last), 2)])
    return best


def draw(slots: Sequence[str], lines: Sequence[Line], plans: Sequence[RoundPlan]) -> Bracket:
    """The bracket for the teams in ``slots`` (slot 1 first), drawn in ``lines`` and staged by
    ``plans``, one a round, the first round first."""
    if len(set(slots)) != len(slots):
        raise ValueError("a team holds two slots")
    if sorted(s for line in lines for s in line) != list(range(1, len(slots) + 1)):
        raise ValueError(f"the lines must hold slots 1-{len(slots)} once each")
    sizes = round_sizes(len(lines))
    if len(plans) != len(sizes) or len({p.key for p in plans}) != len(plans):
        raise ValueError(f"{len(lines)} lines need {len(sizes)} rounds with different keys")
    games: list[Game] = []
    for r, (plan, size) in enumerate(zip(plans, sizes, strict=True)):
        if len(plan.dates) != size or (plan.sites is not None and len(plan.sites) != size):
            raise ValueError(f"{plan.key}: its {size} games need a date and a site each")
        for i in range(size):
            if r == 0:
                _, a, b = lines[i]
                sides = (Side(team=slots[a - 1]), Side(team=slots[b - 1]))
            elif r == 1:
                sides = (Side(team=slots[lines[i][0] - 1]), Side(source=f"{plans[0].key}-{i + 1}"))
            else:
                earlier = plans[r - 1].key
                sides = (Side(source=f"{earlier}-{2 * i + 1}"),
                         Side(source=f"{earlier}-{2 * i + 2}"))
            site = plan.sites[i] if plan.sites is not None else Site("campus")
            games.append(Game(f"{plan.key}-{i + 1}", plan.key, i + 1, plan.dates[i], site, sides,
                              (None, None)))
    return advance(Bracket(tuple(slots), tuple(p.key for p in plans), tuple(games)), {})


def advance(bracket: Bracket, results: Mapping[str, str]) -> Bracket:
    """``bracket`` with the winners in ``results`` (a game's key to the team that won it) recorded
    and carried into the games they lead to, and campus hosts named as they become known.

    ``results`` may repeat winners already recorded, so the season can pass every result so far
    each time. A different winner for a decided game, a winner who isn't in the game, or a result
    for a game whose teams aren't both known yet is an error."""
    unknown = sorted(set(results) - {g.key for g in bracket.games})
    if unknown:
        raise ValueError(f"no such games: {unknown}")
    slot = {team: i + 1 for i, team in enumerate(bracket.slots)}
    winners: dict[str, str] = {}
    best: dict[str, int] = {}  # the best slot that can come out of each game
    games: list[Game] = []
    for game in bracket.games:  # round by round, so each game's sources come before it
        sides = (_fill(game.sides[0], winners), _fill(game.sides[1], winners))
        reach = (_reach(sides[0], slot, best), _reach(sides[1], slot, best))
        best[game.key] = min(reach)
        known = sorted((s.team for s in sides if s.team is not None), key=slot.__getitem__)
        teams = (known[0] if known else None, known[1] if len(known) > 1 else None)
        winner = game.winner
        if game.key in results:
            pick = results[game.key]
            if len(known) < 2:
                raise ValueError(f"{game.key}: its teams aren't both known yet")
            if pick not in known:
                raise ValueError(f"{game.key}: {pick} isn't playing in it")
            if winner is not None and winner != pick:
                raise ValueError(f"{game.key}: already won by {winner}")
            winner = pick
        if winner is not None:
            winners[game.key] = winner
        site = game.site
        if site.kind == "campus":
            site = replace(site, host=(sides[0] if reach[0] < reach[1] else sides[1]).team)
        games.append(replace(game, sides=sides, teams=teams, winner=winner, site=site))
    return replace(bracket, games=tuple(games))


def _fill(side: Side, winners: Mapping[str, str]) -> Side:
    return side if side.source is None else Side(side.source, winners.get(side.source))


def _reach(side: Side, slot: Mapping[str, int], best: Mapping[str, int]) -> int:
    """The best slot that can play on ``side``: its team's, or else the best its source can send."""
    if side.team is not None:
        return slot[side.team]
    assert side.source is not None  # a side is a team drawn there or a game's winner
    return best[side.source]
