"""The NFL's season awards (season.yaml's ``awards``): the All-Pro teams (calendar.yaml's
``all_pro`` day, after the regular season), the MVP, Offensive and Defensive Player of the Year
and the two Rookie of the Year awards (``honors``, the Thursday before the Super Bowl), and the
Super Bowl MVP.

A pro's score at his position mixes his regular-season production (in yards, history.yaml's
weights) and his overall, each as standard deviations of his position's pool, with his team's
winning percentage and a little story (a stream per player and season). The MVP leans on
quarterbacks and on winning; the rookie awards are for first-year pros (``years_pro`` 0).
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from statistics import fmean, pstdev
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.core.rng import derive_random, normal
from cfbcoach.defs.nfl_season import NflAwardsDef, load_nfl_season
from cfbcoach.history.config import load_history
from cfbcoach.history.stats import flat, line_text, production
from cfbcoach.nfl.season import post, records
from cfbcoach.nfl.stats import season_lines
from cfbcoach.nfl.tables import nfl_award
from cfbcoach.nfl.teams import NflTeams, load_nfl_teams
from cfbcoach.persistence.schema import player

AWARDS = {"mvp": "Most Valuable Player", "opoy": "Offensive Player of the Year",
          "dpoy": "Defensive Player of the Year", "oroy": "Offensive Rookie of the Year",
          "droy": "Defensive Rookie of the Year", "sb_mvp": "Super Bowl MVP"}
ALL_PRO = "all-pro"


@dataclass
class Pro:
    id: int
    key: str
    name: str
    position: str
    team_id: int
    overall: int
    rookie: bool
    games: int
    stats: dict[str, float]
    prod: float
    pct: float  # his team's winning percentage
    z_prod: float = 0.0
    z_rating: float = 0.0
    score: float = 0.0  # at his position
    story: float = 0.0

    @property
    def line(self) -> str:
        return line_text(self.position, self.stats)


def _z(values: Sequence[float]) -> list[float]:
    if len(values) < 2:
        return [0.0 for _ in values]
    mu, sd = fmean(values), pstdev(values)
    return [(v - mu) / sd if sd > 0 else 0.0 for v in values]


def _pct(record: str) -> float:
    parts = [int(x) for x in record.split("-")]
    w, l_, t = (parts + [0, 0, 0])[:3]
    games = w + l_ + t
    return (w + 0.5 * t) / games if games else 0.5


def pool(conn: Connection, meta: CareerMeta, teams: NflTeams,
         cfg: NflAwardsDef | None = None) -> list[Pro]:
    """Every pro on an NFL roster with his regular season, scored at his position."""
    cfg = cfg or load_nfl_season().awards
    weights = load_history().awards
    totals, games, line_team = season_lines(conn, meta.season)
    pcts = {teams.by_key[k].id: _pct(rec) for k, rec in records(conn, meta.season, teams).items()}
    out: list[Pro] = []
    for r in conn.execute(select(player.c.id, player.c.key, player.c.first_name,
                                 player.c.last_name, player.c.position, player.c.team_id,
                                 player.c.overall, player.c.years_pro)
                          .where(player.c.team_id.in_(list(teams.by_id)),
                                 player.c.years_pro.is_not(None))
                          .order_by(player.c.id)):
        pid = int(r.id)
        tid = line_team.get(pid, int(r.team_id))
        f = flat(totals.get(pid, {}))
        n = games.get(pid, 0)
        prod = production(f, weights) * min(1.0, n / cfg.min_games)
        story = normal(derive_random(meta.seed, "nfl-award-story", meta.season, r.key))
        out.append(Pro(id=pid, key=r.key, name=f"{r.first_name} {r.last_name}",
                       position=r.position, team_id=tid, overall=int(r.overall),
                       rookie=int(r.years_pro or 0) == 0, games=n, stats=f, prod=prod,
                       pct=pcts.get(tid, 0.5), story=story))
    by_pos: dict[str, list[Pro]] = defaultdict(list)
    for p in out:
        by_pos[p.position].append(p)
    for pos, group in by_pos.items():
        w = weights.weights.get(pos)
        played = [p for p in group if p.games > 0] or group
        zp = dict(zip((p.id for p in played), _z([p.prod for p in played]), strict=True))
        zr = dict(zip((p.id for p in group), _z([float(p.overall) for p in group]), strict=True))
        for p in group:
            p.z_prod, p.z_rating = zp.get(p.id, -2.0), zr[p.id]
            base = (w.production * p.z_prod + w.rating * p.z_rating) if w is not None \
                else p.z_rating
            if p.games == 0:
                base -= 3.0
            p.score = base + cfg.team_win * (p.pct - 0.5) * 2 + cfg.noise * p.story
    return out


def _value(p: Pro, weight: Mapping[str, float], team: float, cfg: NflAwardsDef) -> float:
    return weight[p.position] * (p.z_prod + 0.3 * p.z_rating) + team * (p.pct - 0.5) * 2 \
        + cfg.noise * p.story - (3.0 if p.games < cfg.min_games // 2 else 0.0)


def _ranked(pros: Iterable[Pro], value: Any, n: int) -> list[Pro]:
    return sorted(pros, key=lambda p: (-value(p), p.id))[:n]


def _store(conn: Connection, season: int, award: str, rows: Sequence[tuple[int, str, Pro]]) -> None:
    conn.execute(nfl_award.delete().where(nfl_award.c.season == season,
                                          nfl_award.c.award == award))
    if rows:
        conn.execute(nfl_award.insert(), [
            {"season": season, "award": award, "rank": rank, "slot": slot,
             "player_id": p.id, "team_id": p.team_id, "line": p.line}
            for rank, slot, p in rows])


def give_all_pro(conn: Connection, meta: CareerMeta, day: date) -> None:
    """The All-Pro teams: the best by position score, first and second teams."""
    cfg = load_nfl_season().awards
    teams = load_nfl_teams(conn, meta.season)
    pros = pool(conn, meta, teams, cfg)
    rows: list[tuple[int, str, Pro]] = []
    for pos, slots in cfg.all_pro.items():
        best = _ranked((p for p in pros if p.position == pos), lambda p: p.score,
                       slots * cfg.all_pro_teams)
        for i, p in enumerate(best):
            rows.append((i // slots + 1, pos, p))
    _store(conn, meta.season, ALL_PRO, rows)
    firsts = [p for rank, _, p in rows if rank == 1]
    club: dict[int, int] = defaultdict(int)
    for p in firsts:
        club[p.team_id] += 1
    if firsts:
        top = max(club, key=lambda t: (club[t], -t))
        t = teams.by_id[top]
        post(conn, day.isoformat(), meta.season, t.id, "The All-Pro teams are out",
             f"{club[top]} {t.name} make the first team, the most of any club. "
             + ", ".join(f"{p.position} {p.name}" for p in firsts[:4]) + " lead the way.")


def give_honors(conn: Connection, meta: CareerMeta, day: date) -> None:
    """The MVP, OPOY, DPOY, OROY and DROY, each with its finalists."""
    cfg = load_nfl_season().awards
    teams = load_nfl_teams(conn, meta.season)
    pros = pool(conn, meta, teams, cfg)
    offense = [p for p in pros if p.position in cfg.opoy]
    defense = [p for p in pros if p.position in cfg.dpoy]
    choices = {
        "mvp": _ranked((p for p in pros if p.position in cfg.mvp),
                       lambda p: _value(p, cfg.mvp, cfg.mvp_team, cfg), cfg.finalists),
        "opoy": _ranked(offense, lambda p: _value(p, cfg.opoy, cfg.team_win / 2, cfg),
                        cfg.finalists),
        "dpoy": _ranked(defense, lambda p: cfg.dpoy[p.position] * p.score, cfg.finalists),
        "oroy": _ranked((p for p in offense if p.rookie),
                        lambda p: _value(p, cfg.opoy, cfg.team_win / 2, cfg), cfg.finalists),
        "droy": _ranked((p for p in defense if p.rookie),
                        lambda p: cfg.dpoy[p.position] * p.score, cfg.finalists),
    }
    for award, best in choices.items():
        _store(conn, meta.season, award, [(i, "", p) for i, p in enumerate(best, start=1)])
        if best:
            p = best[0]
            t = teams.by_id.get(p.team_id)
            club = f" of the {t.name}" if t is not None else ""
            post(conn, day.isoformat(), meta.season, p.team_id,
                 f"{p.name} is the NFL's {AWARDS[award]}",
                 f"{p.position} {p.name}{club}: {p.line or 'a season to remember'}.")


def give_super_bowl_mvp(conn: Connection, meta: CareerMeta, game_id: int, team_id: int,
                        day: date) -> None:
    """The winners' best game in the Super Bowl (a quarterback's counts a little more)."""
    cfg = load_nfl_season().awards
    weights = load_history().awards
    totals, games, line_team = season_lines(conn, meta.season, ("playoff",), (game_id,))
    best: tuple[float, int] | None = None
    for pid, groups in totals.items():
        if line_team.get(pid) != team_id:
            continue
        f = flat(groups)
        value = production(f, weights)
        position = conn.execute(select(player.c.position).where(player.c.id == pid)).scalar()
        if position == "QB":
            value *= cfg.super_bowl_mvp_qb
        if best is None or value > best[0] or (value == best[0] and pid < best[1]):
            best = (value, pid)
    if best is None:
        return
    r = conn.execute(select(player).where(player.c.id == best[1])).one()
    f = flat(totals[best[1]])
    line = line_text(r.position, f)
    conn.execute(nfl_award.delete().where(nfl_award.c.season == meta.season,
                                          nfl_award.c.award == "sb_mvp"))
    conn.execute(nfl_award.insert(), [{"season": meta.season, "award": "sb_mvp", "rank": 1,
                                       "slot": "", "player_id": best[1], "team_id": team_id,
                                       "line": line}])
    post(conn, day.isoformat(), meta.season, team_id,
         f"{r.first_name} {r.last_name} is the Super Bowl MVP",
         f"{r.position} {r.first_name} {r.last_name}: {line or 'the game of his life'}.")
