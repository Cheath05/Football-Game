"""Quick results (a Settings option, off by default): a game between two FBS teams from
conferences the user doesn't follow is played on the score model (engine/fast.py, as FCS games
are) instead of the snap engine, so Continue is faster.

The leaders, the Heisman, the awards and the draft read players' game lines, so the game still
gets them: each team's score is split into touchdowns, kicks and safeties, its yards drawn from
its points, and the lines shared across its healthy players by depth-chart spot (best overall
first at each position) as football/quick.yaml has it. Everything is drawn from the game's own
stream (``quick-lines``), so a quick game's result and lines depend only on the seed, its key
and the rosters. No injuries come out of a quick game.

"Followed" conferences: the user's own, plus those he picks in Settings. His own games, the CFP
and any game with an FCS team always use the full engine. With the setting off nothing here runs.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache
from random import Random
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.sim import Played, Simulator
from cfbcoach.career.teams import TeamRow, Teams
from cfbcoach.core.rng import chance, derive_random, normal, pick_weighted, uniform
from cfbcoach.defs.quick import QuickDef, Shares, load_quick
from cfbcoach.engine.report import passer_rating
from cfbcoach.persistence.schema import player

QUICK_KINDS = ("regular", "title", "bowl")  # never the CFP


@dataclass(frozen=True)
class Man:
    id: int
    name: str
    pos: str
    jersey: int

    def ref(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "pos": self.pos, "jersey": self.jersey}


Roster = Mapping[str, Sequence[Man]]  # position -> healthy players, best first


def followed(meta: CareerMeta, teams: Teams) -> frozenset[str]:
    """The conferences the user follows: his own and those picked in Settings."""
    return frozenset({teams.by_key[meta.team].conference, *meta.settings.followed})


def is_quick(meta: CareerMeta, teams: Teams, row: Any, follow: frozenset[str]) -> bool:
    """Whether the game ``row`` gets a quick result."""
    if not meta.settings.quick_results or row.kind not in QUICK_KINDS:
        return False
    home, away = teams.by_id[row.home_id], teams.by_id[row.away_id]
    if home.level != "FBS" or away.level != "FBS" or meta.team in (home.key, away.key):
        return False
    return home.conference not in follow and away.conference not in follow


def rosters(conn: Connection, team_ids: Iterable[int], out: frozenset[int]) -> dict[int, Roster]:
    """The teams' healthy players by position, best overall first."""
    ids = sorted(set(team_ids))
    by_team: dict[int, dict[str, list[Man]]] = {t: {} for t in ids}
    if not ids:
        return {}
    for r in conn.execute(select(player.c.id, player.c.first_name, player.c.last_name,
                                 player.c.position, player.c.jersey, player.c.team_id)
                          .where(player.c.team_id.in_(ids), player.c.status == "active")
                          .order_by(player.c.team_id, player.c.position, player.c.overall.desc(),
                                    player.c.id)):
        if int(r.id) in out:
            continue
        by_team[int(r.team_id)].setdefault(r.position, []).append(
            Man(int(r.id), f"{r.first_name} {r.last_name}", r.position, int(r.jersey or 0)))
    return {t: dict(v) for t, v in by_team.items()}


def play_quick(sim: Simulator, meta: CareerMeta, row: Any, home: TeamRow, away: TeamRow,
               squads: Mapping[int, Roster]) -> Played:
    """The game on the score model, with its box score and player lines made up."""
    played = sim.play_fast(home.key, away.key, home_rating=float(home.overall or 50),
                           away_rating=float(away.overall or 50), key=row.key, seed=meta.seed,
                           neutral=bool(row.neutral))
    stats, lines = make_lines(meta.seed, row.key, (played.home, played.away),
                              (squads.get(home.id, {}), squads.get(away.id, {})))
    return replace(played, team_stats=stats, players=lines)


# --- The lines ----------------------------------------------------------------------------------


