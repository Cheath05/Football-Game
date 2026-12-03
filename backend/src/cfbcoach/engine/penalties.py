"""Penalties: drawn at about their real rates (penalties.yaml), enforced with half the distance
to the goal and automatic first downs, and accepted or declined by expected points.

A snap can draw a foul before it (the play never happens), during it (the play is wiped out if
the foul is accepted: the other side keeps the play when it's worth more to it in expected
points) or after it (a dead-ball foul added to the play's result). A visiting offense in a loud
stadium jumps more (crowd noise: home field's only edge). Each foul names an offender at one of
its positions among the eleven on the field.
"""

import bisect
from collections.abc import Sequence
from random import Random

from cfbcoach.engine.config import Football, Penalty
from cfbcoach.engine.lineup import Man


class Foul:
    """A penalty called on a snap: the foul, the offending side, the offender, and how it's
    enforced (filled in by ``enforce``)."""

    __slots__ = ("against_offense", "declined", "first_down", "loss_of_down", "man", "new_distance",
                 "new_down", "new_yardline", "penalty", "turnover", "yards")

    def __init__(self, penalty: Penalty, against_offense: bool, man: Man) -> None:
        self.penalty = penalty
        self.against_offense = against_offense
        self.man = man
        self.declined = False
        self.yards = 0  # signed, from the offense's view
        self.first_down = False
        self.loss_of_down = penalty.loss_of_down
        self.turnover = False  # a loss of down on 4th: the ball goes over
        self.new_yardline = 0
        self.new_down = 1
        self.new_distance = 10


class Table:
    __slots__ = ("cumulative", "penalties", "total")

    def __init__(self, penalties: Sequence[Penalty], rates: Sequence[float]) -> None:
        self.penalties = tuple(penalties)
        cumulative, total = [], 0.0
        for r in rates:
            total += r
            cumulative.append(total)
        self.cumulative = tuple(cumulative)
        self.total = total

    def pick(self, u: float) -> Penalty:
        i = bisect.bisect_right(self.cumulative, u * self.total)
        return self.penalties[min(i, len(self.penalties) - 1)]


class Tables:
    """The penalties, by when they happen, who commits them and on what plays."""

    __slots__ = ("after_def", "after_off", "kick", "live_def_pass", "live_def_run",
                 "live_off_pass", "live_off_run", "pre_def", "pre_off", "pre_off_loud")

    def __init__(self, fb: Football) -> None:
        crowd = fb.tuning.home.false_start
        p = fb.penalties

        def table(side: str, when: str, plays: str | None = None, loud: bool = False) -> Table:
            chosen = [x for x in p if x.side == side and x.when == when
                      and (plays is None or x.plays in ("any", plays))]
            return Table(chosen, [x.rate * (crowd if loud and x.crowd else 1.0) for x in chosen])

        self.pre_off = table("offense", "pre")
        self.pre_off_loud = table("offense", "pre", loud=True)
        self.pre_def = table("defense", "pre")
        self.live_off_run = table("offense", "live", "run")
        self.live_off_pass = table("offense", "live", "pass")
        self.live_def_run = table("defense", "live", "run")
        self.live_def_pass = table("defense", "live", "pass")
        self.after_off = table("offense", "after")
        self.after_def = table("defense", "after")
        self.kick = table("return", "kick")


_TABLES: dict[int, tuple[Football, Tables]] = {}


def tables(fb: Football) -> Tables:
    got = _TABLES.get(id(fb))
    if got is None or got[0] is not fb:
        got = _TABLES[id(fb)] = (fb, Tables(fb))
    return got[1]


def offender(rng: Random, penalty: Penalty, eleven: Sequence[Man]) -> Man:
    """Who committed it: one of the eleven at the foul's positions (anyone, if none are)."""
    pool = [m for m in eleven if m.pos in penalty.who] or list(eleven)
    return pool[int(rng.random() * len(pool))]


