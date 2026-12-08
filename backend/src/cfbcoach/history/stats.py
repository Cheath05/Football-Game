"""Players' stat lines for the honours: a season's totals summed from the game lines (as the
rollover's ``season_totals`` does, without writing them), the stored season totals, flat stat
values (``pass_yds``, ``sacks``...) and what a line is worth ("production", in yards)."""

import json
from collections import Counter
from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.history.config import AwardsDef
from cfbcoach.persistence.schema import STAT_GROUPS, game, player_game_stat, player_season_stat

_NOT_SUMMED = {"id", "name", "pos", "jersey", "long", "rating"}

# Flat stat keys: (group, field).
FLAT: dict[str, tuple[str, str]] = {
    "pass_comp": ("passing", "comp"), "pass_att": ("passing", "att"),
    "pass_yds": ("passing", "yds"), "pass_td": ("passing", "td"), "pass_int": ("passing", "int"),
    "rush_car": ("rushing", "car"), "rush_yds": ("rushing", "yds"), "rush_td": ("rushing", "td"),
    "rec": ("receiving", "rec"), "rec_yds": ("receiving", "yds"), "rec_td": ("receiving", "td"),
    "tkl": ("defense", "tkl"), "tfl": ("defense", "tfl"), "sacks": ("defense", "sacks"),
    "def_int": ("defense", "int"), "pd": ("defense", "pd"), "ff": ("defense", "ff"),
    "def_td": ("defense", "td"),
    "fgm": ("kicking", "fgm"), "fga": ("kicking", "fga"), "xpm": ("kicking", "xpm"),
    "punts": ("punting", "punts"), "punt_yds": ("punting", "yds"), "in20": ("punting", "in20"),
    "kr_yds": ("returns", "kr_yds"), "pr_yds": ("returns", "pr_yds"), "ret_td": ("returns", "td"),
}


def add_line(total: dict[str, dict[str, float]], groups: Mapping[str, Mapping[str, Any]]) -> None:
    """Add a line's groups into ``total`` (longest plays kept)."""
    for group, line in groups.items():
        into = total.setdefault(group, {})
        for k, v in line.items():
            if k == "long" and isinstance(v, int | float):
                into["long"] = max(into.get("long", 0), v)
            elif k not in _NOT_SUMMED and isinstance(v, int | float):
                into[k] = into.get(k, 0) + v


def _groups(row: Any) -> dict[str, dict[str, Any]]:
    return {g: json.loads(raw) for g in STAT_GROUPS if (raw := getattr(row, g)) is not None}


def season_lines(conn: Connection, season: int) -> tuple[dict[int, dict[str, dict[str, float]]],
                                                         Counter[int], dict[int, int]]:
    """This season's lines so far, summed per player: (groups, games with a line, his team)."""
    totals: dict[int, dict[str, dict[str, float]]] = {}
    games: Counter[int] = Counter()
    teams: dict[int, int] = {}
    rows = conn.execute(select(player_game_stat).join(game, game.c.id == player_game_stat.c.game_id)
                        .where(game.c.season == season).order_by(game.c.date, game.c.id))
    for r in rows:
        pid = int(r.player_id)
        games[pid] += 1
        teams[pid] = int(r.team_id)
        add_line(totals.setdefault(pid, {}), _groups(r))
    return totals, games, teams


def stored_totals(conn: Connection, before: int) -> dict[int, dict[str, dict[str, float]]]:
    """Every player's stored season totals (``player_season_stat``) before ``before``, summed."""
    out: dict[int, dict[str, dict[str, float]]] = {}
    for r in conn.execute(select(player_season_stat).where(player_season_stat.c.season < before)):
        add_line(out.setdefault(int(r.player_id), {}), _groups(r))
    return out


def stored_games(conn: Connection, before: int) -> Counter[int]:
    out: Counter[int] = Counter()
    for pid, n in conn.execute(select(player_season_stat.c.player_id, player_season_stat.c.games)
                               .where(player_season_stat.c.season < before)):
        out[int(pid)] += int(n)
    return out


def flat(groups: Mapping[str, Mapping[str, float]]) -> dict[str, float]:
    """A line's flat stats: every key of ``FLAT`` (0 when missing)."""
    return {k: float(groups.get(g, {}).get(f, 0)) for k, (g, f) in FLAT.items()}


def production(f: Mapping[str, float], cfg: AwardsDef) -> float:
    """What a line is worth, in yards."""
    w = cfg.production
    value = sum(w.get(k, 0.0) * f[k] for k in (
        "pass_yds", "pass_td", "pass_int", "rush_yds", "rush_td", "rec", "rec_yds", "rec_td",
        "tkl", "tfl", "sacks", "def_int", "pd", "ff", "def_td", "fgm", "xpm", "in20",
        "kr_yds", "pr_yds", "ret_td"))
    value += w.get("fg_miss", 0.0) * max(0.0, f["fga"] - f["fgm"])
    if f["punts"] >= 20:
        value += w.get("punt_avg", 0.0) * (f["punt_yds"] / f["punts"] - 38)
    return value


def _n(x: float) -> str:
    return f"{round(x):,}"


def line_text(position: str, f: Mapping[str, float]) -> str:
    """A season in a few words, by what the player does: "4,120 pass yds, 38 TD, 6 INT"."""
    parts: list[str] = []
    if position == "QB" or f["pass_att"] >= 50:
        parts += [f"{_n(f['pass_yds'])} pass yds", f"{_n(f['pass_td'])} TD",
                  f"{_n(f['pass_int'])} INT"]
        if f["rush_yds"] >= 300 or f["rush_td"] >= 5:
            parts.append(f"{_n(f['rush_yds'])} rush yds")
    elif position in ("RB", "FB") or f["rush_car"] >= 60:
        parts += [f"{_n(f['rush_yds'])} rush yds", f"{_n(f['rush_td'] + f['rec_td'])} TD"]
        if f["rec_yds"] >= 200:
            parts.append(f"{_n(f['rec_yds'])} rec yds")
    elif position in ("WR", "TE") or f["rec"] >= 15:
        parts += [f"{_n(f['rec'])} rec", f"{_n(f['rec_yds'])} yds", f"{_n(f['rec_td'])} TD"]
    elif position == "K":
        parts += [f"{_n(f['fgm'])}/{_n(f['fga'])} FG", f"{_n(f['xpm'])} XP"]
    elif position == "P":
        avg = f["punt_yds"] / f["punts"] if f["punts"] else 0
        parts += [f"{avg:.1f} avg", f"{_n(f['in20'])} inside 20"]
    elif f["tkl"] or f["sacks"] or f["def_int"]:
        parts.append(f"{_n(f['tkl'])} tkl")
        if f["tfl"]:
            parts.append(f"{f['tfl']:g} TFL")
        if f["sacks"]:
            parts.append(f"{f['sacks']:g} sacks")
        if f["def_int"]:
            parts.append(f"{_n(f['def_int'])} INT")
    if f["kr_yds"] + f["pr_yds"] >= 400 and position not in ("QB",):
        parts.append(f"{_n(f['kr_yds'] + f['pr_yds'])} ret yds")
    return ", ".join(parts)
