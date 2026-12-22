"""The weekly NFL power rankings: computed, no polls (season.yaml's ``power``).

A simple rating system: each team's average margin (capped a game) plus its opponents' average
rating, worked out again until it settles, blended with the roster's rating while few games are
played, plus a nudge for the winning percentage. Pure and deterministic: ties go by team key.
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from cfbcoach.defs.nfl_season import PowerDef
from cfbcoach.nfl.standings import NflResult


@dataclass(frozen=True)
class PowerRow:
    rank: int
    team: str
    rating: float  # points better than an average team
    wins: int
    losses: int
    ties: int


def power_rankings(overalls: Mapping[str, int | None], results: Sequence[NflResult],
                   cfg: PowerDef) -> list[PowerRow]:
    """Every team, best first, from the results so far."""
    teams = sorted(overalls)
    known = [o for o in overalls.values() if o is not None]
    mean_overall = sum(known) / len(known) if known else 0.0
    margins: dict[str, list[float]] = defaultdict(list)
    opponents: dict[str, list[str]] = defaultdict(list)
    record: dict[str, list[int]] = {t: [0, 0, 0] for t in teams}
    for r in results:
        if r.home not in record or r.away not in record:
            continue
        diff = max(-cfg.margin_cap, min(cfg.margin_cap, r.home_score - r.away_score))
        margins[r.home].append(diff)
        margins[r.away].append(-diff)
        opponents[r.home].append(r.away)
        opponents[r.away].append(r.home)
        for team, pts, opp in ((r.home, r.home_score, r.away_score),
                               (r.away, r.away_score, r.home_score)):
            record[team][0 if pts > opp else 1 if pts < opp else 2] += 1
    avg = {t: (sum(margins[t]) / len(margins[t]) if margins[t] else 0.0) for t in teams}
    rating = dict(avg)
    for _ in range(cfg.iterations):
        nxt = {t: avg[t] + (sum(rating[o] for o in opponents[t]) / len(opponents[t])
                            if opponents[t] else 0.0) for t in teams}
        centre = sum(nxt.values()) / len(nxt) if nxt else 0.0
        rating = {t: v - centre for t, v in nxt.items()}
    out = []
    for t in teams:
        games = len(margins[t])
        prior = ((overalls[t] or mean_overall) - mean_overall) * cfg.points_per_overall
        value = (cfg.prior_games * prior + games * rating[t]) / (cfg.prior_games + games)
        if games:
            w, l_, ti = record[t]
            value += cfg.win_bonus * ((w + 0.5 * ti) / games - 0.5) * 2 * games / (
                games + cfg.prior_games)
        out.append((value, t))
    out.sort(key=lambda vt: (-vt[0], vt[1]))
    return [PowerRow(rank=i, team=t, rating=round(v, 1), wins=record[t][0],
                     losses=record[t][1], ties=record[t][2])
            for i, (v, t) in enumerate(out, start=1)]