def _draw(rng: Random, off: Table, dfn: Table, offense: Sequence[Man],
          defense: Sequence[Man]) -> Foul | None:
    u = rng.random()
    total = off.total + dfn.total
    if u >= total:
        return None
    if u < off.total:
        pen = off.pick(rng.random())
        return Foul(pen, True, offender(rng, pen, offense))
    pen = dfn.pick(rng.random())
    return Foul(pen, False, offender(rng, pen, defense))


def pre_snap(fb: Football, rng: Random, loud: bool, offense: Sequence[Man],
             defense: Sequence[Man]) -> Foul | None:
    t = tables(fb)
    return _draw(rng, t.pre_off_loud if loud else t.pre_off, t.pre_def, offense, defense)


def live(fb: Football, rng: Random, thrown: bool, offense: Sequence[Man],
         defense: Sequence[Man]) -> Foul | None:
    """A foul during the play: pass fouls only when a pass was thrown."""
    t = tables(fb)
    if thrown:
        return _draw(rng, t.live_off_pass, t.live_def_pass, offense, defense)
    return _draw(rng, t.live_off_run, t.live_def_run, offense, defense)


def after_play(fb: Football, rng: Random, offense: Sequence[Man],
               defense: Sequence[Man]) -> Foul | None:
    t = tables(fb)
    return _draw(rng, t.after_off, t.after_def, offense, defense)


def kick_foul(fb: Football, rng: Random, returners: Sequence[Man]) -> Foul | None:
    """A foul by the return team on a return (the yards come off the return)."""
    t = tables(fb)
    if rng.random() >= t.kick.total:
        return None
    pen = t.kick.pick(rng.random())
    return Foul(pen, True, offender(rng, pen, returners))


def enforce(foul: Foul, yardline: int, down: int, distance: int, spot_yards: int = 0) -> None:
    """Enforce ``foul`` from the previous spot (``yardline``, the offense's view), with half the
    distance to the goal when the full yards would be more than half of it. A pass-interference
    spot foul goes ``spot_yards`` (where the ball was thrown, at most its yards)."""
    pen = foul.penalty
    to_gain = yardline + distance
    if foul.against_offense:
        y = pen.yards
        if y > yardline / 2:
            y = yardline // 2
        foul.yards = -y
        foul.new_yardline = yardline - y
        foul.new_down = down + 1 if pen.loss_of_down else down
        foul.new_distance = to_gain - foul.new_yardline
        foul.turnover = foul.new_down > 4
        return
    y = pen.yards
    if pen.spot and spot_yards > 0:
        y = min(y, spot_yards)
    room = 100 - yardline
    if y > room / 2:
        y = room // 2
    if pen.spot and yardline + pen.yards >= 100 and y < room - 2:
        y = room - 2  # interference in the end zone: first and goal at the 2
    foul.yards = y
    foul.new_yardline = yardline + y
    if pen.first_down or foul.new_yardline >= to_gain:
        foul.first_down = True
        foul.new_down = 1
        foul.new_distance = min(10, 100 - foul.new_yardline)
    else:
        foul.new_down = down
        foul.new_distance = to_gain - foul.new_yardline


def expected_points(fb: Football, yardline: int, down: int, distance: int) -> float:
    """The offense's expected points with the ball at ``yardline`` on ``down`` and ``distance``
    (coordinators.yaml's table); a 5th down is the ball going over."""
    ep = fb.coord.expected_points
    yl = max(1, min(99, yardline))
    if down > 4:
        return -fb.ep_first[100 - yl]
    return float(fb.ep_first[yl] + ep.down[down - 1] + ep.per_yard[down - 1] * (distance - 10))


def accept(fb: Football, foul: Foul, result_ep: float) -> bool:
    """Whether the side fouled against takes the penalty over the play's result (``result_ep``:
    the offense's expected points after the play)."""
    if foul.turnover:
        penalty_ep = -fb.ep_first[100 - max(1, min(99, foul.new_yardline))]
    else:
        penalty_ep = expected_points(fb, foul.new_yardline, foul.new_down, foul.new_distance)
    if foul.against_offense:
        return penalty_ep < result_ep  # the defense takes it if it hurts the offense more
    return penalty_ep > result_ep

