"""The career's polls: results read back from ``game`` rows, last week's poll rebuilt from the
``poll`` table, and the AP, Coaches and committee rankings computed (season/rankings.py) and
stored.

Poll weeks follow the AP's numbering: a poll looks ahead to the week it's named for, so the
preseason poll is week 0 and the one after week 0's games is week 1. The committee's first
ranking is the one the calendar's ``first_cfp_ranking`` falls before.
"""

from collections.abc import Sequence

from sqlalchemy import Connection, and_, select

from cfbcoach.career.teams import Teams, priors
from cfbcoach.defs.season import load_season_config
from cfbcoach.persistence.schema import game, poll
from cfbcoach.season.calendar import SeasonCalendar
from cfbcoach.season.rankings import (
    RankEntry,
    Ranking,
    committee_rankings,
    preseason_poll,
)
from cfbcoach.season.rankings import poll as voters_poll
from cfbcoach.season.results import GameResult

VOTER_POLLS = ("ap", "coaches")


def season_results(conn: Connection, season: int, teams: Teams) -> list[GameResult]:
    """Every final game of the season, in week then key order (so sums never depend on it)."""
    rows = conn.execute(
        select(game.c.home_id, game.c.away_id, game.c.home_score, game.c.away_score,
               game.c.week, game.c.conference_game, game.c.neutral)
        .where(game.c.season == season, game.c.status == "final")
        .order_by(game.c.week, game.c.key))
    return [GameResult(teams.by_id[r.home_id].key, teams.by_id[r.away_id].key,
                       int(r.home_score), int(r.away_score), week=int(r.week),
                       conference=bool(r.conference_game), neutral=bool(r.neutral))
            for r in rows]


def stored_ranking(conn: Connection, season: int, key: str, week: int,
                   teams: Teams) -> Ranking | None:
    """A stored poll (its ranked teams), or None."""
    rows = conn.execute(
        select(poll.c.rank, poll.c.team_id, poll.c.points, poll.c.first_place)
        .where(and_(poll.c.season == season, poll.c.poll == key, poll.c.week == week,
                    poll.c.rank.is_not(None)))
        .order_by(poll.c.rank)).all()
    if not rows:
        return None
    entries = tuple(RankEntry(rank=int(r.rank), team=teams.by_id[r.team_id].key,
                              points=int(r.points or 0), first_place_votes=int(r.first_place or 0),
                              previous_rank=None, wins=0, losses=0) for r in rows)
    return Ranking(key=key, name=key, season=season, week=week, entries=entries, others=())


def store_ranking(conn: Connection, ranking: Ranking, *, season: int, week: int,
                  teams: Teams) -> None:
    conn.execute(poll.delete().where(and_(poll.c.season == season, poll.c.poll == ranking.key,
                                          poll.c.week == week)))
    committee = ranking.key == "cfp"
    rows = [{"season": season, "week": week, "poll": ranking.key, "rank": e.rank,
             "team_id": teams.by_key[e.team].id,
             "points": None if committee else e.points,
             "first_place": None if committee else e.first_place_votes}
            for e in ranking.entries]
    rows += [{"season": season, "week": week, "poll": ranking.key, "rank": None,
              "team_id": teams.by_key[team_key].id, "points": points, "first_place": 0}
             for team_key, points in ranking.others]
    if rows:
        conn.execute(poll.insert(), rows)


def preseason_polls(conn: Connection, *, seed: int, season: int, teams: Teams) -> None:
    config = load_season_config().rankings
    for key in VOTER_POLLS:
        ranking = preseason_poll(key, priors(teams), config, seed=seed, season=season)
        store_ranking(conn, ranking, season=season, week=0, teams=teams)


def committee_week(calendar: SeasonCalendar) -> int:
    """The poll week of the committee's first ranking (the one after week 9's games in 2026)."""
    return calendar.week_number(calendar.first_cfp_ranking)


def weekly_polls(conn: Connection, *, seed: int, season: int, played: int, teams: Teams,
                 results: Sequence[GameResult], calendar: SeasonCalendar,
                 committee: bool = True, champion: str | None = None) -> list[Ranking]:
    """The polls after week ``played``'s games, stored as poll week ``played + 1``: AP and
    Coaches always, the committee from its first ranking on (until selection day, when
    ``committee`` is False). ``champion``: the national champion, for the final polls."""
    config = load_season_config().rankings
    week = played + 1
    out = []
    team_priors = priors(teams)
    for key in VOTER_POLLS:
        previous = latest_before(conn, season, key, week, teams)
        # A stored poll's week is its poll week: it came after the games of the week before. Every
        # loss since then counts, not only this week's: the final poll follows the bowls and the
        # playoff, weeks after the last one.
        since = previous.week - 1 if previous is not None and previous.week is not None else None
        ranking = voters_poll(key, team_priors, results, config, seed=seed, season=season,
                              week=played, previous=previous, since=since, champion=champion)
        store_ranking(conn, ranking, season=season, week=week, teams=teams)
        out.append(ranking)
    if committee and week >= committee_week(calendar):
        previous = latest_before(conn, season, "cfp", week, teams)
        ranking = committee_rankings(team_priors, results, config, season=season, week=played,
                                     previous=previous)
        store_ranking(conn, ranking, season=season, week=week, teams=teams)
        out.append(ranking)
    return out


def latest_before(conn: Connection, season: int, key: str, week: int,
                  teams: Teams) -> Ranking | None:
    """The newest stored poll of a kind before poll week ``week``."""
    before = conn.execute(select(poll.c.week).where(
        poll.c.season == season, poll.c.poll == key, poll.c.week < week)
        .order_by(poll.c.week.desc()).limit(1)).scalar()
    if before is None:
        return None
    return stored_ranking(conn, season, key, int(before), teams)


def latest_week(conn: Connection, season: int, key: str) -> int | None:
    value = conn.execute(select(poll.c.week).where(poll.c.season == season, poll.c.poll == key)
                         .order_by(poll.c.week.desc()).limit(1)).scalar()
    return None if value is None else int(value)
