# Adapted from footsim backend/src/footsim/core/rng.py @124b08b
# derive_seed is footsim's; the streams and the helpers are new (random.Random, not numpy).
"""Deterministic random streams.

Every subsystem derives its own stream from the career's seed plus parts that name what is
being decided, keyed by content, never by row ids:
``derive_random(seed, "game", "2026-W05-michigan@ohio-state")``. Row ids depend on the order
rows were inserted, so keying by them would let one change shift unrelated results. Keyed by
content, results never depend on the order things are processed in, and adding a subsystem
(or a draw inside one) never shifts another's results.

Draw only through the helpers here. Python promises that ``Random.random()`` gives the same
sequence for the same seed in every version, but not ``gauss``, ``choices``, ``randint``,
``shuffle`` and the rest, which have changed before. The helpers use nothing but ``random()``,
so golden values survive Python upgrades. Each one draws a fixed number of values (``normal``
two, the others one), so how far a stream has got never depends on the values drawn.
"""

import bisect
import hashlib
import itertools
import math
import random
from collections.abc import Sequence


def derive_seed(seed: int, *parts: object) -> int:
    key = "|".join(str(p) for p in parts).encode()
    return int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "little") ^ seed


def derive_random(seed: int, *parts: object) -> random.Random:
    """The stream named by ``parts`` under the career's ``seed``."""
    return random.Random(derive_seed(seed, *parts))


def uniform(rng: random.Random, a: float, b: float) -> float:
    """A float from a up to b (b itself only through rounding, as with Python's own)."""
    return a + (b - a) * rng.random()


def normal(rng: random.Random, mu: float = 0.0, sigma: float = 1.0) -> float:
    """A normal draw (Box-Muller)."""
    u1 = 1.0 - rng.random()  # in (0, 1], so the log is finite
    u2 = rng.random()
    return mu + sigma * math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)


def chance(rng: random.Random, p: float) -> bool:
    """True with probability ``p``. Draws even when p is 0 or 1, to keep the stream's place."""
    return rng.random() < p


def randint(rng: random.Random, a: int, b: int) -> int:
    """An integer from a to b, both included."""
    if b < a:
        raise ValueError(f"empty range: {a} to {b}")
    # min(): over 2**53 values apart, the product can round up to the end of the range
    return min(a + int(rng.random() * (b - a + 1)), b)


def pick_weighted[T](rng: random.Random, items: Sequence[T], weights: Sequence[float]) -> T:
    """One of ``items``, each as likely as its weight. An item weighted 0 is never picked."""
    if len(items) != len(weights):
        raise ValueError(f"{len(items)} items but {len(weights)} weights")
    cumulative = list(itertools.accumulate(weights))
    # A finite total means no weight is infinite or NaN, so min() alone checks the rest; only
    # otherwise is each weight looked at (the same check, made quickly in the usual case).
    if not (cumulative and math.isfinite(cumulative[-1]) and min(weights) >= 0) \
            and not all(math.isfinite(w) and w >= 0 for w in weights):
        raise ValueError("weights must be finite and not negative")
    if not cumulative or not 0 < cumulative[-1] < math.inf:
        raise ValueError("the weights' total must be above 0 and finite")
    total = cumulative[-1]
    last = bisect.bisect_left(cumulative, total)  # the last item weighted above 0
    # bisect_right steps past items weighted 0. min(): with tiny weights the target can round
    # up to the total.
    return items[min(bisect.bisect_right(cumulative, rng.random() * total), last)]
