# Adapted from footsim backend/src/footsim/world/overall_history.py @124b08b
"""Every player's overall as each season began, so the roster, the depth chart and the player
page can show how he has changed since ("78 ▲+3").

A season's row is taken at the rollover before the offseason's growth (his overall as the season
before ended, so the change counts what he gained over the offseason and since), with the
freshmen and anyone else new at their overall on arrival, and at a career's start. A career
saved before this started from its overalls when it was first opened (the v10 migration).
The current and the previous season are kept.
"""

from collections.abc import Iterable, Mapping

from sqlalchemy import Connection, select

from cfbcoach.persistence.schema import player, player_season_start
from cfbcoach.world.leagues import college_player


def record_season_start(conn: Connection, season: int,
                        before: Mapping[int, int] | None = None) -> None:
    """Note every rostered player's overall as ``season`` begins: ``before`` (player id ->
    overall) for those it names, today's overall for the rest. A player already noted for the
    season keeps his row. Rows older than the previous season go."""
    have = {int(r[0]) for r in conn.execute(
        select(player_season_start.c.player_id).where(player_season_start.c.season == season))}
    rows = [{"season": season, "player_id": int(pid),
             "overall": int(before[int(pid)]) if before and int(pid) in before else int(o)}
            for pid, o in conn.execute(
                select(player.c.id, player.c.overall)
                .where(player.c.status == "active", player.c.team_id.is_not(None), college_player())
                .order_by(player.c.id))
            if int(pid) not in have]
    if rows:
        conn.execute(player_season_start.insert(), rows)
    conn.execute(player_season_start.delete().where(player_season_start.c.season < season - 1))


def start_overalls(conn: Connection, season: int, ids: Iterable[int]) -> dict[int, int]:
    """These players' overalls as ``season`` began (those noted)."""
    wanted = sorted(set(ids))
    if not wanted:
        return {}
    return {int(pid): int(o) for pid, o in conn.execute(
        select(player_season_start.c.player_id, player_season_start.c.overall)
        .where(player_season_start.c.season == season,
               player_season_start.c.player_id.in_(wanted)))}
