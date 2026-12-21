"""Records (M9): single-game, season and career, for the FBS and for every FBS program, kept from
the career's first season. Each list holds the best few (history.yaml ``records.keep``).

- A game's lines are checked as the game is stored (``update_game``).
- Season and career lists are checked at the season's end (``update_season``): the season's lines
  summed, and careers as the stored season totals plus this season.

When a record falls, the news says so: for the FBS, and for the user's program. A record set in
this same season doesn't count as falling, so a career's first season (when every list starts
empty) is quiet.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from sqlalchemy import Connection, and_, bindparam, select

from cfbcoach.career.meta import read_career
from cfbcoach.career.news import NewsDesk
from cfbcoach.history.config import RecordStatDef, load_history
from cfbcoach.history.stats import add_line, flat, season_lines, stored_totals
from cfbcoach.history.tables import record_entry
from cfbcoach.persistence.schema import STAT_GROUPS, game, news, player, player_game_stat, team

KIND_LABELS = {"game": "single-game", "season": "single-season", "career": "career"}


@dataclass(frozen=True)
class Entry:
    value: float
    player_id: int
    team_id: int
    season: int
    game_id: int | None
    date: str | None

    def ident(self, kind: str) -> tuple[int, int | None]:
        """Who the entry is: a career is one entry per player, a season per player-season, a
        game per player-game."""
        if kind == "career":
            return (self.player_id, None)
        if kind == "season":
            return (self.player_id, self.season)
        return (self.player_id, self.game_id)


def _load(conn: Connection, scopes: Iterable[str], kind: str) -> dict[tuple[str, str], list[Entry]]:
    out: dict[tuple[str, str], list[Entry]] = {}
    for r in conn.execute(select(record_entry).where(record_entry.c.kind == kind,
                                                     record_entry.c.scope.in_(list(scopes)))
                          .order_by(record_entry.c.rank)):
        out.setdefault((r.scope, r.stat), []).append(
            Entry(float(r.value), int(r.player_id), int(r.team_id), int(r.season), r.game_id,
                  r.date))
    return out


def merge(old: list[Entry], new: Iterable[Entry], kind: str, keep: int) -> list[Entry]:
    """The best ``keep`` of both (a player's newer entry replaces his own older one); on a tie the
    one already there stays ahead."""
    rows: dict[tuple[int, int | None], tuple[int, Entry]] = {}
    for i, e in enumerate(old):
        rows[e.ident(kind)] = (i, e)
    n = len(old)
    for e in new:
        key = e.ident(kind)
        if key not in rows or e.value > rows[key][1].value:
            rows[key] = (n, e)
            n += 1
    ordered = sorted(rows.values(), key=lambda x: (-x[1].value, x[0]))
    return [e for _, e in ordered[:keep]]


def _write(conn: Connection, kind: str, lists: Mapping[tuple[str, str], list[Entry]]) -> None:
    """Replace the lists ``lists`` ((scope, stat) -> entries) of ``kind``: one delete and one
    insert for them all (each list is its own rows, so this is the same as list by list)."""
    if not lists:
        return
    conn.execute(record_entry.delete().where(and_(record_entry.c.scope == bindparam("_scope"),
                                                  record_entry.c.kind == bindparam("_kind"),
                                                  record_entry.c.stat == bindparam("_stat"))),
                 [{"_scope": scope, "_kind": kind, "_stat": stat} for scope, stat in lists])
    rows = [{"scope": scope, "kind": kind, "stat": stat, "rank": i + 1, "value": e.value,
             "player_id": e.player_id, "team_id": e.team_id, "season": e.season,
             "game_id": e.game_id, "date": e.date}
            for (scope, stat), entries in lists.items() for i, e in enumerate(entries)]
    if rows:
        conn.execute(record_entry.insert(), rows)


def _value(v: float) -> str:
    return f"{v:g}" if v != int(v) else f"{int(v):,}"


def _apply(conn: Connection, kind: str, candidates: Mapping[tuple[str, str], list[Entry]],
           season: int, day: str, user_scope: str | None | Callable[[], str | None],
           desk: NewsDesk | None) -> list[str]:
    """Merge candidates into their lists; news for fallen records. Returns the headlines.
    ``user_scope`` (the user's team's key) may be given as a function, called only if needed."""

    def user() -> str | None:
        nonlocal user_scope
        if callable(user_scope):
            user_scope = user_scope()
        return user_scope

    cfg = load_history().records
    labels = {s.key: s.label for s in cfg.stats}
    lists = _load(conn, {scope for scope, _ in candidates}, kind)
    fallen: list[tuple[str, str, Entry, Entry]] = []
    changed: dict[tuple[str, str], list[Entry]] = {}
    for (scope, stat), new in candidates.items():
        old = lists.get((scope, stat), [])
        merged = merge(old, new, kind, cfg.keep)
        if merged == old:
            continue
        changed[(scope, stat)] = merged
        if old and merged[0] != old[0] and old[0].season < season \
                and merged[0].ident(kind) != old[0].ident(kind) \
                and (scope == "fbs" or scope == user()):
            fallen.append((scope, stat, merged[0], old[0]))
    _write(conn, kind, changed)
    if not fallen:
        return []
    ids = {e.player_id for _, _, e, o in fallen} | {o.player_id for _, _, e, o in fallen}
    names = {int(r.id): f"{r.first_name} {r.last_name}" for r in conn.execute(
        select(player.c.id, player.c.first_name, player.c.last_name).where(player.c.id.in_(ids)))}
    schools = {int(r.id): (r.key, r.school)
               for r in conn.execute(select(team.c.id, team.c.key, team.c.school))}
    out = []
    for scope, stat, e, o in fallen:
        where = "FBS" if scope == "fbs" else schools[e.team_id][1]
        headline = (f"{names.get(e.player_id, 'A player')} sets the {where} {KIND_LABELS[kind]} "
                    f"record: {_value(e.value)} {labels[stat].lower()}")
        body = (f"The old mark was {_value(o.value)}, by {names.get(o.player_id, 'a player')} "
                f"of {schools[o.team_id][1]} in {o.season}.")
        conn.execute(news.insert(), [{"date": day, "season": season, "kind": "record",
                                      "team_id": e.team_id, "headline": headline, "body": body}])
        if desk is not None:
            desk.headlines.append(headline)
        out.append(headline)
    return out


def _value_of(stats: Mapping[str, float], s: RecordStatDef) -> float:
    return float(stats.get(s.key, 0.0))


def _user_scope(conn: Connection) -> str | None:
    try:
        return read_career(conn).team
    except Exception:  # noqa: BLE001 - no career (a world, or a test's bare database)
        return None


def _fbs(conn: Connection, ids: Iterable[int] | None = None) -> dict[int, str]:
    """FBS teams' keys by id (all of them, or those of ``ids``)."""
    query = select(team.c.id, team.c.key).where(team.c.level == "FBS")
    if ids is not None:
        query = query.where(team.c.id.in_(list(ids)))
    return {int(r.id): r.key for r in conn.execute(query)}


def update_game(conn: Connection, game_id: int) -> list[str]:
    """Single-game records from a game just stored."""
    g = conn.execute(select(game.c.season, game.c.date).where(game.c.id == game_id)).first()
    if g is None:
        return []
    stats = load_history().records.stats
    rows = conn.execute(select(player_game_stat)
                        .where(player_game_stat.c.game_id == game_id)).all()
    fbs = _fbs(conn, {int(r.team_id) for r in rows})  # the game's teams, if FBS
    candidates: dict[tuple[str, str], list[Entry]] = {}
    for r in rows:
        tid = int(r.team_id)
        if tid not in fbs:
            continue
        f = flat({grp: json.loads(raw) for grp in STAT_GROUPS
                  if (raw := getattr(r, grp)) is not None})
        for s in stats:
            v = _value_of(f, s)
            if v <= 0:
                continue
            e = Entry(v, int(r.player_id), tid, int(g.season), game_id, str(g.date))
            for scope in ("fbs", fbs[tid]):
                candidates.setdefault((scope, s.key), []).append(e)
    if not candidates:
        return []
    return _apply(conn, "game", candidates, int(g.season), str(g.date),
                  lambda: _user_scope(conn), None)


def update_season(conn: Connection, season: int, day: str, user_scope: str | None,
                  desk: NewsDesk) -> list[str]:
    """Season and career records at the season's end."""
    stats = load_history().records.stats
    fbs = _fbs(conn)
    lines, _, teams_of = season_lines(conn, season)
    out: list[str] = []
    season_c: dict[tuple[str, str], list[Entry]] = {}
    for pid, groups in lines.items():
        tid = teams_of[pid]
        if tid not in fbs:
            continue
        f = flat(groups)
        for s in stats:
            v = _value_of(f, s)
            if v > 0:
                e = Entry(v, pid, tid, season, None, day)
                for scope in ("fbs", fbs[tid]):
                    season_c.setdefault((scope, s.key), []).append(e)
    out += _apply(conn, "season", season_c, season, day, user_scope, desk)

    careers = stored_totals(conn, season)
    for pid, groups in lines.items():
        add_line(careers.setdefault(pid, {}), groups)
    career_c: dict[tuple[str, str], list[Entry]] = {}
    for pid in lines:  # careers still going this season: only theirs can change
        tid = teams_of[pid]
        if tid not in fbs:
            continue
        f = flat(careers[pid])
        for s in stats:
            v = _value_of(f, s)
            if v > 0:
                e = Entry(v, pid, tid, season, None, day)
                for scope in ("fbs", fbs[tid]):
                    career_c.setdefault((scope, s.key), []).append(e)
    out += _apply(conn, "career", career_c, season, day, user_scope, desk)
    return out

