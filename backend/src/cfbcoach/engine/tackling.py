"""Tackling, level by level, so explosive plays come out of broken tackles rather than a dice
roll for "a big play".

A ball carrier meets the defense in up to three levels: the line and blitzers at the point of
attack, the second level (linebackers, a nickel back, a safety rolled down) and the deep
defenders. At each level one defender (drawn from the call's level list, where linebackers are
listed twice: they make more tackles) tries to bring him down. The carrier breaks the tackle with
a chance set by his elusiveness and power against the tackler's tackling; a broken tackle carries
him on to the next level. Beat the last level and it's a footrace: his speed against the
pursuit's, for a long gain or a touchdown. A carrier who is brought down falls forward a little,
more if his power beats the tackler's hit.

Every tackler is a defender who could plausibly be there: the level he plays at, on this call.
"""

import math
from collections.abc import Sequence
from random import Random
from types import SimpleNamespace

from cfbcoach.engine.lineup import Man
from cfbcoach.engine.matchup import edge


def evasion(carrier: Man) -> float:
    """What a carrier breaks tackles with: the better of elusiveness and power counts more."""
    e, p = carrier.elusive, carrier.power
    return 0.65 * max(e, p) + 0.35 * min(e, p)


def run_down(rng: Random, t: SimpleNamespace, carrier: Man, defense: Sequence[Man],
             levels: tuple[Sequence[int], Sequence[int], Sequence[int]], level: int, yards: float,
             room: float, first: Man | None = None,
             chain: SimpleNamespace | None = None) -> tuple[float, Man | None, Man | None, int]:
    """Tackle ``carrier``, who has gained ``yards`` when he meets ``level`` (0-2) with ``room``
    yards to the goal line. ``first`` is a defender already on him (the receiver's man).
    ``chain`` holds the break, gap, fall and open-field numbers (``t``'s, the tackle section's,
    for runs; a catch has its own).

    Returns (yards, tackler, assisting tackler, tackles broken); the tackler is None when he
    scored."""
    rnd = rng.random
    c = chain or t
    brk = c.break_
    gap = c.gap
    fall = c.fall
    ev = evasion(carrier)
    broken = 0
    while level < 3:
        if yards >= room:
            return room, None, None, broken
        if first is not None:
            tackler, first = first, None
        else:
            pool = levels[level]
            tackler = defense[pool[int(rnd() * len(pool))]]
        x = brk.base + brk.per_10 * edge(ev, tackler.tackling) + brk.level[level]
        if rnd() < 1.0 / (1.0 + math.exp(-x)):
            broken += 1
            yards += gap.mean[level] + gap.spread[level] * (2.0 * rnd() - 1.0)
            level += 1
            continue
        yards += max(0.0, fall.mean + fall.spread * (2.0 * rnd() - 1.0)
                     + fall.per_10 * edge(carrier.power, tackler.hit))
        if yards >= room:
            return room, None, None, broken
        assist = None
        if rnd() < t.assist:
            pool = levels[min(level + 1, 2)] if level < 2 else levels[2]
            other = defense[pool[int(rnd() * len(pool))]]
            if other is not tackler:
                assist = other
        return yards, tackler, assist, broken
    # through the last level: a footrace with the deep pursuit
    if yards >= room:
        return room, None, None, broken
    pool = levels[2]
    chaser = defense[pool[int(rnd() * len(pool))]]
    of = c.open_field
    caught = of.caught
    x = math.log(caught / (1.0 - caught)) + of.per_10 * edge(carrier.speed, chaser.pursuit)
    if rnd() < 1.0 / (1.0 + math.exp(-x)):
        yards += max(2.0, of.extra + of.spread * (2.0 * rnd() - 1.0))
        if yards < room:
            return yards, chaser, None, broken
    return room, None, None, broken


def fumbles(rng: Random, t: SimpleNamespace, carrier: Man, tackler: Man | None,
            rate: float | None = None) -> bool:
    """Whether the carrier puts it on the ground as he's tackled: more often with weak ball
    security and against a big hitter."""
    if tackler is None:
        rng.random()  # keep the stream's place whether or not he was tackled
        return False
    f = t.fumble
    base = f.rate if rate is None else rate
    p = base * math.exp(f.security_per_10 * edge(carrier.security, 75.0)
                        + f.hit_per_10 * edge(tackler.hit, 75.0))
    return rng.random() < p


def recovery(rng: Random, t: SimpleNamespace, offense: Sequence[Man], defense: Sequence[Man],
             carrier: Man, near: Sequence[int]) -> tuple[bool, Man]:
    """Who falls on a loose ball: the defense with chance ``recover``, a defender near the ball
    (from ``near``, the level where it came out); else the carrier or a lineman nearby."""
    if rng.random() < t.recover:
        return True, defense[near[int(rng.random() * len(near))]]
    others = [carrier, carrier, offense[2], offense[3], offense[4]]
    return False, others[int(rng.random() * len(others))]