@cache
def scoring(points: int) -> tuple[int, int, int, int, int]:
    """A score as (touchdowns, kicked extra points, two-point tries made, field goals, safeties):
    the most likely-looking way to reach it (the score model never gives 1)."""
    best: tuple[float, tuple[int, int, int, int, int]] | None = None
    for td in range(points // 6 + 1):
        for xp in range(td + 1):
            for two in range(min(2, td - xp) + 1):
                for safety in range(3):
                    rest = points - 6 * td - xp - 2 * two - 2 * safety
                    if rest < 0 or rest % 3:
                        continue
                    fg = rest // 3
                    cost = (2.0 * (td - xp - two) + 1.0 * two + 4.0 * safety
                            + max(0, fg - 4) * 1.5 + max(0, fg - td) * 0.25)
                    if best is None or cost < best[0]:
                        best = (cost, (td, xp, two, fg, safety))
    return best[1] if best is not None else (0, 0, 0, 0, 0)  # 1 point: no football score


def _spots(roster: Roster, shares: Shares) -> list[tuple[Man, float]]:
    """Depth-chart spots ("RB2") that the team has, with their shares."""
    out: list[tuple[Man, float]] = []
    for spot, share in shares.items():
        pos, n = spot.rstrip("0123456789"), int(spot[len(spot.rstrip("0123456789")):] or 1)
        group = roster.get(pos, ())
        if len(group) >= n and share > 0:
            out.append((group[n - 1], share))
    return out


def _split(rng: Random, total: int, spots: Sequence[tuple[Man, float]]) -> dict[int, int]:
    """``total`` units (carries, catches...) shared out one at a time by weight."""
    out: dict[int, int] = {}
    if not spots:
        return out
    men, weights = [m for m, _ in spots], [w for _, w in spots]
    for _ in range(max(0, total)):
        m = pick_weighted(rng, men, weights)
        out[m.id] = out.get(m.id, 0) + 1
    return out


def _yards(rng: Random, total: int, counts: Mapping[int, int]) -> dict[int, int]:
    """``total`` yards shared in proportion to ``counts``, with some noise; sums to ``total``."""
    ids = sorted(counts)
    if not ids:
        return {}
    raw = [counts[i] * max(0.2, 1.0 + 0.35 * normal(rng)) for i in ids]
    scale = total / sum(raw) if sum(raw) else 0.0
    out = {i: int(round(r * scale)) for i, r in zip(ids, raw, strict=True)}
    top = max(ids, key=lambda i: (out[i], -i))
    out[top] += total - sum(out.values())
    return out


def _long(rng: Random, yards: int, count: int) -> int:
    if count <= 0 or yards <= 0:
        return 0
    if count == 1:
        return yards
    return max(1, min(yards, round(yards / count * uniform(rng, 1.6, 3.2))))


def _count(rng: Random, n: int, p: float) -> int:
    return sum(1 for _ in range(max(0, n)) if chance(rng, p))


def _offense(q: QuickDef, rng: Random, points: int) -> dict[str, int]:
    td, xp, two, fg, _ = scoring(points)
    total = max(80, round(q.yards_base + q.yards_per_point * points + q.yards_sd * normal(rng)))
    share = min(0.82, max(0.28, q.pass_share + q.pass_share_sd * normal(rng)))
    pass_yds = round(total * share)
    rush_yds = total - pass_yds
    pass_td = _count(rng, td, q.pass_td_share)
    ypa = min(11.5, max(4.5, q.yards_per_attempt + q.yards_per_attempt_sd * normal(rng)))
    att = max(8, round(pass_yds / ypa))
    comp_rate = min(0.82, max(0.4, q.completion + q.completion_sd * normal(rng)))
    comp = max(pass_td, min(att, round(att * comp_rate)))
    ints = _count(rng, att, q.int_per_attempt)
    sacked = _count(rng, att, q.sack_per_attempt)
    ypc = min(7.5, max(2.5, q.yards_per_carry + q.yards_per_carry_sd * normal(rng)))
    car = max(15, round(rush_yds / ypc))
    fum = _count(rng, 4, q.fumbles_lost / 4)
    misses = _count(rng, fg, q.fg_miss) + (1 if fg == 0 and chance(rng, q.fg_miss) else 0)
    punts = max(0, q.possessions - td - fg - misses - ints - fum + round(normal(rng)))
    failed_twos = _count(rng, td - xp - two, 0.3)  # the other missed tries were kicks
    return {"td": td, "xp": xp, "two": two, "two_att": two + failed_twos, "fg": fg,
            "fga": fg + misses, "pass_yds": pass_yds, "rush_yds": rush_yds,
            "pass_td": pass_td, "rush_td": td - pass_td, "att": att, "comp": comp, "int": ints,
            "sacked": sacked, "car": car, "fum": fum, "punts": punts}


def _team_lines(q: QuickDef, rng: Random, roster: Roster, o: Mapping[str, int],
                foe: Mapping[str, int]) -> dict[str, list[dict[str, Any]]]:
    """A team's lines: its offense ``o`` and its defense against the other side's ``foe``."""
    lines: dict[str, list[dict[str, Any]]] = {g: [] for g in (
        "passing", "rushing", "receiving", "defense", "kicking", "punting", "returns")}
    qbs = roster.get("QB", ())
    if qbs and o["att"]:
        qb = qbs[0]
        lines["passing"].append({**qb.ref(), "comp": o["comp"], "att": o["att"],
                                 "yds": o["pass_yds"], "td": o["pass_td"], "int": o["int"],
                                 "sacked": o["sacked"],
                                 "long": _long(rng, o["pass_yds"], o["comp"]),
                                 "rating": passer_rating(o["comp"], o["att"], o["pass_yds"],
                                                         o["pass_td"], o["int"])})
    # Rushing: carries and yards by spot, touchdowns one by one.
    carriers = _spots(roster, q.carries)
    carries = _split(rng, o["car"], carriers)
    rush_yds = _yards(rng, o["rush_yds"], carries)
    rush_td = _split(rng, o["rush_td"], [(m, w) for m, w in carriers if m.id in carries])
    fumbled = _split(rng, o["fum"], [(m, w) for m, w in carriers if m.id in carries])
    for m, _ in carriers:
        if m.id in carries:
            lines["rushing"].append({**m.ref(), "car": carries[m.id], "yds": rush_yds[m.id],
                                     "td": rush_td.get(m.id, 0),
                                     "long": _long(rng, rush_yds[m.id], carries[m.id]),
                                     "fum_lost": fumbled.get(m.id, 0)})
    # Receiving: catches, targets and yards by spot.
    catchers = _spots(roster, q.targets)
    catches = _split(rng, o["comp"], catchers)
    incomplete = _split(rng, max(0, o["att"] - o["comp"]), catchers)
    rec_yds = _yards(rng, o["pass_yds"], catches)
    rec_td = _split(rng, o["pass_td"], [(m, w) for m, w in catchers if m.id in catches])
    for m, _ in catchers:
        if m.id in catches or m.id in incomplete:
            n = catches.get(m.id, 0)
            yds = rec_yds.get(m.id, 0)
            lines["receiving"].append({**m.ref(), "rec": n, "tgt": n + incomplete.get(m.id, 0),
                                       "yds": yds, "td": rec_td.get(m.id, 0),
                                       "long": _long(rng, yds, n)})
    # Defense, against the other side's offense.
    plays = foe["car"] + foe["comp"] + foe["sacked"]
    tackles = _split(rng, round(plays * q.tackles_per_play), _spots(roster, q.tackles))
    sacks = _split(rng, foe["sacked"], _spots(roster, q.sacks))
    tfl = _split(rng, max(foe["sacked"], round(q.tfl_per_game + normal(rng))),
                 _spots(roster, q.tfl))
    picks = _split(rng, foe["int"], _spots(roster, q.interceptions))
    breakups = _split(rng, round(max(0, foe["att"] - foe["comp"] - foe["int"]) * q.pd_share),
                      _spots(roster, q.breakups))
    forced = _split(rng, foe["fum"], _spots(roster, q.tackles))
    defenders = {m.id: m for m, _ in (_spots(roster, q.tackles) + _spots(roster, q.sacks)
                                      + _spots(roster, q.interceptions)
                                      + _spots(roster, q.breakups))}
    for pid in sorted(defenders):
        tkl = tackles.get(pid, 0) + sacks.get(pid, 0)
        row = {"tkl": tkl, "sacks": sacks.get(pid, 0), "tfl": max(tfl.get(pid, 0),
                                                                   sacks.get(pid, 0)),
               "int": picks.get(pid, 0), "pd": breakups.get(pid, 0) + picks.get(pid, 0),
               "ff": forced.get(pid, 0), "fr": 0, "td": 0}
        if any(row.values()):
            solo = round(tkl * uniform(rng, 0.5, 0.75))
            lines["defense"].append({**defenders[pid].ref(), "tkl": tkl, "solo": solo,
                                     "ast": tkl - solo, **{k: v for k, v in row.items()
                                                           if k != "tkl"}})
    kickers = roster.get("K", ())
    if kickers and (o["fga"] or o["xp"] or o["td"]):
        xpa = o["td"] - o["two_att"]
        lines["kicking"].append({**kickers[0].ref(), "fgm": o["fg"], "fga": o["fga"],
                                 "long": (randlong(rng) if o["fg"] else 0), "xpm": o["xp"],
                                 "xpa": xpa, "pts": 3 * o["fg"] + o["xp"]})
    punters = roster.get("P", ())
    if punters and o["punts"]:
        yds = max(o["punts"] * 25, round(o["punts"] * (q.punt_avg + 3 * normal(rng))))
        lines["punting"].append({**punters[0].ref(), "punts": o["punts"], "yds": yds,
                                 "long": _long(rng, yds, o["punts"]),
                                 "in20": _count(rng, o["punts"], q.in20_share), "tb": 0})
    kr = _count(rng, foe["td"] + foe["fg"] + 1, q.kick_return_share)
    pr = _count(rng, foe["punts"], q.punt_return_share)
    kick_man = _first(roster, q.returners.kick)
    punt_man = _first(roster, q.returners.punt)
    returns: dict[int, dict[str, Any]] = {}
    if kick_man is not None and kr:
        yds = max(0, round(kr * (q.kick_return_avg + 4 * normal(rng))))
        returns[kick_man.id] = {**kick_man.ref(), "kr": kr, "kr_yds": yds, "pr": 0, "pr_yds": 0,
                                "long": _long(rng, yds, kr), "td": 0}
    if punt_man is not None and pr:
        yds = max(0, round(pr * (q.punt_return_avg + 3 * normal(rng))))
        line = returns.setdefault(punt_man.id, {**punt_man.ref(), "kr": 0, "kr_yds": 0, "pr": 0,
                                                "pr_yds": 0, "long": 0, "td": 0})
        line["pr"], line["pr_yds"] = pr, yds
        line["long"] = max(line["long"], _long(rng, yds, pr))
    lines["returns"] = list(returns.values())
    return lines


def randlong(rng: Random) -> int:
    """A field goal's longest make."""
    return int(round(uniform(rng, 24, 52)))


def _first(roster: Roster, spots: Sequence[str]) -> Man | None:
    for m, _ in _spots(roster, dict.fromkeys(spots, 1.0)):
        return m
    return None


def _team_stats(o: Mapping[str, int], lines: Mapping[str, list[dict[str, Any]]],
                rng: Random) -> dict[str, Any]:
    plays = o["car"] + o["att"] + o["sacked"]
    total = o["pass_yds"] + o["rush_yds"]
    returns = lines["returns"]
    fd_pass = round(o["comp"] * 0.55)
    fd_rush = round(o["car"] * 0.25)
    third_att = max(8, round(plays / 5.5))
    rz = o["td"] + o["fg"] + _count(rng, 2, 0.3)
    return {
        "first_downs": fd_pass + fd_rush + 1, "first_downs_rush": fd_rush,
        "first_downs_pass": fd_pass, "first_downs_penalty": 1, "plays": plays,
        "total_yards": total, "yards_per_play": round(total / plays, 1) if plays else 0.0,
        "rush_att": o["car"], "rush_yds": o["rush_yds"], "rush_td": o["rush_td"],
        "pass_comp": o["comp"], "pass_att": o["att"], "pass_yds": o["pass_yds"],
        "pass_td": o["pass_td"], "pass_int": o["int"], "sacked": o["sacked"],
        "sacked_yds": o["sacked"] * 7, "third_conv": round(third_att * 0.39),
        "third_att": third_att, "fourth_conv": _count(rng, 2, 0.5), "fourth_att": 2,
        "red_zone_att": rz, "red_zone_td": min(rz, o["td"]), "penalties": 6,
        "penalty_yds": 52, "fumbles": o["fum"], "fumbles_lost": o["fum"],
        "turnovers": o["int"] + o["fum"], "punts": o["punts"],
        "punt_yds": sum(p["yds"] for p in lines["punting"]),
        "kick_returns": sum(r["kr"] for r in returns),
        "kick_return_yds": sum(r["kr_yds"] for r in returns),
        "punt_returns": sum(r["pr"] for r in returns),
        "punt_return_yds": sum(r["pr_yds"] for r in returns),
        "fg_made": o["fg"], "fg_att": o["fga"], "xp_made": o["xp"],
        "xp_att": o["td"] - o["two_att"], "two_made": o["two"],
        "two_att": o["two_att"], "possession_seconds": 1800,
    }


def make_lines(seed: int, key: str, score: tuple[int, int], squads: tuple[Roster, Roster]
               ) -> tuple[tuple[dict[str, Any], dict[str, Any]],
                          tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]]:
    """Both teams' box scores and player lines for a quick game that ended ``score``."""
    q = load_quick()
    offense = [_offense(q, derive_random(seed, "quick-lines", key, side, "offense"), pts)
               for side, pts in zip(("home", "away"), score, strict=True)]
    lines = []
    stats = []
    for i, side in enumerate(("home", "away")):
        rng = derive_random(seed, "quick-lines", key, side, "lines")
        team = _team_lines(q, rng, squads[i], offense[i], offense[1 - i])
        lines.append(team)
        stats.append(_team_stats(offense[i], team, rng))
    # Possession time: the side that ran more plays had the ball longer.
    plays = [stats[0]["plays"], stats[1]["plays"]]
    home_share = plays[0] / sum(plays) if sum(plays) else 0.5
    stats[0]["possession_seconds"] = int(math.floor(3600 * home_share))
    stats[1]["possession_seconds"] = 3600 - stats[0]["possession_seconds"]
    return (stats[0], stats[1]), (lines[0], lines[1])
