"""Writing a played game into a career: the ``game`` row's result, the teams' box scores, real
players' lines (generated FCS players, with negative ids, aren't kept), the full report for the
user's games, and injuries into ``player_state``."""

import json
import zlib
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import Connection, select, update

from cfbcoach.career.sim import Played
from cfbcoach.history import hooks as history_hooks
from cfbcoach.persistence.schema import (
    STAT_GROUPS,
    game,
    game_report,
    player,
    player_game_stat,
    player_state,
    team_game_stat,
)
from cfbcoach.world.leagues import college_player


def store_result(conn: Connection, game_id: int, home_id: int, away_id: int,
                 played: Played) -> None:
    conn.execute(update(game).where(game.c.id == game_id).values(
        status="final", home_score=played.home, away_score=played.away,
        overtimes=played.overtimes,
        periods=json.dumps({"home": list(played.periods[0]), "away": list(played.periods[1])})))
    if played.team_stats is not None:
        conn.execute(team_game_stat.insert(), [
            {"game_id": game_id, "team_id": team_id, "stats": json.dumps(stats)}
            for team_id, stats in zip((home_id, away_id), played.team_stats, strict=True)])
    if played.players is not None:
        rows = [row for team_id, lines in zip((home_id, away_id), played.players, strict=True)
                for row in _player_rows(game_id, team_id, lines)]
        if rows:
            conn.execute(player_game_stat.insert(), rows)
            history_hooks.after_game(conn, game_id)  # M9: single-game records
    if played.report is not None:
        blob = zlib.compress(json.dumps(played.report, separators=(",", ":")).encode(), 6)
        conn.execute(game_report.insert(), [{"game_id": game_id, "report": blob}])


def _player_rows(game_id: int, team_id: int,
                 lines: Mapping[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """One row per real player, a JSON line per stat group he has."""
    by_player: dict[int, dict[str, Any]] = {}
    for group in STAT_GROUPS:
        for line in lines.get(group, []):
            pid = int(line["id"])
            if pid <= 0:
                continue
            row = by_player.setdefault(pid, {"game_id": game_id, "player_id": pid,
                                             "team_id": team_id,
                                             **dict.fromkeys(STAT_GROUPS)})
            row[group] = json.dumps(line, separators=(",", ":"))
    return list(by_player.values())


def read_report(conn: Connection, game_id: int) -> dict[str, Any] | None:
    blob = conn.execute(select(game_report.c.report)
                        .where(game_report.c.game_id == game_id)).scalar()
    if blob is None:
        return None
    report: dict[str, Any] = json.loads(zlib.decompress(blob))
    return report


# --- Injuries -------------------------------------------------------------------------------


def injured(conn: Connection) -> frozenset[int]:
    """Players out this week: an injury clock still running."""
    ids: list[int] = list(conn.execute(
        select(player_state.c.player_id).where(player_state.c.injury_weeks > 0)).scalars())
    return frozenset(ids)


def tick_injuries(conn: Connection) -> None:
    """A week has passed: every running clock drops by one, and those that reach 0 heal."""
    conn.execute(update(player_state).where(player_state.c.injury_weeks > 0)
                 .values(injury_weeks=player_state.c.injury_weeks - 1))
    conn.execute(update(player_state).where(player_state.c.injury_weeks <= 0)
                 .values(injury=None, injury_weeks=0, season_ending=False))


def mark_season_ending(conn: Connection, season: int) -> list[int]:
    """Flag injuries that outlast the season: more weeks than the player's team has games left
    on its schedule (regular season, and any postseason games already set). Returns the players
    newly flagged."""
    rows = conn.execute(select(player_state.c.player_id, player_state.c.injury_weeks,
                               player.c.team_id)
                        .join(player, player.c.id == player_state.c.player_id)
                        .where(player_state.c.injury_weeks > 0,
                               player_state.c.season_ending.is_(False),
                               player.c.team_id.is_not(None), college_player())).all()
    if not rows:
        return []
    left: Counter[int] = Counter()
    for home, away in conn.execute(select(game.c.home_id, game.c.away_id).where(
            game.c.season == season, game.c.status == "scheduled")):
        left[int(home)] += 1
        left[int(away)] += 1
    flagged = sorted(int(r.player_id) for r in rows if int(r.injury_weeks) > left[int(r.team_id)])
    if flagged:
        conn.execute(update(player_state).where(player_state.c.player_id.in_(flagged))
                     .values(season_ending=True))
    return flagged


def record_injuries(conn: Connection, injuries: Iterable[Mapping[str, Any]]) -> None:
    """New injuries from this week's games: ``weeks`` is the games he misses (0: back for the
    next one, so nothing is kept)."""
    worst: dict[int, tuple[int, str]] = {}
    for injury in injuries:
        pid, weeks = int(injury["player"]["id"]), int(injury["weeks"])
        if pid > 0 and weeks > 0 and weeks > worst.get(pid, (0, ""))[0]:
            worst[pid] = (weeks, str(injury["kind"]))
    if not worst:
        return
    known: set[int] = set(conn.execute(select(player_state.c.player_id)
                                       .where(player_state.c.player_id.in_(list(worst))))
                          .scalars())
    for pid, (weeks, kind) in sorted(worst.items()):
        if pid in known:
            conn.execute(update(player_state).where(player_state.c.player_id == pid)
                         .values(injury=kind, injury_weeks=weeks))
        else:
            conn.execute(player_state.insert(), [{"player_id": pid, "injury": kind,
                                                  "injury_weeks": weeks}])
