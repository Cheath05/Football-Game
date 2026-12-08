"""How a prospect weighs a program (recruiting.yaml's ``interest`` and ``decision``): pure
functions, no database.

Ten factors, each 0-1: the program's prestige against what a prospect of his rank expects; how
close it is (miles, or his region); its pipeline in his state; the playing time he'd see; its head
coach and his position coach; its winning; its conference; its facilities and NIL (placeholders
until M8); and his fit in its scheme. His **appeal** for the program is their average weighted by
what matters to him: every factor counts ``base``, the 3-4 that matter most count more.

**Interest** (0-100) is the relationship: it grows with the program's effort (calls, texts, coach
visits, visits) times his appeal and the staff's skill, slows as it nears the top, and fades
without effort. He decides among his offers by a blend of interest and appeal (``value``).
"""

import math
from collections.abc import Mapping, Sequence

from cfbcoach.defs.recruiting import FACTORS, DecisionDef, InterestDef, WhatMatters
from cfbcoach.recruiting.prospects import along

EARTH_MILES = 3958.8


def miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """The great-circle distance."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return EARTH_MILES * 2 * math.asin(math.sqrt(min(1.0, h)))


def _unit(value: float, low: float, high: float) -> float:
    return max(0.0, min(1.0, (value - low) / (high - low))) if high > low else 0.5


def prestige_factor(cfg: InterestDef, prestige: float, national_rank: int) -> float:
    """One half when the program's prestige is what a prospect of his rank expects."""
    expected = along(cfg.expected_prestige, national_rank)
    return 1.0 / (1.0 + math.exp(-(prestige - expected) / cfg.prestige_scale))


def proximity_factor(cfg: InterestDef, distance: float, same_region: bool) -> float:
    """Closer is better: exp(-miles / home_miles); a campus in his region at least the floor."""
    near = math.exp(-distance / cfg.home_miles)
    return max(near, cfg.region_floor) if same_region else near


def pipeline_factor(cfg: InterestDef, from_his_state: int) -> float:
    return min(1.0, from_his_state / cfg.pipeline_full)


def playing_time_factor(cfg: InterestDef, overall: int, starters: int,
                        returning: Sequence[int], class_overalls: Sequence[int]) -> float:
    """1 while he'd be among the position's starters next season (his overall projected a year
    on, against the returning players; the class so far counts when better than him), less for
    every player more ahead of him. ``returning`` sorted, lowest first."""
    projected = overall + cfg.playing_time.projection
    ahead = len(returning) - _count_below(returning, projected)
    ahead += sum(1 for o in class_overalls if o > overall)
    if ahead < starters:
        return 1.0
    return float(cfg.playing_time.decay ** (ahead - starters + 1))


def _count_below(values: Sequence[int], x: float) -> int:
    """How many of the sorted ``values`` are below ``x``."""
    lo, hi = 0, len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if values[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def coaches_factor(cfg: InterestDef, head_coach: float, position_coach: float) -> float:
    """The head coach's ratings (mean) and the position coach's development, each scaled."""
    c = cfg.coaches
    return (c.head_share * _unit(head_coach, c.low, c.high)
            + (1 - c.head_share) * _unit(position_coach, c.low, c.high))


def winning_factor(cfg: InterestDef, last_pct: float | None, wins: int, games: int) -> float:
    """Last season's win percentage (as ``last_season_games`` games) and this season's games."""
    w = cfg.winning
    last = w.default if last_pct is None else last_pct
    return (last * w.last_season_games + wins) / (w.last_season_games + games)


def conference_factor(cfg: InterestDef, average_prestige: float) -> float:
    return _unit(average_prestige, cfg.conference.low, cfg.conference.high)


def facilities_factor(cfg: InterestDef, capacity: int | None, prestige: float,
                      level: float | None = None) -> float:
    """The program's facilities (M8: their mean level, 1-10); without them, the stadium's size
    and the program's prestige."""
    if level is not None:
        return _unit(level, 1.0, 10.0)
    f = cfg.facilities
    size = _unit(float(capacity or f.capacity[0]), *map(float, f.capacity))
    return f.prestige_share * prestige / 100 + (1 - f.prestige_share) * size


def nil_factor(cfg: InterestDef, tier: str, prestige: float,
               collective: float | None = None) -> float:
    """The NIL collective (M8: its size against the FBS's biggest, 0-1); without one, prestige
    scaled by the conference tier."""
    if collective is not None:
        return max(0.0, min(1.0, collective))
    return cfg.nil.get(tier, cfg.nil["FCS"]) * prestige / 100


def scheme_factor(cfg: InterestDef, fit: int | None) -> float:
    return cfg.scheme_fit_unknown if fit is None else fit / 100


def weights_for(wm: WhatMatters, matters: Sequence[str]) -> tuple[float, ...]:
    """Each factor's weight (FACTORS order): ``base``, and more for what matters to him."""
    boost = {f: wm.boost[i] for i, f in enumerate(matters)}
    return tuple(wm.base + boost.get(f, 0.0) for f in FACTORS)


def appeal(factors: Mapping[str, float], weights: Sequence[float]) -> float:
    """The factors' average (0-1) weighted by what matters to him."""
    total = sum(weights)
    return sum(w * factors[f] for f, w in zip(FACTORS, weights, strict=True)) / total


def grow(cfg: InterestDef, interest: float, points: float, appeal_: float,
         skill: float, weeks: int = 1) -> float:
    """``weeks`` of interest: effort ``points`` (all of them) add more the more appealing the
    program and the better its staff, slowing toward the top; with no effort it fades."""
    if points <= 0:
        return max(0.0, interest - cfg.decay * weeks)
    room = max(0.0, 1.0 - interest / cfg.saturation)
    return min(100.0, interest + points * cfg.gain * (0.5 + appeal_) * skill * room)


def boosted(interest: float, boost: float, appeal_: float) -> float:
    """A one-off boost (an offer, a visit), scaled by appeal."""
    return max(0.0, min(100.0, interest + boost * (0.5 + appeal_)))


def value(d: DecisionDef, interest: float, appeal_: float, committed: bool) -> float:
    """What an offer is worth to him: interest and appeal blended, plus loyalty to his
    commitment."""
    return (d.interest_weight * interest + d.appeal_weight * 100 * appeal_
            + (d.loyalty if committed else 0.0))
