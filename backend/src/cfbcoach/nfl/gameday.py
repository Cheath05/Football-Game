"""An NFL user's game reports (docs/NFL.md, N4a): the scouting report before his club's game and the
summary after it, in the same shapes as college's (career/scout_report.py, career/postgame.py), from
the NFL's games, box scores and rosters. Read only."""

import json
from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, func, or_, select

from cfbcoach.career.meta import CareerError
from cfbcoach.career.postgame import hurt_in, player_of_game, stat_line
from cfbcoach.career.queries import NotFound, NotPlayed
from cfbcoach.career.scout_report import METRICS, season_stats, suggestions, tendencies
from cfbcoach.career.sim import Simulator, default_sim
from cfbcoach.defs.weekly import load_weekly
from cfbcoach.nfl import replays
from cfbcoach.nfl import season as nfl_season
from cfbcoach.nfl.coaches import STATUS
from cfbcoach.nfl.queries import NflView
from cfbcoach.nfl.tables import (
    nfl_game,
    nfl_player_game_stat,
    nfl_player_state,
    nfl_slot,
    nfl_team_game_stat,
)
from cfbcoach.nfl.teams import NflTeam
from cfbcoach.nfl.user import last_club
from cfbcoach.persistence.schema import player


def _mine(conn: Connection, view: NflView) -> NflTeam:
    found = last_club(conn, view.meta)
    if found is None:
        raise CareerError("you don't coach in the NFL")
    return view.teams.by_id[found]


def _won(row: Any, team_id: int) -> tuple[str, str]:
    """(W, L or T, the score with the team's points first)."""
    ours, theirs = (row.home_score, row.away_score) if row.home_id == team_id else \
        (row.away_score, row.home_score)
    return ("W" if ours > theirs else "L" if ours < theirs else "T"), f"{ours}-{theirs}"


# --- Before the game ------------------------------------------------------------------------------


def scouting_report(conn: Connection, game_id: int | None = None,
                    sim: Simulator | None = None) -> dict[str, Any]:
    """ScoutingOut for ``game_id`` (by default his next game)."""
    cfg = load_weekly().scouting
    view = NflView(conn)
    me = _mine(conn, view)
    row = nfl_season.next_club_game(conn, view.meta, me.id) if game_id is None else \
        conn.execute(select(nfl_game).where(nfl_game.c.id == game_id)).first()
    if row is None:
        raise NotFound("no game left to scout this season" if game_id is None
                       else f"no NFL game {game_id}")
    if me.id not in (row.home_id, row.away_id):
        raise CareerError("only your own games are scouted")
    them = view.teams.by_id[row.away_id if row.home_id == me.id else row.home_id]
    games = {int(r.id): r for r in view.games(
        nfl_game.c.status == "final",
        or_(nfl_game.c.home_id == them.id, nfl_game.c.away_id == them.id))}
    stats = season_stats(games, conn.execute(select(
        nfl_team_game_stat.c.game_id, nfl_team_game_stat.c.team_id, nfl_team_game_stat.c.stats)
        .where(nfl_team_game_stat.c.game_id.in_(list(games)))), them.id, cfg)
    books = (sim or default_sim()).default_playbooks(conn, [them.key],
                                                     season=view.season)[them.key]
    offense, defense, metrics = tendencies(books[0], books[1], {}, cfg, "nfl")
    metrics.update({k: v for k, v in stats.items() if k in METRICS and v is not None})
    if stats.get("pass_share") is not None:
        offense = [{**line, "value": f"{stats['pass_share']:.0f}% passes this season"}
                   if line["key"] == "pass_share" else line for line in offense]
    played = sorted(games.values(), key=lambda r: (r.date, r.key))
    recent = []
    for r in reversed(played[-cfg.recent_games:] if cfg.recent_games else []):
        result, score = _won(r, them.id)
        home = r.home_id == them.id
        recent.append({"game_id": int(r.id), "result": result, "score": score,
                       "where": "vs" if home or r.neutral else "at",
                       "opponent": view.teams.by_id[r.away_id if home else r.home_id].brief()})
    return {
        "game": view.line(row),
        "opponent": {**view.side(them, None),
                     "conference_record": view.standings().records[them.key].division.text()},
        "recent": recent,
        "players": _best(conn, them.id, cfg.top_players),
        "offense": offense, "defense": defense,
        "stats": stats if stats.get("games") else None,
        "suggestions": suggestions(conn, me.id, metrics, cfg, STATUS),
    }


