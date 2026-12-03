"""The FCS playoff (data/config/postseason/fcs_playoff.yaml), from the FCS ranking the season keeps.

24 teams: the champions of the conferences with automatic bids, and the best-ranked of the rest
at-large. The MEAC and SWAC champions play each other in the Celebration Bowl instead; their other
teams can still be chosen at-large. The 16 best-ranked teams in the field are seeded and the other
eight take slots 17-24 by ranking; seeds 1-8 get byes. The better slot hosts every game up to the
final, which is at a neutral site.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from cfbcoach.defs.postseason import FcsFormatDef, PostseasonDefs, round_sizes
from cfbcoach.postseason.bracket import Bracket, Line, RoundPlan, Site, advance, draw

__all__ = ["CelebrationBowl", "FcsEntrant", "FcsPostseason", "advance", "build_fcs_playoff",
           "celebration_bowl", "draw_bracket", "select_field"]

Bid = Literal["automatic", "at-large"]


@dataclass(frozen=True)
class FcsEntrant:
    team: str
    slot: int  # in the bracket: the seed, or 17-24 for the unseeded, by ranking
    seed: int | None  # None for the unseeded
    rank: int | None  # in the ranking passed in; None if it leaves the team out
    bid: Bid
    conference: str | None = None  # whose title brought an automatic bid


@dataclass(frozen=True)
class CelebrationBowl:
    name: str
    date: date
    teams: tuple[str, str]  # the champions, in fcs_playoff.yaml's order (MEAC, SWAC)
    site: Site


@dataclass(frozen=True)
class FcsPostseason:
    season: int
    entrants: tuple[FcsEntrant, ...]  # by slot
    bracket: Bracket
    celebration_bowl: CelebrationBowl | None  # None until both champions are known

    @property
    def teams(self) -> tuple[str, ...]:
        return tuple(e.team for e in self.entrants)


def build_fcs_playoff(defs: PostseasonDefs, season: int, ranking: Sequence[str],
                      champions: Mapping[str, str], *,
                      excluded: Collection[str] = ()) -> FcsPostseason:
    """``season``'s FCS postseason in one call: the playoff's field and bracket, and the
    Celebration Bowl. The inputs are select_field's."""
    fmt = defs.fcs.format_for(season)
    entrants = select_field(fmt, ranking, champions, excluded=excluded)
    return FcsPostseason(season, entrants, draw_bracket(fmt, entrants, season=season),
                         celebration_bowl(defs, season, champions))


def select_field(fmt: FcsFormatDef, ranking: Sequence[str], champions: Mapping[str, str], *,
                 excluded: Collection[str] = ()) -> tuple[FcsEntrant, ...]:
    """The field, by slot.

    ``ranking`` orders FCS teams best first (long enough to fill the at-large places);
    ``champions`` maps each conference to its champion (its automatic qualifier);
    ``excluded`` are teams that can't be chosen (postseason bans). A champion the ranking leaves
    out comes after every ranked team, in fcs_playoff.yaml's order of automatic bids."""
    order = list(ranking)
    if len(set(order)) != len(order):
        raise ValueError("a team appears twice in the ranking")
    rank = {team: i + 1 for i, team in enumerate(order)}
    automatic: dict[str, str] = {}
    for conference in fmt.automatic_bids:
        team = champions.get(conference)
        if team is None:
            raise ValueError(f"{conference} has an automatic bid but no champion given")
        if team in automatic:
            raise ValueError(f"{team} can't win two conferences")
        automatic[team] = conference
    away = set(excluded) | {champions[c] for c in fmt.celebration_bowl if c in champions}
    places = fmt.teams - len(automatic)
    at_large = [t for t in order if t not in automatic and t not in away][:places]
    if len(at_large) < places:
        raise ValueError(f"the ranking must hold {places} at-large teams, not {len(at_large)}")
    listed = list(automatic)
    by_rank = sorted([*automatic, *at_large],
                     key=lambda t: (rank[t], 0) if t in rank else (len(order) + 1, listed.index(t)))
    return tuple(FcsEntrant(team, slot, slot if slot <= fmt.seeds else None, rank.get(team),
                            "automatic" if team in automatic else "at-large", automatic.get(team))
                 for slot, team in enumerate(by_rank, start=1))


def draw_bracket(fmt: FcsFormatDef, entrants: Sequence[FcsEntrant], *, season: int) -> Bracket:
    """The bracket for ``entrants`` (by slot): every round before the final on the better slot's
    campus, on the format's dates, and the final at its venue."""
    lines: list[Line] = [(line.seed, line.first_round[0], line.first_round[1])
                         for line in fmt.lines]
    plans: list[RoundPlan] = []
    for round_def, size in zip(fmt.rounds, round_sizes(len(lines)), strict=True):
        if round_def.when is not None:
            plans.append(RoundPlan(round_def.key, round_def.when.dates(season, size)))
        else:
            final = fmt.final
            plans.append(RoundPlan(round_def.key, (final.when.date(season),), (Site(
                "neutral", name=final.name, stadium=final.stadium, city=final.city,
                state=final.state),)))
    return draw([e.team for e in entrants], lines, plans)


def celebration_bowl(defs: PostseasonDefs, season: int,
                     champions: Mapping[str, str]) -> CelebrationBowl | None:
    """The Celebration Bowl between the two conferences' champions, once both are known."""
    bowl = defs.fcs.celebration_bowl
    first, second = (champions.get(c) for c in bowl.conferences)
    if first is None or second is None:
        return None
    return CelebrationBowl(bowl.name, bowl.when.date(season), (first, second), Site(
        "neutral", name=bowl.name, stadium=bowl.stadium, city=bowl.city, state=bowl.state))
