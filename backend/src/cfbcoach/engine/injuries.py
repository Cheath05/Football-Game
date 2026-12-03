"""In-game injuries (injuries.yaml): now and then a player is hurt badly enough to leave the game.
He comes off, the next man on the depth chart goes in, and the report gives the weeks he'll miss.

One draw per scrimmage snap decides whether anyone is hurt; only then is the player picked, by
what he did on the snap (carrying the ball and tackling are the most dangerous) and his injury
rating (a durable player is hurt less often).
"""

import bisect
import itertools
import math
from collections.abc import Sequence
from random import Random

from cfbcoach.engine.config import Football
from cfbcoach.engine.lineup import Man


class InjuryTable:
    __slots__ = ("exposure", "kinds", "per_10", "rate", "shares", "weeks")

    def __init__(self, fb: Football) -> None:
        d = fb.injuries
        self.rate = d.rate
        self.exposure: dict[str, float] = {str(k): float(v) for k, v in d.exposure.items()}
        self.per_10 = d.per_10
        self.kinds = tuple(k.name for k in d.kinds)
        self.shares = tuple(itertools.accumulate(k.share for k in d.kinds))
        self.weeks = tuple((tuple(w for w, _ in k.weeks),
                            tuple(itertools.accumulate(x for _, x in k.weeks))) for k in d.kinds)


_TABLES: dict[int, tuple[Football, InjuryTable]] = {}


def table(fb: Football) -> InjuryTable:
    got = _TABLES.get(id(fb))
    if got is None or got[0] is not fb:
        got = _TABLES[id(fb)] = (fb, InjuryTable(fb))
    return got[1]


def _pick(cumulative: Sequence[float], u: float) -> int:
    return min(bisect.bisect_right(cumulative, u * cumulative[-1]), len(cumulative) - 1)


def hurt(fb: Football, rng: Random) -> bool:
    """Whether someone is hurt on this snap (one draw, every snap)."""
    return rng.random() < table(fb).rate


def injure(fb: Football, rng: Random, exposed: Sequence[tuple[Man, str]]) -> tuple[Man, str, int]:
    """Who is hurt among ``exposed`` (each with what he did: carrier, tackler, target, rusher,
    blocker or other), the injury, and the weeks he misses."""
    t = table(fb)
    people = [m for m, _ in exposed]
    weights = [t.exposure[role] * math.exp(-t.per_10 * (m.injury - 75.0) / 10.0)
               for m, role in exposed]
    man = people[_pick(tuple(itertools.accumulate(weights)), rng.random())]
    kind = _pick(t.shares, rng.random())
    options, cumulative = t.weeks[kind]
    return man, t.kinds[kind], options[_pick(cumulative, rng.random())]
