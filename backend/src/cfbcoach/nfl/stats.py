"""NFL players' stat lines: a season's totals, summed from ``nfl_player_game_stat`` or, for a season
already put away (nfl/offseason.py's ``put_away``), as they were kept in ``nfl_season_stat``; as the
college honours sum theirs, and the NFL's own passer rating."""

import json
from collections import Counter
from collections.abc import Collection

from sqlalchemy import Connection, select

from cfbcoach.history.stats import add_line
from cfbcoach.nfl.tables import nfl_game, nfl_player_game_stat, nfl_season_stat
from cfbcoach.persistence.schema import STAT_GROUPS

Lines = dict[int, dict[str, dict[str, float]]]


def season_lines(conn: Connection, season: int, kinds: Collection[str] = ("regular",),
                 game_ids: Collection[int] | None = None) -> tuple[Lines, Counter[int],
                                                                    dict[int, int]]:
    """Each player's lines summed over the season's games of ``kinds`` (or ``game_ids``):
    (groups, games with a line, his latest team)."""
    totals: Lines = {}
    games: Counter[int] = Counter()
    teams: dict[int, int] = {}
    if game_ids is None and tuple(kinds) == ("regular",):
        kept = conn.execute(select(nfl_season_stat).where(
            nfl_season_stat.c.season == season).order_by(nfl_season_stat.c.player_id)).all()
        for r in kept:
            pid = int(r.player_id)
            games[pid] += int(r.games)
            teams[pid] = int(r.team_id)
            add_line(totals.setdefault(pid, {}), {g: json.loads(raw) for g in STAT_GROUPS
                                                  if (raw := getattr(r, g)) is not None})
        if kept:
            return totals, games, teams
    query = select(nfl_player_game_stat).join(
        nfl_game, nfl_game.c.id == nfl_player_game_stat.c.game_id).where(
        nfl_game.c.season == season, nfl_game.c.kind.in_(sorted(kinds)))
    if game_ids is not None:
        query = query.where(nfl_game.c.id.in_(sorted(game_ids)))
    for r in conn.execute(query.order_by(nfl_game.c.date, nfl_game.c.id)):
        pid = int(r.player_id)
        games[pid] += 1
        teams[pid] = int(r.team_id)
        add_line(totals.setdefault(pid, {}), {g: json.loads(raw) for g in STAT_GROUPS
                                              if (raw := getattr(r, g)) is not None})
    return totals, games, teams


def passer_rating(comp: float, att: float, yds: float, td: float, ints: float) -> float:
    """The NFL's passer rating (0 to 158.3)."""
    if att <= 0:
        return 0.0

    def clamp(x: float) -> float:
        return max(0.0, min(2.375, x))

    a = clamp((comp / att - 0.3) * 5)
    b = clamp((yds / att - 3) * 0.25)
    c = clamp(td / att * 20)
    d = clamp(2.375 - ints / att * 25)
    return round((a + b + c + d) / 6 * 100, 1)
