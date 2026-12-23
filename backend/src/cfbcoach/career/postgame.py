"""The summary after one of the user's games (docs/SEASON.md, "The weekly flow"): the player of the
game, a few key stats beside the opponent's, how his AP ranking moved, and who was hurt in it and
for how long. Worked out from the box scores, the polls and the stored report; read only.

The poll after a game comes out once its week's games are done (the week's step), so straight
after the game the movement may not be known yet: ``ranking.status`` is then "pending".
Weekly.yaml's ``postgame`` holds which stats show and how the player of the game is scored.
"""

import json
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.queries import NotFound, NotPlayed, View, ap_poll
from cfbcoach.career.store import read_report
from cfbcoach.defs.weekly import PostgameDef, load_weekly
from cfbcoach.persistence.schema import (
    STAT_GROUPS,
    game,
    player_game_stat,
    player_state,
    poll,
    team_game_stat,
)

LABELS = {"total_yards": "Total yards", "pass_yds": "Passing yards", "rush_yds": "Rushing yards",
          "turnovers": "Turnovers", "third_down": "Third downs", "possession": "Possession",
          "first_downs": "First downs", "penalties": "Penalties", "sacked": "Sacks allowed"}


def game_summary(conn: Connection, game_id: int) -> dict[str, Any]:
    """docs/SEASON.md's GameSummaryOut for one of the user's played games."""
    cfg = load_weekly().postgame
    if read_career(conn).league == "nfl":
        from cfbcoach.nfl import gameday

        return gameday.game_summary(conn, game_id)
    row = conn.execute(select(game).where(game.c.id == game_id)).first()
    if row is None:
        raise NotFound(f"no game {game_id}")
    if row.status != "final":
        raise NotPlayed(f"game {game_id} hasn't been played yet")
    view = View(conn, int(row.season))
    user = view.team(view.meta.team)
    if user.id not in (row.home_id, row.away_id):
        raise CareerError("the summary is for your own games")
    side = "home" if row.home_id == user.id else "away"
    them = view.teams.by_id[row.away_id if side == "home" else row.home_id]
    ours, theirs = (row.home_score, row.away_score) if side == "home" else \
        (row.away_score, row.home_score)
    stats = {int(tid): json.loads(raw) for tid, raw in conn.execute(
        select(team_game_stat.c.team_id, team_game_stat.c.stats)
        .where(team_game_stat.c.game_id == game_id))}
    won = ours > theirs
    return {
        "game_id": int(row.id),
        "result": "W" if won else "L",
        "score": f"{ours}-{theirs}",
        "opponent": them.brief(),
        "player_of_game": player_of_game(
            conn.execute(select(player_game_stat).where(player_game_stat.c.game_id == game_id)
                         .order_by(player_game_stat.c.player_id)), cfg,
            row.home_id if row.home_score > row.away_score else row.away_id, view.teams.by_id),
        "key_stats": [stat_line(k, stats.get(user.id, {}), stats.get(them.id, {}))
                      for k in cfg.key_stats][:cfg.key_stats_shown] if stats else [],
        "ranking": _ranking(conn, row, user.id),
        "injuries": hurt_in(read_report(conn, game_id) or {}, side, _states(conn)),
    }


def stat_line(key: str, ours: dict[str, Any], theirs: dict[str, Any]) -> dict[str, str]:
    def show(s: dict[str, Any]) -> str:
        if key == "third_down":
            return f"{int(s.get('third_conv', 0))}/{int(s.get('third_att', 0))}"
        if key == "possession":
            seconds = int(s.get("possession_seconds", 0))
            return f"{seconds // 60}:{seconds % 60:02d}"
        if key == "penalties":
            return f"{int(s.get('penalties', 0))}-{int(s.get('penalty_yds', 0))}"
        return str(int(s.get(key, 0)))

    return {"key": key, "label": LABELS[key], "ours": show(ours), "theirs": show(theirs)}


def _line_text(group: str, line: dict[str, Any]) -> str:
    def g(k: str) -> int:
        return int(line.get(k, 0))

    parts: list[str]
    if group == "passing":
        parts = [f"{g('comp')}/{g('att')}", f"{g('yds')} yds"]
        parts += [f"{g('td')} TD"] if g("td") else []
        parts += [f"{g('int')} INT"] if g("int") else []
    elif group == "rushing":
        parts = [f"{g('car')} car", f"{g('yds')} yds"] + ([f"{g('td')} TD"] if g("td") else [])
    elif group == "receiving":
        parts = [f"{g('rec')} rec", f"{g('yds')} yds"] + ([f"{g('td')} TD"] if g("td") else [])
    elif group == "defense":
        sacks = float(line.get("sacks", 0))
        parts = [f"{g('tkl')} tkl"] + ([f"{sacks:g} sacks"] if sacks else [])
        parts += [f"{g('int')} INT"] if g("int") else []
        parts += [f"{g('ff')} FF"] if g("ff") else []
    elif group == "kicking":
        parts = [f"{g('fgm')}/{g('fga')} FG", f"{g('pts')} pts"]
    elif group == "returns":
        parts = [f"{g('kr_yds') + g('pr_yds')} return yds"] + ([f"{g('td')} TD"]
                                                               if g("td") else [])
    else:
        parts = [f"{g('punts')} punts", f"{g('yds')} yds"]
    return ", ".join(parts)