def _best(conn: Connection, team_id: int, n: int) -> list[dict[str, Any]]:
    """The club's best players who can dress, the injured marked."""
    rows = list(conn.execute(
        select(player.c.id, player.c.first_name, player.c.last_name, player.c.position,
               player.c.overall, player.c.jersey, player.c.years_pro)
        .where(player.c.team_id == team_id, player.c.status == "active",
               player.c.id.not_in(select(nfl_slot.c.player_id)))
        .order_by(player.c.overall.desc(), player.c.id).limit(n)))
    hurt = _hurt(conn)
    return [{"id": int(r.id), "name": f"{r.first_name} {r.last_name}", "position": r.position,
             "overall": int(r.overall), "jersey": r.jersey,
             "class_label": experience(int(r.years_pro or 0)),
             "injury": hurt[int(r.id)][1] if int(r.id) in hurt else None,
             "injury_weeks": hurt[int(r.id)][0] if int(r.id) in hurt else 0} for r in rows]


def experience(years: int) -> str:
    """"Rookie", "2nd year"... for a pro of ``years`` accrued seasons."""
    n = years + 1
    return "Rookie" if years <= 0 else \
        f"{n}{ {2: 'nd', 3: 'rd'}.get(n, 'st' if n == 21 else 'th')} year"


def _hurt(conn: Connection) -> dict[int, tuple[int, str | None]]:
    return {int(r.player_id): (int(r.injury_weeks), r.injury) for r in conn.execute(
        select(nfl_player_state).where(nfl_player_state.c.injury_weeks > 0))}


# --- After the game -------------------------------------------------------------------------------


def game_summary(conn: Connection, game_id: int) -> dict[str, Any]:
    """GameSummaryOut for one of his games."""
    cfg = load_weekly().postgame
    row = conn.execute(select(nfl_game).where(nfl_game.c.id == game_id)).first()
    if row is None:
        raise NotFound(f"no NFL game {game_id}")
    if row.status != "final":
        raise NotPlayed(f"NFL game {game_id} hasn't been played yet")
    view = NflView(conn, int(row.season))
    me = _mine(conn, view)
    if me.id not in (row.home_id, row.away_id):
        raise CareerError("the summary is for your own games")
    side = "home" if row.home_id == me.id else "away"
    them = view.teams.by_id[row.away_id if side == "home" else row.home_id]
    stats: Mapping[int, dict[str, Any]] = {int(tid): json.loads(raw) for tid, raw in conn.execute(
        select(nfl_team_game_stat.c.team_id, nfl_team_game_stat.c.stats)
        .where(nfl_team_game_stat.c.game_id == game_id))}
    result, score = _won(row, me.id)
    winner = row.home_id if row.home_score > row.away_score else \
        row.away_id if row.away_score > row.home_score else 0
    return {
        "game_id": int(row.id), "result": result, "score": score, "opponent": them.brief(),
        "player_of_game": player_of_game(
            conn.execute(select(nfl_player_game_stat).where(
                nfl_player_game_stat.c.game_id == game_id)
                .order_by(nfl_player_game_stat.c.player_id)), cfg, winner, view.teams.by_id),
        "key_stats": [stat_line(k, stats.get(me.id, {}), stats.get(them.id, {}))
                      for k in cfg.key_stats][:cfg.key_stats_shown] if stats else [],
        "ranking": _standing(conn, view, me, row),
        "injuries": hurt_in(replays.report(conn, int(row.season), game_id) or {}, side,
                            {i: (weeks, False) for i, (weeks, _) in _hurt(conn).items()}),
    }


def _standing(conn: Connection, view: NflView, me: NflTeam, row: Any) -> dict[str, Any]:
    """Where the game leaves the club: its place in the power rankings after the week against
    before it, or, in the playoffs, what the result means."""
    out: dict[str, Any] = {"before": None, "after": None}
    if row.kind == "playoff":
        through = _won(row, me.id)[0] == "W"
        text = "Super Bowl champions!" if through and row.round == "super-bowl" else \
            "On to the next round." if through else "Your season is over."
        return {**out, "status": "same", "text": text}
    week = int(row.week)
    left = conn.execute(select(func.count()).select_from(nfl_game).where(
        nfl_game.c.season == view.season, nfl_game.c.week == week,
        nfl_game.c.status == "scheduled")).scalar()
    ranks = [{r.team: r.rank for r in nfl_season.power(conn, view.meta, view.teams, w,
                                                       view.season)}.get(me.key)
             for w in (week - 1, week)]
    before, after = ranks
    if left or before is None or after is None:
        going = f"No. {before} in the power rankings going in. " if before else ""
        return {**out, "before": before, "status": "pending",
                "text": going + "The new ones come out once this week's games are done."}
    status = "up" if after < before else "down" if after > before else "same"
    text = {"up": f"Up {before - after} to No. {after} in the power rankings (from No. {before}).",
            "down": f"Down {after - before} to No. {after} in the power rankings "
                    f"(from No. {before}).",
            "same": f"Held at No. {after} in the power rankings."}[status]
    return {"before": before, "after": after, "status": status, "text": text}
