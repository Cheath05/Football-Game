"""Tackling, level by level, so explosive plays come out of the defense failing to get him
down rather than a dice roll for "a big play".

A ball carrier meets the defense in up to three levels: the line and blitzers at the point of
attack, the second level (linebackers, a nickel back, a safety rolled down) and the deep
defenders. At each level one defender (drawn from the call's level list, where linebackers are
listed twice: they make more tackles) comes to bring him down.

- **Reaching him.** First the defender has to get there with a clean shot: his pursuit against
  the carrier's speed. A carrier who gets by a man without being touched (the crease, the
  angle taken too flat) is past that level with no missed tackle.
- **The tackle.** A defender who gets there brings him down unless the carrier breaks it, with a
  chance set by his elusiveness and power against the tackler's tackling (about 1 in 8 tries in
  all). A broken tackle carries him on to the next level, and a carrier who has just broken one
  has lost a step to the next man (``after``), so breaks don't come in clusters.
- **The open field.** Beat the last level and it's a footrace: his speed against the pursuit's,
  for a long gain or a touchdown.

A carrier who is brought down falls forward a little, more if his power beats the tackler's hit.

Every tackler is a defender who could plausibly be there: the level he plays at, on this call.
The encounters are logged (``log``) for the choreographer: where each came, who, and how it went.
"""

import math
from collections.abc import Sequence
from random import Random
from types import SimpleNamespace

from cfbcoach.engine.lineup import Man
from cfbcoach.engine.matchup import edge

# How an encounter with a defender went (the log's third field)
TACKLED = 0  # he brought the carrier down (the tackle; an assist is the Result's)
BROKEN = 1  # he got there and missed: a broken tackle
BEATEN = 2  # he never got a clean shot: the carrier got by him untouched
OUTRUN = 3  # the last chaser, outrun to the end zone (or out of the picture)

Encounter = tuple[float, Man, int]  # (yards gained when they met, the defender, how it went)


def evasion(carrier: Man) -> float:
    """What a carrier breaks tackles with: the better of elusiveness and power counts more."""
    e, p = carrier.elusive, carrier.power
    return 0.65 * max(e, p) + 0.35 * min(e, p)


def run_down(rng: Random, t: SimpleNamespace, carrier: Man, defense: Sequence[Man],
             levels: tuple[Sequence[int], Sequence[int], Sequence[int]], level: int, yards: float,
             room: float, first: Man | None = None,
             chain: SimpleNamespace | None = None,
             log: list[Encounter] | None = None) -> tuple[float, Man | None, Man | None, int]:
    """Tackle ``carrier``, who has gained ``yards`` when he meets ``level`` (0-2) with ``room``
    yards to the goal line. ``first`` is a defender already on him (the receiver's man: he gets
    there). ``chain`` holds the reach, break, gap, fall and open-field numbers (``t``'s, the
    tackle section's, for runs; a catch has its own). ``log``, if given, gets each encounter.

    Returns (yards, tackler, assisting tackler, tackles broken); the tackler is None when he
    scored."""
    rnd = rng.random
    c = chain or t
    brk = c.break_
    reach = c.reach
    gap = c.gap
    fall = c.fall
    ev = evasion(carrier)
    broken = 0
    shaken = False  # he has just broken a tackle: the next man has a step on him
    while level < 3:
        if yards >= room:
            return room, None, None, broken
        if first is not None:
            tackler, first = first, None
            there = True
        else:
            pool = levels[level]
            tackler = defense[pool[int(rnd() * len(pool))]]
            x = reach.level[level] + reach.per_10 * edge(tackler.pursuit, carrier.speed)
            if shaken:
                x += reach.after
            there = rnd() < 1.0 / (1.0 + math.exp(-x))
        if not there:
            if log is not None:
                log.append((yards, tackler, BEATEN))
            yards += gap.mean[level] + gap.spread[level] * (2.0 * rnd() - 1.0)
            level += 1
            shaken = False
            continue
        x = brk.base + brk.per_10 * edge(ev, tackler.tackling) + brk.level[level]
        if shaken:
            x += brk.after
        if rnd() < 1.0 / (1.0 + math.exp(-x)):
            broken += 1
            if log is not None:
                log.append((yards, tackler, BROKEN))
            yards += gap.mean[level] + gap.spread[level] * (2.0 * rnd() - 1.0)
            level += 1
            shaken = True
            continue
        if log is not None:
            log.append((yards, tackler, TACKLED))
        yards += max(0.0, fall.mean + fall.spread * (2.0 * rnd() - 1.0)
                     + fall.per_10 * edge(carrier.power, tackler.hit))
        if yards >= room:
            if log is not None:
                log[-1] = (log[-1][0], tackler, OUTRUN)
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
            if log is not None:
                log.append((yards, chaser, TACKLED))
            return yards, chaser, None, broken
    if log is not None:
        log.append((room, chaser, OUTRUN))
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
