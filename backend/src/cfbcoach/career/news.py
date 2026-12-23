"""The career's news feed: the user's results, ranking moves and injuries, top-10 upsets around
the country, and the season's milestones. Each item is a ``news`` row; the advance reports the
headlines it wrote."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection

from cfbcoach.career.teams import TeamRow, Teams
from cfbcoach.persistence.schema import news
from cfbcoach.season.rankings import Ranking

UPSET_TOP = 10  # an upset: a team ranked this high or better loses to a lower or unranked one

# Home's news sections, in order (docs/SEASON.md, "News in sections"): recruiting and the portal,
# and the NFL (nfl/news.py), by their kind, the rest by the team the item is about.
SECTIONS = ("team", "conference", "recruiting", "national", "nfl")
RECRUITING_KINDS = frozenset({"recruiting", "portal"})
NFL_KIND = "nfl"


def section_of(kind: str, team_id: int | None, user_id: int,
               conference_ids: frozenset[int], league: str = "ncaa") -> str:
    """The section a news item goes under (``league``: the user's. An NFL user's club and its
    division are his team and "conference")."""
    if kind in RECRUITING_KINDS:
        return "recruiting"
    if kind == NFL_KIND and (league == "ncaa" or team_id is None
                             or team_id not in conference_ids):
        return "nfl"
    if team_id == user_id:
        return "team"
    if team_id is not None and team_id in conference_ids:
        return "conference"
    return "national"


@dataclass(frozen=True)
class FinishedGame:
    """A game just played, as the news reads it."""

    home: TeamRow
    away: TeamRow
    home_score: int
    away_score: int
    overtimes: int
    neutral: bool
    name: str | None
    week: int


class NewsDesk:
    """Writes news rows for one advance and remembers the headlines, oldest first."""

    def __init__(self, conn: Connection, season: int) -> None:
        self.conn = conn
        self.season = season
        self.headlines: list[str] = []

    def post(self, day: str, kind: str, team: TeamRow | None, headline: str,
             body: str) -> None:
        self.conn.execute(news.insert(), [{"date": day, "season": self.season, "kind": kind,
                                           "team_id": None if team is None else team.id,
                                           "headline": headline, "body": body}])
        self.headlines.append(headline)


def _ranked(team: TeamRow, ranks: Mapping[str, int]) -> str:
    rank = ranks.get(team.key)
    return f"No. {rank} {team.school}" if rank is not None else team.school


def result_story(g: FinishedGame, user: str, ranks: Mapping[str, int],
                 record: str) -> tuple[str, str]:
    """The user's result: (headline, body)."""
    ours, theirs = (g.home, g.away) if g.home.key == user else (g.away, g.home)
    our_score = g.home_score if g.home.key == user else g.away_score
    their_score = g.away_score if g.home.key == user else g.home_score
    won = our_score > their_score
    ot = f" in {'overtime' if g.overtimes == 1 else f'{g.overtimes} overtimes'}" \
        if g.overtimes else ""
    score = f"{max(our_score, their_score)}-{min(our_score, their_score)}"
    opponent = _ranked(theirs, ranks)
    if won:
        headline = f"{ours.school} beats {opponent} {score}{ot}"
    else:
        headline = f"{ours.school} falls to {opponent} {score}{ot}"
    where = ("at a neutral site" if g.neutral
             else "at home" if g.home.key == user else "on the road")
    game_name = f" in the {g.name}" if g.name else ""
    body = (f"Week {g.week}{game_name}, {where}: {ours.school} {our_score}, "
            f"{theirs.school} {their_score}. {ours.school} is {record}.")
    return headline, body


def upset_stories(games: Sequence[FinishedGame], ranks: Mapping[str, int]) -> list[str]:
    """Top-10 teams beaten by a lower-ranked or unranked team, as headlines."""
    out = []
    for g in games:
        winner, loser = (g.home, g.away) if g.home_score > g.away_score else (g.away, g.home)
        loser_rank = ranks.get(loser.key)
        winner_rank = ranks.get(winner.key)
        if loser_rank is None or loser_rank > UPSET_TOP:
            continue
        if winner_rank is not None and winner_rank < loser_rank:
            continue
        verb = "stuns" if winner_rank is None or winner_rank - loser_rank >= 10 else "upsets"
        high, low = max(g.home_score, g.away_score), min(g.home_score, g.away_score)
        lead = "Unranked " if winner_rank is None else f"No. {winner_rank} "
        out.append(f"{lead}{winner.school} {verb} No. {loser_rank} {loser.school} {high}-{low}")
    return out


def ranking_story(team: TeamRow, before: int | None, after: int | None,
                  poll_name: str) -> str | None:
    """The user's move in a poll, or None when it didn't move."""
    if before == after:
        return None
    if after is None:
        return f"{team.school} drops out of the {poll_name}"
    if before is None:
        return f"{team.school} enters the {poll_name} at No. {after}"
    if after < before:
        return f"{team.school} climbs to No. {after} in the {poll_name}"
    return f"{team.school} slips to No. {after} in the {poll_name}"


def injury_story(team: TeamRow, injury: Mapping[str, Any]) -> tuple[str, str]:
    player = injury["player"]
    weeks = int(injury["weeks"])
    span = "a week" if weeks == 1 else f"{weeks} weeks"
    headline = f"{team.school} {player['pos']} {player['name']} out {span}"
    body = f"{player['name']} ({player['pos']}) has a {injury['kind']} and will miss {span}."
    return headline, body


def ranks_of(ranking: Ranking | None) -> dict[str, int]:
    return {} if ranking is None else {e.team: e.rank for e in ranking.entries}


def teams_of(teams: Teams, keys: Sequence[str]) -> list[TeamRow]:
    return [teams.by_key[k] for k in keys]
