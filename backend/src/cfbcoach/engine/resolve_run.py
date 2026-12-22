"""Runs: the box count and the point of attack, the ball carrier's vision, option and RPO reads.

1. **Numbers.** The offense's hats (five linemen, its inline tight ends and fullback, plus one
   when the quarterback carries or an option read takes a defender out of the play) against the
   defense's box (the front's, a safety the coverage rolls down, defensive backs blitzing).
2. **The point of attack.** The play's blockers there (their run blocking; a fullback or a back
   leading uses his lead blocking) against the defenders there (their run stopping). With the
   numbers, the scheme-against-front modifier and the quarterback's alignment this is the run's
   advantage, which decides how often it's stopped at the line and how far it goes before contact.
3. **Vision.** A back with vision avoids stuffs and finds the cutback lane on zone runs.
4. **Tackling** level by level (``tackling.py``), starting with the point-of-attack defenders.

Options read a defender: he crashes on the back or sits on the quarterback, and the quarterback
reads him right with a chance set by his decision-making. A right read wins a hat, a wrong one
loses one. The triple option reads a second defender after a keep, and pitches when he takes the
quarterback. Run-pass options read a conflict defender the same way, and throw when he plays the
run (``resolve_rpo``).
"""

import math
from typing import TYPE_CHECKING

from cfbcoach.core.rng import normal
from cfbcoach.engine.config import QB, RB, RUN
from cfbcoach.engine.coordinator import CLOCK_HURRY, CLOCK_PROTECT
from cfbcoach.engine.lineup import Man
from cfbcoach.engine.matchup import edge
from cfbcoach.engine.state import Result, Snap
from cfbcoach.engine.tackling import TACKLED, Encounter, fumbles, recovery, run_down

if TYPE_CHECKING:  # game.py imports this module
    from cfbcoach.engine.game import Game


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _logit(p: float) -> float:
    return math.log(p / (1.0 - p))


class RunResult(Result):
    """A run's ``Result`` with the carrier's encounters with the defense, in order (where each
    came, who, how it went: ``tackling.py``), for the choreographer. Recording draws nothing."""

    __slots__ = ("encounters",)

    def __init__(self) -> None:
        super().__init__("run")
        self.encounters: list[Encounter] = []


def role_slot(role_slot_map: dict[int, int], roles: tuple[int, ...]) -> int:
    """The slot of the first of ``roles`` on the field, or -1."""
    for role in roles:
        slot = role_slot_map.get(role)
        if slot is not None:
            return slot
    return -1


def _round(y: float) -> int:
    return math.floor(y + 0.5)


