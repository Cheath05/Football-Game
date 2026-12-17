"""The national leaders (history.yaml's ``leaders``): the FBS's best in each stat, for the season
being played (summed from its game lines) or a finished one (its stored season totals), across
the FBS or in one conference. Also the Heisman watch's reason line ("2,840 pass yds, 27 TD ·
#3 Oregon, 8-1")."""

import json
from collections import Counter
from typing import Any

from sqlalchemy import Connection, func, select

from cfbcoach.career.meta import read_career
from cfbcoach.career.teams import Teams, load_teams_info
from cfbcoach.engine.report import passer_rating
from cfbcoach.history.config import LeaderStatDef, load_history
from cfbcoach.history.stats import add_line, flat, season_lines
from cfbcoach.persistence.schema import STAT_GROUPS, game, player, player_season_stat


class NoSeason(Exception):
    """A season this career hasn't played."""


def _stored(conn: Connection, season: int) -> tuple[dict[int, dict[str, dict[str, float]]],
                                                   Counter[int], dict[int, int]]:
    """A finished season's stored totals, per player: (groups, games, his team). A player with
    lines for two teams counts for the one he played most for."""
    totals: dict[int, dict[str, dict[str, float]]] = {}
    games: Counter[int] = Counter()
    most: dict[int, tuple[int, int]] = {}
    for r in conn.execute(select(player_season_stat).where(player_season_stat.c.season == season)
                          .order_by(player_season_stat.c.player_id,
                                    player_season_stat.c.team_id)):
        pid = int(r.player_id)
        add_line(totals.setdefault(pid, {}), {g: json.loads(raw) for g in STAT_GROUPS
                                              if (raw := getattr(r, g)) is not None})
        games[pid] += int(r.games)
        if pid not in most or int(r.games) > most[pid][1]:
            most[pid] = (int(r.team_id), int(r.games))
    return totals, games, {pid: tid for pid, (tid, _) in most.items()}


def _team_games(conn: Connection, season: int) -> Counter[int]:
    out: Counter[int] = Counter()
    for home, away in conn.execute(select(game.c.home_id, game.c.away_id).where(
            game.c.season == season, game.c.status == "final")):
        out[int(home)] += 1
        out[int(away)] += 1
    return out


def _value(d: LeaderStatDef, f: dict[str, float]) -> float:
    if d.key == "pass_rating":
        return passer_rating(int(f["pass_comp"]), int(f["pass_att"]), int(f["pass_yds"]),
                             int(f["pass_td"]), int(f["pass_int"]))
    return f[d.key]


def _shown(d: LeaderStatDef, value: float) -> str:
    if d.key == "pass_rating":
        return f"{value:.1f}"
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.1f}"


def _line(d: LeaderStatDef, f: dict[str, float], games: int) -> str:
    """What sits under the figure: the context a fan reads it with."""
    per = f" · {games} {'game' if games == 1 else 'games'}"
    if d.group == "Passing":
        pct = f["pass_comp"] / f["pass_att"] * 100 if f["pass_att"] else 0.0
        return (f"{f['pass_comp']:.0f}/{f['pass_att']:.0f} ({pct:.1f}%), "
                f"{f['pass_td']:.0f} TD, {f['pass_int']:.0f} INT{per}")
    if d.group == "Rushing":
        ypc = f["rush_yds"] / f["rush_car"] if f["rush_car"] else 0.0
        return f"{f['rush_car']:.0f} car, {ypc:.1f} avg, {f['rush_td']:.0f} TD{per}"
    if d.group == "Receiving":
        return f"{f['rec']:.0f} rec, {f['rec_yds']:,.0f} yds, {f['rec_td']:.0f} TD{per}"
    return (f"{f['tkl']:.0f} tkl, {f['tfl']:g} TFL, {f['sacks']:g} sacks, "
            f"{f['def_int']:.0f} INT{per}")


def _first_season(conn: Connection, now: int) -> int:
    first = conn.execute(select(func.min(game.c.season))).scalar()
    return int(first) if first is not None else now


