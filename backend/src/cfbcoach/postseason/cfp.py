"""The College Football Playoff (data/config/postseason/cfp.yaml): the field from the committee's
final ranking, its seeds and byes, and the bracket with every game's site and date, in whichever
format a season plays. No randomness is needed: the committee's ranking orders every team.

12 teams (2026): the four Power Four champions, the highest-ranked Group of Six team and seven
at-large teams, the highest-ranked of the rest. Notre Dame is in if it ranks in the top 12,
taking the last at-large place if it has to; it is never a champion. Seeding is straight from the
ranking, so a champion ranked below the at-large teams takes a bottom seed. Seeds 1-4 get byes,
5-8 host 9-12, and the quarterfinals and semifinals are bowls.

24 teams (2027 on): the four Power Four champions, the highest-ranked Group of Six team and 19
at-large; seeds 1-8 get byes and host the second round, 9-16 host the first.

The top seeds pick their quarterfinal bowls in seed order, and the No. 1 seed its semifinal: a
seed takes the bowl left nearest its campus, standing in for the school's own choice.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from cfbcoach.defs.postseason import (
    BowlSiteDef,
    CfpBowlDef,
    CfpFormatDef,
    CfpScheduleDef,
    Point,
    PostseasonDefs,
    round_sizes,
)
from cfbcoach.defs.world import Tier
from cfbcoach.postseason.bracket import Bracket, Line, RoundPlan, Site, advance, draw, paths
from cfbcoach.postseason.geo import miles

__all__ = ["Bid", "Champion", "Entrant", "Playoff", "advance", "build_playoff", "draw_bracket",
           "select_field", "selection_day"]

Bid = Literal["power-four-champion", "group-of-six", "notre-dame", "at-large"]


@dataclass(frozen=True)
class Champion:
    team: str
    conference: str
    tier: Tier  # the conference's: "P4", "G6"


@dataclass(frozen=True)
class Entrant:
    team: str
    seed: int
    rank: int | None  # in the committee's final ranking; None if the ranking leaves it out
    bid: Bid  # "notre-dame" only when the top-12 guarantee put it in
    bye: bool


@dataclass(frozen=True)
class Playoff:
    season: int
    format: str  # the format's key ("twelve-team")
    entrants: tuple[Entrant, ...]  # by seed
    bracket: Bracket

    @property
    def teams(self) -> tuple[str, ...]:
        return tuple(e.team for e in self.entrants)

    @property
    def byes(self) -> tuple[str, ...]:
        return tuple(e.team for e in self.entrants if e.bye)

    def seed(self, team: str) -> int:
        for entrant in self.entrants:
            if entrant.team == team:
                return entrant.seed
        raise KeyError(team)


def selection_day(defs: PostseasonDefs, season: int, override: str | None = None) -> date:
    """When ``season``'s field is chosen: the committee's final ranking is due by then."""
    return defs.cfp.format_for(season, override).selection.date(season)


def build_playoff(defs: PostseasonDefs, season: int, ranking: Sequence[str],
                  champions: Iterable[Champion], tiers: Mapping[str, Tier], *,
                  override: str | None = None,
                  locations: Mapping[str, Point] | None = None) -> Playoff:
    """``season``'s playoff in one call: its format (``override`` names another, a career
    setting), the field and the bracket. The inputs are select_field's and draw_bracket's."""
    fmt = defs.cfp.format_for(season, override)
    entrants = select_field(fmt, ranking, champions, tiers, notre_dame=defs.cfp.notre_dame)
    venues = {b.key: b for b in defs.bowls.cfp_bowls}
    bracket = draw_bracket(fmt, defs.cfp.schedule_for(season), entrants, season=season,
                           venues=venues, locations=locations)
    return Playoff(season, fmt.key, entrants, bracket)


def select_field(fmt: CfpFormatDef, ranking: Sequence[str], champions: Iterable[Champion],
                 tiers: Mapping[str, Tier], *, notre_dame: str) -> tuple[Entrant, ...]:
    """The field, by seed.

    ``ranking`` is the committee's final ranking, best first: its Top 25, or longer. ``champions``
    are the conference champions; ``tiers`` gives every FBS team's conference tier ("P4", "G6",
    "IND"), for the Group of Six place. A champion the ranking leaves out is seeded after every
    ranked team, in the order ``champions`` lists them."""
    order = list(ranking)
    if len(set(order)) != len(order):
        raise ValueError("a team appears twice in the ranking")
    rank = {team: i + 1 for i, team in enumerate(order)}
    champs = list(champions)
    conferences = [c.conference for c in champs]
    if len(set(conferences)) != len(conferences):
        raise ValueError(f"a conference has two champions: {conferences}")
    bids: dict[str, Bid] = {}
    for champ in champs:
        if fmt.bids.power_four_champions and champ.tier == "P4":
            bids[champ.team] = "power-four-champion"
    group_of_six = _group_of_six(fmt, order, champs, tiers, set(bids))
    if group_of_six is not None:
        bids[group_of_six] = "group-of-six"
    places = fmt.teams - len(bids)
    at_large = [team for team in order if team not in bids][:max(places, 0)]
    if len(at_large) != places:
        raise ValueError(f"the ranking must hold {places} at-large teams, not {len(at_large)}")
    top = fmt.bids.notre_dame_top
    if (top and rank.get(notre_dame, top + 1) <= top and notre_dame not in bids
            and notre_dame not in at_large and at_large):
        at_large[-1] = notre_dame  # it takes the lowest-ranked at-large place
        bids[notre_dame] = "notre-dame"
    for team in at_large:
        bids.setdefault(team, "at-large")
    listed = [c.team for c in champs]
    by_rank = sorted(bids, key=lambda t: (rank[t], 0) if t in rank else (len(order) + 1,
                                                                         listed.index(t)))
    return tuple(Entrant(team, seed, rank.get(team), bids[team], seed <= fmt.byes)
                 for seed, team in enumerate(by_rank, start=1))


def _group_of_six(fmt: CfpFormatDef, order: Sequence[str], champs: Sequence[Champion],
                  tiers: Mapping[str, Tier], taken: set[str]) -> str | None:
    """The Group of Six's place: its highest-ranked team, or highest-ranked champion, as the
    format says. With no Group of Six team ranked at all, its champion listed first."""
    if fmt.bids.group_of_six == "highest-ranked-team":
        for team in order:
            if tiers.get(team) == "G6" and team not in taken:
                return team
    candidates = [c.team for c in champs if c.tier == "G6" and c.team not in taken]
    if not candidates:
        return None
    rank = {team: i for i, team in enumerate(order)}
    return min(candidates, key=lambda t: (rank.get(t, len(order)), candidates.index(t)))


def draw_bracket(fmt: CfpFormatDef, schedule: CfpScheduleDef, entrants: Sequence[Entrant], *,
                 season: int, venues: Mapping[str, CfpBowlDef],
                 locations: Mapping[str, Point] | None = None) -> Bracket:
    """The bracket for ``entrants`` (by seed), with every game's site and date: campus rounds on
    the format's dates, the season's bowls handed out by seed, and the final at its venue.

    ``venues`` are the CFP bowls by key; ``locations`` the teams' (latitude, longitude). A seed
    takes the bowl left nearest home, or, with no location for it, the first one left in the
    schedule's order."""
    slots = [e.team for e in entrants]
    lines: list[Line] = [(line.seed, line.first_round[0], line.first_round[1])
                         for line in fmt.lines]
    best = paths(lines)
    plans: list[RoundPlan] = []
    sizes = round_sizes(len(lines))
    for index, (round_def, size) in enumerate(zip(fmt.rounds, sizes, strict=True)):
        if round_def.site == "campus":
            assert round_def.when is not None  # RoundDef makes sure
            plans.append(RoundPlan(round_def.key, round_def.when.dates(season, size)))
        elif round_def.site == "bowls":
            picks = _hand_out(schedule.bowls.get(round_def.key, ()), best[index], slots, venues,
                              locations or {})
            plans.append(RoundPlan(round_def.key, tuple(p.date for p in picks),
                                   tuple(_bowl_site(venues[p.bowl]) for p in picks)))
        else:
            final = schedule.final
            if final.date is None:
                raise ValueError(f"{season}: the final has no date")
            plans.append(RoundPlan(round_def.key, (final.date,), (Site(
                "neutral", name=round_def.name, stadium=final.stadium, city=final.city,
                state=final.state),)))
    return draw(slots, lines, plans)


def _hand_out(sites: Sequence[BowlSiteDef], anchors: Sequence[int], slots: Sequence[str],
              venues: Mapping[str, CfpBowlDef], locations: Mapping[str, Point]
              ) -> list[BowlSiteDef]:
    """Each game's bowl, top to bottom. In seed order, the seed whose path a game lies on (its
    anchor) takes the bowl left nearest its campus (the first left, with no location)."""
    if len(sites) != len(anchors):
        raise ValueError(f"{len(anchors)} games need {len(anchors)} bowls, not {len(sites)}")
    left = list(sites)
    chosen: dict[int, BowlSiteDef] = {}
    for game in sorted(range(len(anchors)), key=anchors.__getitem__):
        home = locations.get(slots[anchors[game] - 1])
        if home is None:
            pick = left[0]
        else:
            away = [miles(home, venues[s.bowl].point) for s in left]
            pick = left[away.index(min(away))]
        left.remove(pick)
        chosen[game] = pick
    return [chosen[game] for game in range(len(anchors))]


def _bowl_site(venue: CfpBowlDef) -> Site:
    return Site("bowl", bowl=venue.key, name=venue.name, stadium=venue.stadium, city=venue.city,
                state=venue.state)
