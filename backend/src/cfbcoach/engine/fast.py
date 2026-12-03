"""The score model for FCS against FCS (and M3's safety valve for games nobody watches): a final
score from two ratings, with real football's scoring shapes and no snaps.

Each team gets about a dozen possessions, spread over the quarters. A possession ends in a
touchdown (with its try: a kick, now and then a 2-point try), a field goal, a safety for the
other side, or nothing, with chances that move with the rating difference and the home edge
(data/config/football/fast.yaml). A tie goes to overtime as the rules have it: possessions in
turn, 2-point tries required from the 2nd period, alternating 2-point plays from the 3rd, until
one side is ahead.
"""

import math
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from random import Random

from pydantic import Field

from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import derive_random, randint
from cfbcoach.defs.common import DefModel
from cfbcoach.defs.loader import load_yaml


class OvertimeOdds(DefModel):
    td: float = Field(ge=0, le=1)
    fg: float = Field(ge=0, le=1)
    two: float = Field(ge=0, le=1)


class FastDef(DefModel):
    possessions: int = Field(ge=4, le=24)
    spread: int = Field(ge=0, le=4)
    td: float = Field(gt=0, lt=1)
    fg: float = Field(gt=0, lt=1)
    safety: float = Field(ge=0, lt=1)
    per_10: float
    home: float
    xp: float = Field(ge=0, le=1)
    two_point_try: float = Field(ge=0, le=1)
    two_point: float = Field(ge=0, le=1)
    overtime: OvertimeOdds


@dataclass(frozen=True)
class FastResult:
    home_key: str
    away_key: str
    home: int  # final scores
    away: int
    overtimes: int
    periods: tuple[tuple[int, ...], tuple[int, ...]]  # (home, away): Q1..Q4, then one per OT

    @property
    def winner(self) -> str:
        return "home" if self.home > self.away else "away"


def load_fast() -> FastDef:
    return _load(config_dir())


@cache
def _load(root: Path) -> FastDef:
    return load_yaml(root / "football" / "fast.yaml", FastDef)


def _logit(p: float) -> float:
    return math.log(p / (1.0 - p))


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def play_fast(home_key: str, away_key: str, *, home_rating: float, away_rating: float,
              key: str, seed: int, neutral: bool = False) -> FastResult:
    """A final score for the game ``key`` between ``home_key`` and ``away_key``, rated
    ``home_rating`` and ``away_rating`` (the team-rating scale: an FCS team's ``fcs_rating``).
    Deterministic from ``seed`` and ``key``."""
    d = load_fast()
    rng = derive_random(seed, "game", key, "fast")
    edge = 0.0 if neutral else d.home
    diff = (home_rating - away_rating + edge) / 10.0 * d.per_10
    periods: list[list[int]] = [[0, 0, 0, 0], [0, 0, 0, 0]]
    for side, sign in ((0, 1.0), (1, -1.0)):
        td = _sigmoid(_logit(d.td) + sign * diff)
        fg = d.fg * (1.0 - td) / (1.0 - d.td)  # field goals come from drives that stall late
        n = d.possessions + randint(rng, -d.spread, d.spread)
        for i in range(n):
            quarter = min(3, i * 4 // n)
            u = rng.random()
            if u < td:
                periods[side][quarter] += 6 + _try(rng, d)
            elif u < td + fg:
                periods[side][quarter] += 3
            elif u < td + fg + d.safety:
                periods[1 - side][quarter] += 2
    score = [sum(periods[0]), sum(periods[1])]
    overtimes = 0
    while score[0] == score[1]:
        overtimes += 1
        periods[0].append(0)
        periods[1].append(0)
        for side, sign in ((0, 1.0), (1, -1.0)):
            points = _overtime(rng, d, overtimes, sign * diff)
            periods[side][-1] += points
            score[side] += points
    return FastResult(home_key, away_key, score[0], score[1], overtimes,
                      (tuple(periods[0]), tuple(periods[1])))


def _try(rng: Random, d: FastDef) -> int:
    if rng.random() < d.two_point_try:
        return 2 if rng.random() < d.two_point else 0
    return 1 if rng.random() < d.xp else 0


def _overtime(rng: Random, d: FastDef, period: int, edge: float) -> int:
    """One side's overtime possession (or 2-point play, from the 3rd period)."""
    o = d.overtime
    if period >= 3:
        return 2 if rng.random() < _sigmoid(_logit(o.two) + edge) else 0
    td = _sigmoid(_logit(o.td) + edge)
    u = rng.random()
    if u < td:
        if period >= 2:
            return 6 + (2 if rng.random() < o.two else 0)
        return 6 + _try(rng, d)
    if u < td + o.fg * (1.0 - td):
        return 3
    return 0