def fbs_conferences(teams: Teams) -> list[dict[str, Any]]:
    """The FBS conferences with members, for the conference picker."""
    short: dict[str, str] = {}
    for t in teams.by_key.values():
        if t.level == "FBS" and t.tier != "IND":
            short[t.conference] = t.conference_name
    return [{"key": k, "short_name": s, "name": teams.conference_names.get(k, s)}
            for k, s in sorted(short.items(), key=lambda kv: kv[1])]


def leaders(conn: Connection, season: int | None = None,
            conference: str | None = None) -> dict[str, Any]:
    """docs-style LeadersOut: each stat's leaders, best first."""
    meta = read_career(conn)
    first = _first_season(conn, meta.season)
    year = meta.season if season is None else season
    if not first <= year <= meta.season:
        raise NoSeason(f"no {year} season in this career")
    teams = load_teams_info(conn, year)
    if conference is not None and conference not in teams.conference_names:
        raise NoSeason(f"no conference {conference!r}")
    cfg = load_history().leaders
    # The season being played is summed from its game lines; a finished one was stored at its
    # rollover (and its game lines pruned).
    stored = year < meta.season
    totals, games, line_team = _stored(conn, year) if stored else season_lines(conn, year)
    team_games = _team_games(conn, year)
    pool: list[tuple[int, int, dict[str, float]]] = []
    for pid, groups in totals.items():
        tid = line_team.get(pid)
        t = teams.by_id.get(tid) if tid is not None else None
        if t is None or t.level != "FBS" or (conference is not None and t.conference != conference):
            continue
        pool.append((pid, t.id, flat(groups)))
    lists: list[tuple[LeaderStatDef, list[tuple[float, int, int, dict[str, float]]]]] = []
    wanted: set[int] = set()
    for d in cfg.stats:
        rows = []
        for pid, tid, f in pool:
            if d.key == "pass_rating" and f["pass_att"] < max(1.0, cfg.rating_attempts
                                                               * team_games[tid]):
                continue
            value = _value(d, f)
            if value > 0:
                rows.append((value, pid, tid, f))
        rows.sort(key=lambda r: (-r[0], r[1]))
        top = rows[:cfg.shown]
        wanted |= {pid for _, pid, _, _ in top}
        lists.append((d, top))
    people = {int(r.id): {"id": int(r.id), "name": f"{r.first_name} {r.last_name}",
                          "position": r.position}
              for r in conn.execute(select(player.c.id, player.c.first_name, player.c.last_name,
                                           player.c.position)
                                    .where(player.c.id.in_(sorted(wanted))))} if wanted else {}
    categories = []
    for d, top in lists:
        out = []
        for rank, (value, pid, tid, f) in enumerate(top, start=1):
            out.append({"rank": rank, "player": people[pid], "team": teams.by_id[tid].brief(),
                        "value": round(value, 1), "shown": _shown(d, value),
                        "line": _line(d, f, games[pid])})
        categories.append({"key": d.key, "label": d.label, "group": d.group, "leaders": out})
    return {"season": year, "seasons": list(range(meta.season, first - 1, -1)),
            "current": year == meta.season, "conference": conference,
            "conferences": fbs_conferences(teams),
            "min_rating_attempts": cfg.rating_attempts, "categories": categories}


def weeks_played(conn: Connection, season: int) -> int:
    """How many weeks of the regular season have games played."""
    n = conn.execute(select(func.count(func.distinct(game.c.week))).where(
        game.c.season == season, game.c.kind == "regular", game.c.status == "final")).scalar()
    return int(n or 0)


def reason(line: str, school: str, record: tuple[int, int] | None, rank: int | None) -> str:
    """The Heisman watch's reason: his season, then his team's ranking and record."""
    team = f"#{rank} {school}" if rank is not None else school
    if record is not None:
        team += f", {record[0]}-{record[1]}"
    return f"{line} · {team}" if line else team