def player_of_game(rows: Iterable[Any], cfg: PostgameDef, winner_id: int,
                   teams: Mapping[int, Any]) -> dict[str, Any] | None:
    """The best line among a game's player rows, as weekly.yaml scores them (``teams`` by id)."""
    best: tuple[float, int] | None = None
    found: dict[int, tuple[int, list[tuple[float, str, dict[str, Any]]]]] = {}
    for r in rows:
        scored: list[tuple[float, str, dict[str, Any]]] = []
        for group in STAT_GROUPS:
            raw = getattr(r, group)
            if raw is None or group not in cfg.score:
                continue
            line = json.loads(raw)
            points = float(sum(w * float(line.get(k, 0)) for k, w in cfg.score[group].items()))
            scored.append((points, group, line))
        if not scored:
            continue
        total = sum(p for p, _, _ in scored) + (cfg.winner_bonus if r.team_id == winner_id
                                               else 0.0)
        pid = int(r.player_id)
        found[pid] = (int(r.team_id), scored)
        if best is None or total > best[0]:
            best = (total, pid)
    if best is None:
        return None
    team_id, scored = found[best[1]]
    scored.sort(key=lambda s: (-s[0], STAT_GROUPS.index(s[1])))
    first = scored[0][2]
    team = teams.get(team_id)
    return {"id": best[1], "name": str(first.get("name", "")),
            "position": str(first.get("pos", "")),
            "team": None if team is None else team.brief(),
            "line": "; ".join(_line_text(group, line) for points, group, line in scored[:2]
                              if points > 0) or _line_text(scored[0][1], first)}


def _ranking(conn: Connection, row: Any, user_id: int) -> dict[str, Any]:
    season, week = int(row.season), int(row.week)
    going_in = ap_poll(conn, season, week)
    before = going_in.ranks.get(user_id) if going_in is not None else None
    after_week = conn.execute(select(poll.c.week).where(
        poll.c.season == season, poll.c.poll == "ap", poll.c.week > week)
        .order_by(poll.c.week).limit(1)).scalar()
    if after_week is None:
        text = (f"#{before} going in. " if before else "") + \
            "The new poll comes out once this week's games are done."
        return {"status": "pending", "before": before, "after": None, "text": text}
    after = conn.execute(select(poll.c.rank).where(
        poll.c.season == season, poll.c.poll == "ap", poll.c.week == after_week,
        poll.c.team_id == user_id)).scalar()
    after = None if after is None else int(after)
    if before is None and after is None:
        status, text = "unranked", "Still outside the AP Top 25."
    elif before is None:
        status, text = "entered", f"Entered the AP Top 25 at #{after}!"
    elif after is None:
        status, text = "left", f"Dropped out of the AP Top 25 (was #{before})."
    elif after < before:
        status, text = "up", f"Up {before - after} to #{after} in the AP poll (from #{before})."
    elif after > before:
        status, text = "down", f"Down {after - before} to #{after} in the AP poll (from #{before})."
    else:
        status, text = "same", f"Held at #{after} in the AP poll."
    return {"status": status, "before": before, "after": after, "text": text}


def _states(conn: Connection) -> dict[int, tuple[int, bool]]:
    """Everyone hurt now: (games still to miss, whether his season is over)."""
    return {int(r.player_id): (int(r.injury_weeks), bool(r.season_ending)) for r in conn.execute(
        select(player_state.c.player_id, player_state.c.injury_weeks,
               player_state.c.season_ending).where(player_state.c.injury_weeks > 0))}


def hurt_in(report: Mapping[str, Any], side: str,
            now: Mapping[int, tuple[int, bool]]) -> list[dict[str, Any]]:
    """The side's players hurt in a game (``now``: how they stand today)."""
    hurt = [i for i in report.get("injuries", []) if i.get("team") == side]
    out = []
    for i in hurt:
        pid, weeks = int(i["player"]["id"]), int(i.get("weeks", 0))
        left, ending = now.get(pid, (0, False))
        out_text = ("Out for the season" if ending else "Back for the next game" if weeks == 0
                    else f"Out {weeks} week{'s' if weeks != 1 else ''}")
        out.append({"player": i["player"], "kind": str(i.get("kind", "injury")), "weeks": weeks,
                    "weeks_left": left, "season_ending": ending, "text": out_text})
    return out
