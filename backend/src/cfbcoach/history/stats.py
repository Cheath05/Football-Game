"""Players' stat lines for the honours: a season's totals summed from the game lines (as the
rollover's ``season_totals`` does, without writing them), the stored season totals, flat stat
values (``pass_yds``, ``sacks``...) and what a line is worth ("production", in yards)."""

import json
from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any
from weakref import WeakKeyDictionary

from sqlalchemy import Connection, Engine, select, text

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


_NUMBER = (int, float)  # isinstance's tuple, made once (``int | float`` builds a union per call)


def add_line(total: dict[str, dict[str, float]], groups: Mapping[str, Mapping[str, Any]]) -> None:
    """Add a line's groups into ``total`` (longest plays kept)."""
    for group, line in groups.items():
        into = total.setdefault(group, {})
        for k, v in line.items():
            if k == "long" and isinstance(v, _NUMBER):
                into["long"] = max(into.get("long", 0), v)
            elif k not in _NOT_SUMMED and isinstance(v, _NUMBER):
                into[k] = into.get(k, 0) + v


def _groups(row: Any) -> dict[str, dict[str, Any]]:
    return {g: json.loads(raw) for g in STAT_GROUPS if (raw := getattr(row, g)) is not None}


def season_lines(conn: Connection, season: int, kinds: Collection[str] | None = None
                 ) -> tuple[dict[int, dict[str, dict[str, float]]], Counter[int], dict[int, int]]:
    """This season's lines so far, summed per player: (groups, games with a line, his team).
    ``kinds``: only games of these kinds (the awards: "regular" and "title")."""
    totals: dict[int, dict[str, dict[str, float]]] = {}
    games: Counter[int] = Counter()
    teams: dict[int, int] = {}
    query = select(player_game_stat).join(game, game.c.id == player_game_stat.c.game_id) \
        .where(game.c.season == season)
    if kinds is not None:
        query = query.where(game.c.kind.in_(sorted(kinds)))
    rows = conn.execute(query.order_by(game.c.date, game.c.id))
    for r in rows:
        pid = int(r.player_id)
        games[pid] += 1
        teams[pid] = int(r.team_id)
        add_line(totals.setdefault(pid, {}), _groups(r))
    return totals, games, teams


@dataclass
class _Running:
    """A season's lines summed so far (``season_flats``), up to the line with rowid ``last``."""

    last: int = 0
    lines_up_to_last: int = 0  # the table's lines with rowid <= last: a deletion changes it
    flats: dict[int, dict[str, float]] = field(default_factory=dict)
    games: Counter[int] = field(default_factory=Counter)
    latest: dict[int, tuple[str, int, int]] = field(default_factory=dict)  # date, game, team


# Per open database (a load or an undo opens a new engine, so starts afresh), per season and
# kinds of game. Game lines are only ever added during a season (the rollover deletes the old
# season's, which the count of lines up to ``last`` notices).
_RUNNING: WeakKeyDictionary[Engine, dict[tuple[int, tuple[str, ...]], _Running]] = \
    WeakKeyDictionary()
_COLUMNS = ", ".join(f"s.{g}" for g in STAT_GROUPS)


def season_flats(conn: Connection, season: int, kinds: Collection[str]
                 ) -> tuple[dict[int, dict[str, float]], Counter[int], dict[int, int]]:
    """``season_lines`` for ``kinds`` of game, as flat stats: (each player's ``flat`` totals,
    his games with a line, his team). The same values, kept per open database and added to as
    lines come in, so only the new lines are read (the Heisman watch on every Home). Read only:
    the dicts are the kept ones."""
    key = (season, tuple(sorted(kinds)))
    store = _RUNNING.setdefault(conn.engine, {})
    run = store.get(key)
    newest, up_to = conn.execute(text(
        "SELECT coalesce(max(rowid), 0), (SELECT count(*) FROM player_game_stat "
        "WHERE rowid <= :last) FROM player_game_stat"),
        {"last": run.last if run is not None else 0}).one()
    if run is None or newest < run.last or up_to != run.lines_up_to_last:
        run = store[key] = _Running()
    if newest > run.last:
        marks = ", ".join(f":k{i}" for i in range(len(key[1])))
        params: dict[str, Any] = {"season": season, "after": run.last, "newest": newest}
        params.update({f"k{i}": k for i, k in enumerate(key[1])})
        rows = conn.execute(text(
            f"SELECT s.player_id, s.team_id, g.date, g.id, {_COLUMNS} FROM player_game_stat s "
            "JOIN game g ON g.id = s.game_id WHERE g.season = :season "
            f"AND g.kind IN ({marks}) AND s.rowid > :after AND s.rowid <= :newest "
            "ORDER BY g.date, g.id"), params)
        for r in rows:
            pid = int(r.player_id)
            f = run.flats.get(pid)
            if f is None:
                f = run.flats[pid] = dict.fromkeys(FLAT, 0.0)
            groups = _groups(r)
            for k, (g, name) in FLAT.items():
                value = groups.get(g, {}).get(name)
                if isinstance(value, _NUMBER):
                    f[k] += value
            run.games[pid] += 1
            mark = (str(r.date), int(r.id), int(r.team_id))
            if pid not in run.latest or mark[:2] >= run.latest[pid][:2]:
                run.latest[pid] = mark
        run.last = int(newest)
        run.lines_up_to_last = int(conn.execute(text(
            "SELECT count(*) FROM player_game_stat WHERE rowid <= :last"),
            {"last": run.last}).scalar_one())
    return run.flats, run.games, {pid: m[2] for pid, m in run.latest.items()}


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


def player_seasons(conn: Connection, player_id: int, current: int
                   ) -> list[tuple[int, int, int, dict[str, dict[str, float]], bool]]:
    """A player's seasons, oldest first: (season, team id, games with a line, the summed
    groups, whether it is ``current`` and still being played). The stored season totals, then
    the current season summed from its game lines (until the rollover stores it)."""
    out: list[tuple[int, int, int, dict[str, dict[str, float]], bool]] = []
    stored: set[tuple[int, int]] = set()
    for r in conn.execute(select(player_season_stat)
                          .where(player_season_stat.c.player_id == player_id)
                          .order_by(player_season_stat.c.season, player_season_stat.c.team_id)):
        total: dict[str, dict[str, float]] = {}
        add_line(total, _groups(r))
        out.append((int(r.season), int(r.team_id), int(r.games), total, False))
        stored.add((int(r.season), int(r.team_id)))
    live: dict[int, tuple[int, dict[str, dict[str, float]]]] = {}
    for r in conn.execute(select(player_game_stat)
                          .join(game, game.c.id == player_game_stat.c.game_id)
                          .where(game.c.season == current,
                                 player_game_stat.c.player_id == player_id)
                          .order_by(game.c.date, game.c.id)):
        n, total = live.get(int(r.team_id), (0, {}))
        add_line(total, _groups(r))
        live[int(r.team_id)] = (n + 1, total)
    for team_id, (n, total) in sorted(live.items()):
        if (current, team_id) not in stored:
            out.append((current, team_id, n, total, True))
    return out
