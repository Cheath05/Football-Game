"""Conference championship games (data/config/postseason/title_games.yaml): which conferences hold
one in a season, and each game's teams, date and site.

The season passes in each conference's standings, best first, and the first two teams meet. The
Sun Belt is the one conference with divisions: the season passes its East and West champions
first, the better conference record first. The first team is the higher seed, and hosts when the
conference plays at the higher seed's stadium.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from cfbcoach.defs.postseason import PostseasonDefs
from cfbcoach.postseason.bracket import Site


@dataclass(frozen=True)
class TitleGame:
    conference: str
    date: date
    teams: tuple[str, str]  # the higher seed first
    site: Site  # "neutral" with its venue, or "campus" with the host


def title_game_conferences(defs: PostseasonDefs, season: int, *,
                           cfp_format: str | None = None) -> tuple[str, ...]:
    """The conferences holding a title game in ``season``.

    The 24-team playoff ended the Power Four's title games, so a playoff format chosen by a career
    setting (``cfp_format``, a format's key) brings its title games with it: those of the season
    that format began in."""
    if cfp_format is not None:
        season = defs.cfp.format_for(season, cfp_format).first_season
    return defs.title_games.held(season)


def title_games(defs: PostseasonDefs, season: int, standings: Mapping[str, Sequence[str]], *,
                cfp_format: str | None = None) -> tuple[TitleGame, ...]:
    """``season``'s title games, in title_games.yaml's order. ``standings`` maps each conference
    to its teams in standings order, best first (conferences without a game may be left out)."""
    saturday = defs.title_games.weekend.date(season)
    games: list[TitleGame] = []
    for conference in title_game_conferences(defs, season, cfp_format=cfp_format):
        rule = defs.title_games.game(conference)
        order = list(standings.get(conference, ()))
        if len(order) < 2 or order[0] == order[1]:
            raise ValueError(f"{conference}: a title game needs two teams, not {order[:2]}")
        first, second = order[0], order[1]
        day = saturday - timedelta(days=1) if rule.day == "friday" else saturday
        if rule.site == "neutral":
            site = Site("neutral", stadium=rule.stadium, city=rule.city, state=rule.state)
        else:
            site = Site("campus", host=first)
        games.append(TitleGame(conference, day, (first, second), site))
    return tuple(games)
