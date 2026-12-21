"""Team ratings: the average overall of a team's best players in a base lineup (roster.yaml's
``lineup``), unit by unit, and the team overall that mixes the units by ``weights``.

A lineup slot with nobody to fill it counts as ``EMPTY_SLOT``, a weak walk-on, so a thin roster
shows up in the number instead of being averaged away.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import Connection, select

from cfbcoach.defs.world import RosterRules, Unit
from cfbcoach.persistence.schema import player
from cfbcoach.world.leagues import NCAA, League, college_player, pro_player

EMPTY_SLOT = 30


@dataclass(frozen=True)
class TeamRatings:
    overall: int
    offense: int
    defense: int
    special: int


def rate_lineup(by_position: dict[str, list[int]], rules: RosterRules) -> TeamRatings:
    """Ratings from a team's overalls grouped by position (any order)."""
    units: dict[Unit, float] = {}
    for unit, counts in rules.lineup.items():
        values: list[int] = []
        for position, count in counts.items():
            best = sorted(by_position.get(position, []), reverse=True)[:count]
            values.extend(best + [EMPTY_SLOT] * (count - len(best)))
        units[unit] = sum(values) / len(values)
    overall = sum(rules.weights[unit] * value for unit, value in units.items())
    return TeamRatings(overall=round(overall), offense=round(units["offense"]),
                       defense=round(units["defense"]), special=round(units["special"]))


def team_ratings(conn: Connection, rules: RosterRules,
                 team_ids: Iterable[int] | None = None,
                 league: League = NCAA) -> dict[int, TeamRatings]:
    """Ratings for every ``league`` team with players on its roster (or just ``team_ids``), by
    that league's ``rules``. FCS teams have no stored roster, so they aren't here: their rating
    is ``team.fcs_rating``."""
    query = select(player.c.team_id, player.c.position, player.c.overall).where(
        player.c.team_id.is_not(None), player.c.status == "active",
        college_player() if league == NCAA else pro_player())
    if team_ids is not None:
        query = query.where(player.c.team_id.in_(list(team_ids)))
    rosters: dict[int, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for team_id, position, overall in conn.execute(query):
        rosters[team_id][position].append(overall)
    return {team_id: rate_lineup(positions, rules) for team_id, positions in rosters.items()}
