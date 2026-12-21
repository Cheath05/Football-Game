"""The honours' place in the career (the marked calls career/store.py, career/postseason.py and
career/rollover.py make):

- ``after_game``: a game was stored: its single-game records.
- ``at_awards_show`` and ``at_heisman`` (the season calendar's days in December, career/loop.py):
  the national awards, All-America and all-conference teams; then the Heisman.
- ``at_season_end``: the season's last game was played: the draft class (who declares), and
  season and career records.
- ``at_rollover``: before players leave: the NFL Draft (drafted players and declared underclassmen
  leave), then the Hall of Fame's class. Returns the drafted players' ids.
"""

from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import Teams, load_teams_info
from cfbcoach.history import records
from cfbcoach.history.awards import award_heisman, award_honours
from cfbcoach.history.draft import declarations, run_draft
from cfbcoach.history.hall import induct
from cfbcoach.history.tables import draft_entry, ensure_tables
from cfbcoach.persistence.schema import player
from cfbcoach.world.leagues import college_player

_READY: set[str] = set()  # databases whose tables are known to exist, this process


def ready(conn: Connection) -> None:
    """Make sure the honours' tables exist (a save from before them gains them)."""
    url = str(conn.engine.url)
    if url not in _READY:
        ensure_tables(conn)
        _READY.add(url)


def after_game(conn: Connection, game_id: int) -> None:
    ready(conn)
    records.update_game(conn, game_id)


def at_awards_show(conn: Connection, meta: CareerMeta, teams: Teams, desk: NewsDesk,
                   stamp: str) -> None:
    ready(conn)
    award_honours(conn, meta, teams, desk, stamp)


def at_heisman(conn: Connection, meta: CareerMeta, teams: Teams, desk: NewsDesk,
               stamp: str) -> None:
    ready(conn)
    award_heisman(conn, meta, teams, desk, stamp)


def at_season_end(conn: Connection, meta: CareerMeta, teams: Teams, desk: NewsDesk,
                  stamp: str) -> None:
    ready(conn)
    declarations(conn, meta, teams, desk, stamp)
    records.update_season(conn, meta.season, stamp, meta.team, desk)


def at_rollover(conn: Connection, meta: CareerMeta, desk: NewsDesk) -> set[int]:
    ready(conn)
    teams = load_teams_info(conn, meta.season)
    done = meta.season
    leaving = _ids(conn.execute(select(player.c.id).where(
        player.c.status == "active", player.c.team_id.is_not(None), college_player(),
        player.c.last_season <= done)))
    drafted = run_draft(conn, meta, teams, desk)
    leaving |= _ids(conn.execute(select(draft_entry.c.player_id).where(
        draft_entry.c.season == done)))
    induct(conn, meta, leaving, teams, desk, date(done + 1, 6, 30).isoformat())
    return drafted


def _ids(result: Iterable[Any]) -> set[int]:
    """The ints of a one-column result."""
    return {int(row[0]) for row in result}