def resolve_run(g: "Game", s: Snap, bonus: float = 0.0) -> Result:
    """A designed run (or the run half of a run-pass option, ``bonus`` hats from its read)."""
    fb = g.fb
    t = fb.tuning.run
    tk = fb.tuning.tackle
    rng = g.rng
    rnd = rng.random
    play, call, om, dm = s.play, s.call, s.off_men, s.def_men
    assert play is not None and call is not None and s.formation is not None
    front = call.front
    res = RunResult()
    qb = om[QB]
    carrier = om[play.carrier]
    numbers = 6.0 + s.formation.inline - call.box + bonus
    if play.carrier == QB:
        numbers += t.qb_numbers
    if play.read and play.kind == "run":
        # the option: the read defender crashes on the dive or sits on the quarterback
        o = t.option
        right = _sigmoid(_logit(o.right) + o.per_10 * edge(qb.decide, 75.0))
        crash = rnd() < 0.5
        correct = rnd() < right
        keep = crash if correct else not crash  # a crash on the dive: the quarterback keeps
        if play.carrier == RB:
            carrier = qb if keep else om[RB]
        else:  # the speed option: keep, or pitch when the read defender takes the quarterback
            carrier = om[RB] if (not keep and s.formation.backs > 0) else qb
        numbers += o.win if correct else o.lose
        if carrier is qb and play.carrier == RB:
            numbers += t.qb_numbers
            if play.pitch >= 0:
                # the triple option's pitch phase: the pitch key takes the quarterback or the
                # pitch man, and the quarterback reads him the same way
                crash = rnd() < 0.5
                correct = rnd() < right
                if crash if correct else not crash:
                    carrier = om[play.pitch]
                numbers += o.win if correct else o.lose
    blk = 0.0
    for spot in play.blockers:
        m = om[spot]
        blk += m.lead_block if m.pos in ("FB", "RB") else m.run_block
    blk /= len(play.blockers)
    slots = []
    for group in play.defenders:
        slot = role_slot(front.role_slot, group)
        if slot >= 0 and slot not in slots:
            slots.append(slot)
    if not slots:
        slots = list(call.l1)
    dfn = sum(dm[slot].run_stop for slot in slots) / len(slots)
    n = max(-2.0, min(2.0, numbers - 1.0))
    adv = (t.line_per_10 * edge(blk, dfn) + t.numbers * n
           + fb.scheme_mod[play.scheme][front.index] + fb.family_mod[s.formation.family][2]
           + fb.vs_blitz[RUN][call.extra] + s.home)
    room = float(s.room)
    stuff = t.stuff
    if rnd() < _sigmoid(stuff.base - stuff.per * adv - t.vision_per_10 *
                        edge(carrier.vision, 75.0)):
        yards = -t.stuff_loss * rnd()
        tackler: Man | None = dm[slots[int(rnd() * len(slots))]]
        assist: Man | None = None
        if rnd() < tk.assist and len(slots) > 1:
            other = dm[slots[int(rnd() * len(slots))]]
            assist = other if other is not tackler else None
        broken = 0
        res.tfl = yards <= -0.5
        res.contact = yards
        res.encounters.append((yards, dm[slots[0]] if tackler is None else tackler, TACKLED))
    else:
        gain = t.gain
        ybc = gain.base + gain.per * adv + gain.sd * normal(rng)
        if play.cutback > 0.0:
            c = t.cutback
            if rnd() < play.cutback * c.chance * math.exp(c.per_10 * edge(carrier.vision, 75.0)):
                ybc += c.bonus * rnd()
        res.contact = max(0.0, ybc)
        yards, tackler, assist, broken = run_down(
            rng, tk, carrier, dm, (slots, call.l2, call.l3), 0, max(0.0, ybc), room,
            log=res.encounters)
        if not fb.rules.down_untouched and yards < room:
            # a runner who stumbles to the ground untouched isn't down (the NFL): he gets up
            # and goes on now and then where he'd have been down
            up = t.get_up
            if rnd() < up.rate:
                yards = min(room, yards + up.yards * rnd())
    oob = getattr(t.out_of_bounds, play.scheme, t.out_of_bounds.other)
    finish_run(g, s, res, carrier, yards, tackler, assist, broken, oob, slots)
    return res


def finish_run(g: "Game", s: Snap, res: Result, carrier: Man, yards: float, tackler: Man | None,
               assist: Man | None, broken: int, oob: float, near: list[int]) -> None:
    """A run's end: yards as a whole number, touchdown or safety, a fumble, out of bounds and
    the time it took."""
    fb = g.fb
    rng = g.rng
    res.carrier = carrier
    res.broken = broken
    y = _round(yards)
    if y >= s.room:
        y = s.room
        res.td = True
        tackler = assist = None
    elif s.yardline + y <= 0:
        y = -s.yardline
        res.safety = True
    res.yards = y
    res.tackler, res.assist = tackler, assist
    if not res.td and fumbles(rng, fb.tuning.tackle, carrier, tackler):
        res.fumble = True
        res.forcer = tackler
        lost, who = recovery(rng, fb.tuning.tackle, s.off_men, s.def_men, carrier,
                             near or list(s.call.l2 if s.call else ()))
        res.fumble_lost = lost
        res.recoverer = who
        res.turnover_spot = max(1, min(99, s.yardline + y))
        res.safety = False
    oob = oob * (fb.tuning.clock.hurry_oob if s.hurry == CLOCK_HURRY else
                 fb.tuning.clock.protect_oob if s.hurry == CLOCK_PROTECT else 1.0)
    res.oob = not res.td and not res.fumble and rng.random() < oob
    base, per = fb.tuning.clock.duration.run
    res.duration = base + per * max(0, y)


def resolve_rpo(g: "Game", s: Snap) -> Result:
    """A run-pass option: the quarterback reads the conflict defender and throws when he plays
    the run (a blitzing conflict defender always has), else hands off."""
    from cfbcoach.engine.resolve_pass import resolve_pass

    fb = g.fb
    t = fb.tuning.run.rpo
    rnd = g.rng.random
    play, call = s.play, s.call
    assert play is not None and call is not None
    qb = s.off_men[QB]
    slot = role_slot(call.front.role_slot, play.read)
    rushing = any(slot == r for r, _ in call.rushers)
    commit = rushing or rnd() < t.commit
    right = _sigmoid(_logit(t.right) + t.per_10 * edge(qb.decide, 75.0))
    correct = rnd() < right
    throw = commit if correct else not commit
    if throw:
        return resolve_pass(g, s, bonus=t.open if correct else t.closed)
    return resolve_run(g, s, bonus=1.0 if correct else -0.5)
