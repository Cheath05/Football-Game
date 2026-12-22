"""Passes: protection, the reads, the quarterback's decision, the throw and the catch.

1. **Protection.** Tackles block the edge rushers, guards and the center the interior ones, a
   back or tight end kept in (``protect``) picks up an extra rusher, and anyone left over helps
   double the most dangerous rusher. Each rusher gets home at a rate set by his pass rush over his
   blocker's pass blocking (an unblocked one at ``free``). The time to pressure is the minimum of
   those, drawn at once: it is exponential with the rates' sum, and the rusher who gets there is
   each one with his share of the rate.
2. **Reads.** Each of up to three reads gets a separation: route running at its depth against the
   covering defender's man or zone coverage (by the call: who covers that receiver in that zone),
   the coverage's soft spots or deep help, a press at the line, play action's sell, the blitz, and
   the concept-against-coverage modifier. A receiver whose man is blitzing is open.
3. **The decision.** The quarterback gets to each read in turn and sees its separation through
   his own read (better decision-makers misjudge less). He throws to the first that looks open
   enough, else checks it down; if the rush gets there first he is sacked, scrambles, throws it
   away or throws anyway, by the rusher against his escape, his speed and his judgement.
4. **The throw.** Accuracy at the depth (under pressure, on the run) and separation make the
   catch and the interception chances; tight coverage brings the receiver's hands in traffic and
   the defender's ball skills in. A catch runs on after the catch into the tackling.
"""

import math
from typing import TYPE_CHECKING

from cfbcoach.core.rng import normal
from cfbcoach.engine.config import DROPS, PA, QB, RB, SCREEN, Y
from cfbcoach.engine.coordinator import CLOCK_HURRY, CLOCK_PROTECT
from cfbcoach.engine.lineup import Man
from cfbcoach.engine.matchup import cap, edge
from cfbcoach.engine.resolve_run import finish_run
from cfbcoach.engine.state import Result, Snap
from cfbcoach.engine.tackling import BEATEN, TACKLED, Encounter, fumbles, recovery, run_down

if TYPE_CHECKING:  # game.py imports this module
    from cfbcoach.engine.game import Game

_BOOT = DROPS.index("boot")
_SCREEN_DROP = DROPS.index("screen")
_HAIL = DROPS.index("hail")
_CORNERS = frozenset({8, 9, 10, 11})  # NB DB C1 C2: the ones who press


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


class PassResult(Result):
    """A pass's ``Result`` (a sack and a scramble are passes too) with what the choreographer
    draws the reads from: each read's separation as the engine computed it (``seps``, in the
    play's read order) and when the quarterback got to it (``t_reads``; a read he never got to
    has the time he would have). Recording them draws nothing."""

    __slots__ = ("covers", "encounters", "seps", "t_reads")

    def __init__(self) -> None:
        super().__init__("pass")
        self.seps: tuple[float, ...] = ()
        self.t_reads: tuple[float, ...] = ()
        self.covers: tuple[int, ...] = ()  # each read's covering defender (his slot), or -1
        self.encounters: list[Encounter] = []  # a catch's or a scramble's (tackling.py)


def _round(y: float) -> int:
    return math.floor(y + 0.5)


def pass_rush(g: "Game", s: Snap, extra: list[Man]) -> tuple[list[Man], list[float]]:
    """Each rusher and his rate of getting home (per second) against this protection."""
    rush = g.fb.tuning.pass_.rush
    om, dm = s.off_men, s.def_men
    call = s.call
    assert call is not None
    base, per_10, double = rush.rate, rush.per_10, rush.double
    pairs: list[tuple[Man, float]] = []  # (rusher, his blocker's pass block)
    free: list[Man] = []
    spare: list[Man] = []
    edges = [dm[slot] for slot, lane in call.rushers if lane == 0]
    inside = [dm[slot] for slot, lane in call.rushers if lane == 1]
    tackles = (om[1], om[5])
    guards = (om[2], om[3], om[4])
    overflow: list[Man] = []
    for i, r in enumerate(edges):
        if i < 2:
            pairs.append((r, tackles[i].pass_block))
        else:
            overflow.append(r)
    spare.extend(tackles[len(edges):])
    for i, r in enumerate(inside):
        if i < 3:
            pairs.append((r, guards[i].pass_block))
        else:
            overflow.append(r)
    spare.extend(guards[len(inside):])
    helpers = list(extra)
    for r in overflow:
        if helpers:
            pairs.append((r, helpers.pop(0).pass_block * rush.pickup))
        elif spare:
            pairs.append((r, spare.pop().pass_block))
        else:
            free.append(r)
    rushers = [r for r, _ in pairs]
    c, tanh, exp = cap(), math.tanh, math.exp  # edge() worked out inline: this runs per rusher
    rates = [base * exp(per_10 * (c * tanh((r.pass_rush - blk) / c) / 10.0)) for r, blk in pairs]
    # the spare blockers double the most dangerous rushers; backs and tight ends only chip
    order = sorted(range(len(rates)), key=lambda i: -rates[i])
    helps = [double] * len(spare) + [0.5 + 0.5 * double] * len(helpers)
    for i, factor in zip(order, helps, strict=False):
        rates[i] *= factor
    for r in free:
        rushers.append(r)
        rates.append(rush.free)
    return rushers, rates


def resolve_pass(g: "Game", s: Snap, bonus: float = 0.0) -> Result:
    """A called pass (or the throw of a run-pass option, its read's ``bonus`` added)."""
    fb = g.fb
    tp = fb.tuning.pass_
    rng = g.rng
    rnd = rng.random
    play, call, om, dm = s.play, s.call, s.off_men, s.def_men
    assert play is not None and call is not None and s.formation is not None
    qb = om[QB]
    res = PassResult()
    res.passer = qb
    reads = play.reads
    room = s.room

    # --- protection and the rush
    spots = {r.spot for r in reads}
    extra: list[Man] = []
    if play.protect >= 6 and RB not in spots and s.formation.backs > 0:
        extra.append(om[RB])
    if play.protect >= 7 and Y not in spots and om[Y].pos in ("TE", "FB"):
        extra.append(om[Y])
    rushers, rates = pass_rush(g, s, extra)
    total = sum(rates)
    if s.loud:  # the crowd: the rush gets a jump on a visiting offense's snap count
        total *= tp.rush.crowd
        rates = [r * tp.rush.crowd for r in rates]
    pressure_at = tp.rush.min_time - math.log(1.0 - rnd()) / total
    pick = rnd() * total
    rusher = rushers[-1]
    for who, rate in zip(rushers, rates, strict=True):
        pick -= rate
        if pick < 0.0:
            rusher = who
            break
    res.rusher = rusher
    res.t_pressure = pressure_at

    # --- the reads
    sep_cfg = tp.separation
    sep_base, sep_per, sep_sd = sep_cfg.base, sep_cfg.per_10, sep_cfg.sd
    c, tanh = cap(), math.tanh  # edge() worked out inline: this runs per read
    coverage = call.coverage
    is_man = coverage.is_man
    concept = fb.concept_mod[play.concept][coverage.index] + fb.vs_blitz[play.tag][call.extra]
    concept += bonus + s.home
    family = fb.family_mod[s.formation.family]
    seps: list[float] = []
    defenders: list[Man | None] = []
    covers: list[int] = []
    for r in reads:
        receiver = om[r.spot]
        slot = call.cover[(r.spot - 6) * 6 + r.zone]
        covers.append(slot)
        if slot < 0:
            sep = sep_cfg.open + sep_sd * normal(rng)
            defender = None
        else:
            defender = dm[slot]
            depth = r.depth
            route = (receiver.route_s, receiver.route_m, receiver.route_d)[depth]
            if is_man:
                sep = sep_base[depth] + sep_per * (c * tanh((route - defender.man) / c) / 10.0)
                if depth == 2:
                    sep -= coverage.deep_help
                if s.press and call.front.slots[slot][0] in _CORNERS:
                    beat = _sigmoid(sep_cfg.press_per_10 * edge(receiver.route_s, defender.press))
                    if rnd() < beat:
                        sep += sep_cfg.press_win * (1.0 + 0.5 * depth)
                    else:
                        sep += sep_cfg.press_loss
            else:
                sep = (sep_base[depth] + sep_per * (c * tanh((route - defender.zone) / c) / 10.0)
                       + coverage.soft[r.zone])
            if play.tag == PA and depth >= 1:
                sell = (sep_cfg.pa_per_10 * edge(qb.fake, defender.zone)
                        + sep_cfg.pa_run_game * (s.ypc - 4.0) - 0.5)
                sep += (sep_cfg.pa_max + family[0]) * _sigmoid(sell)
            sep += sep_sd * normal(rng)
        if r.air > room:  # the end zone squeezes the route
            sep += sep_cfg.end_zone
        seps.append(sep + concept)
        defenders.append(defender)

    # --- the quarterback's progression
    rd = tp.read
    first, step = g.drops[play.drop]
    t0 = first + family[1]
    res.seps = tuple(seps)
    res.covers = tuple(covers)
    res.t_reads = tuple(t0 + i * step for i in range(len(reads)))
    width = rd.perceive + rd.perceive_per_10 * edge(qb.decide, 75.0)
    if s.loud:
        width += rd.crowd
    width = max(0.1, width)
    deep_shots = g.plans[s.offense].deep_shots
    assert deep_shots is not None
    deep_adjust = rd.aggression * (deep_shots - 50) / 50.0
    n = len(reads)
    seen_l: list[float | None] = [None] * n

    def look(j: int) -> float:
        """Read ``j`` as the quarterback sees it (once: a second look sees the same)."""
        v = seen_l[j]
        if v is None:
            v = seps[j] + width * (2.0 * rnd() - 1.0)
            seen_l[j] = v
        return v

    # what a read is worth for the down and distance, as he sees it: the chance he completes
    # it times the yards (and the sticks: a conversion on 3rd and 4th down, and late in a game
    # he's chasing, is worth a lot more), less what an interception would cost
    val = rd.value
    catch, yac, pick = tp.catch, tp.yac, tp.interception
    sticks = val.sticks[min(3, max(0, s.down - 1))]
    if s.hurry == CLOCK_HURRY:
        sticks = max(sticks, val.late)
    shot = 1.0 + val.shot * (deep_shots - 50) / 50.0

    def worth(j: int, seen: float) -> float:
        r = reads[j]
        d = r.depth
        p = _sigmoid(catch.base[d] + catch.sep * seen)
        gain = r.air + yac.base[d] + yac.sep * (seen if seen > 0.0 else 0.0)
        v = gain * shot if d == 2 else gain
        if gain >= s.distance:
            v += sticks
        x = pick.base + pick.sep * seen + (pick.deep if d == 2 else 0.0)
        return float(p * v - _sigmoid(x) * val.pick)

    scan = _sigmoid(val.scan + val.scan_per_10 * edge(qb.decide, 75.0))

    # on 3rd and 4th down and late he'll go to whichever read moves the chains; otherwise only
    # down to an easier throw (the progression's order is the play's design)
    chains = s.down >= 3 or s.hurry == CLOCK_HURRY

    def weigh(i: int) -> int:
        """Read ``i`` against the others: the open one worth most beats it by the margin."""
        si = look(i)
        here, best = worth(i, si) + val.margin, i
        easy = catch.base[reads[i].depth] + catch.sep * si
        for j in range(n):
            if j != i:
                r = reads[j]
                sj = look(j)
                if sj >= rd.threshold[r.depth] - (deep_adjust if r.depth == 2 else 0.0) and (
                        chains or catch.base[r.depth] + catch.sep * sj > easy):
                    wj = worth(j, sj)
                    if wj > here:
                        here, best = wj, j
        return best

    target = -1
    t_throw = 0.0
    pressured = False
    best_p, best_i = -math.inf, -1
    for i, r in enumerate(reads):
        ti = t0 + i * step
        if ti >= pressure_at:
            pressured = True
            break
        seen = look(i)
        if seen > best_p:
            best_p, best_i = seen, i
        need = rd.threshold[r.depth] - (deep_adjust if r.depth == 2 else 0.0)
        if s.down >= 3:
            if r.air + 3 < s.distance:
                need += rd.sticks
            elif r.depth == 2 and s.distance <= rd.sticks_deep_to:  # short of a shot: the sticks
                need += rd.sticks_deep
        if seen >= need:
            target, t_throw = i, ti
            # before he lets it go he weighs it against the rest of the concept (the better
            # decision-maker does it more often): an easier open read worth more for the down and
            # distance, the check-down that moves the chains, gets the ball instead
            if n > 1 and ti + val.glance < pressure_at and rnd() < scan:
                j = weigh(i)
                if j != i:
                    target, t_throw = j, ti + val.glance
            break
    else:
        # nothing looked open enough in time: the best of what he saw, if any of it is open
        last = t0 + (n - 1) * step
        if last + 0.3 < pressure_at:
            here = -math.inf
            for j in range(n):
                sj = look(j)
                if sj >= rd.checkdown:
                    wj = worth(j, sj)
                    if wj > here:
                        here, target, t_throw = wj, j, last + 0.3
        if target < 0:
            pressured = True
    forced = False
    if pressured:
        pr = tp.pressure
        res.pressure = True
        p_sack = _sigmoid(pr.sack + pr.sack_per_10 * edge(rusher.pass_rush, qb.escape))
        u = rnd()
        if u < p_sack:
            return _sack(g, s, res, qb, rusher, pressure_at)
        ws = pr.scramble * math.exp(pr.scramble_per_10 * edge(qb.speed, 75.0))
        wt = pr.throwaway * math.exp(pr.throwaway_per_10 * edge(qb.decide, 75.0))
        v = (u - p_sack) / (1.0 - p_sack) * (ws + wt + pr.throw)
        if v < ws:
            return _scramble(g, s, res, qb)
        if v < ws + wt:
            res.throwaway = True
            res.t_throw = pressure_at
            res.read = best_i
            res.grounding = rnd() < pr.grounding
            res.duration = fb.tuning.clock.duration.incomplete[0]
            res.target = om[reads[best_i].spot] if best_i >= 0 else None
            return res
        target = best_i if best_i >= 0 else 0
        if n > 1 and rnd() < _sigmoid(val.outlet + val.scan_per_10 * edge(qb.decide, 75.0)):
            # with the rush on him he looks for his outlet
            target = weigh(target)
        forced = True
        t_throw = pressure_at
    hit = pressured or (pressure_at < t_throw + 0.35)
    res.t_throw = t_throw
    return _throw(g, s, res, target, seps[target], defenders[target], hit, forced)


def _throw(g: "Game", s: Snap, res: PassResult, i: int, sep: float, defender: Man | None,
           hit: bool, forced: bool) -> Result:
    fb = g.fb
    tp = fb.tuning.pass_
    rng = g.rng
    rnd = rng.random
    play = s.play
    assert play is not None and s.call is not None
    om = s.off_men
    qb = om[QB]
    r = play.reads[i]
    receiver = om[r.spot]
    depth = r.depth
    res.target = receiver
    res.route = r.route
    res.zone = r.zone
    res.read = i
    res.sep = sep
    res.defender = defender
    acc_cfg = tp.accuracy
    accuracy = (qb.acc_s, qb.acc_m, qb.acc_d)[depth]
    quality = 0.0
    if play.drop == _BOOT:
        accuracy = 0.5 * accuracy + 0.5 * qb.on_run
        quality += acc_cfg.on_run
    quality += acc_cfg.per_10 * edge(accuracy, 75.0) + acc_cfg.spread * (2.0 * rnd() - 1.0)
    if hit:
        pr = tp.pressure
        quality += pr.accuracy * max(0.2, 1.0 - pr.poise_per_10 * edge(qb.poise, 75.0))
    screen = play.drop == _SCREEN_DROP
    catch = tp.catch
    if screen:
        xc = catch.screen + catch.quality * quality + catch.hands_per_10 * edge(receiver.hands,
                                                                                75.0)
    else:
        xc = (catch.base[depth] + catch.sep * sep + catch.quality * quality
              + catch.hands_per_10 * edge(receiver.hands, 75.0))
        if defender is not None and sep < 0.5:
            xc += catch.traffic_per_10 * edge(receiver.traffic, defender.ball)
        if r.zone % 2 == 0 and fb.rules.feet_in_bounds == 2:
            xc -= catch.two_feet  # a sideline catch needs both feet down (the NFL)
    p_catch = _sigmoid(xc)
    p_int = 0.0
    if defender is not None and not screen:
        it = tp.interception
        xi = (it.base + it.sep * sep + it.quality * quality
              + it.ball_per_10 * edge(defender.ball, 70.0)
              + it.decide_per_10 * edge(qb.decide, 75.0))
        if depth == 2:
            xi += it.deep
        if forced:
            xi += it.forced
        p_int = _sigmoid(xi)
    u = rnd()
    room = s.room
    if u < p_int:
        assert defender is not None
        return _interception(g, s, res, receiver, defender, r.air)
    if u >= p_int + (1.0 - p_int) * p_catch:
        res.duration = fb.tuning.clock.duration.incomplete[0]
        if defender is not None and sep < 1.0 and rnd() < tp.breakup:
            res.pbu = defender
        return res
    # complete
    res.complete = True
    air = r.air + tp.air_spread * (2.0 * rnd() - 1.0)
    if play.drop == _HAIL:
        air = min(air, room + 5.0)
    if air >= room:
        res.air = room
        finish_run(g, s, res, receiver, room, None, None, 0, 0.0, [])
        _catch_clock(g, s, res)
        return res
    tk = fb.tuning.tackle
    call = s.call
    dm = s.def_men
    yac = tp.yac
    if screen:
        if rnd() < _sigmoid(yac.screen_stuff - fb.vs_blitz[SCREEN][call.extra]):
            gained = air + 2.0 * rnd()
            res.contact = gained
            pool = call.l1 + call.l2
            tackler: Man | None = dm[pool[int(rnd() * len(pool))]]
            yards, assist, broken = gained, None, 0
            res.encounters.append((gained, dm[pool[0]] if tackler is None else tackler, TACKLED))
        else:
            start = air + yac.screen + yac.spread * (2.0 * rnd() - 1.0)
            res.contact = start
            yards, tackler, assist, broken = run_down(
                rng, tk, receiver, dm, (call.l1, call.l2, call.l3), 1, start, float(room),
                chain=yac.chain, log=res.encounters)
    else:
        start = air + max(0.0, yac.base[depth] + yac.sep * max(0.0, sep)
                          + yac.spread * (2.0 * rnd() - 1.0))
        first = defender if defender is not None and sep < 1.5 else None
        res.contact = start
        b = yac.breakaway  # now and then he gets loose: open, and quicker than whoever's near
        chase = defender.pursuit if defender is not None else 75.0
        if rnd() < _sigmoid(b.logit + b.sep * max(0.0, sep)
                            + b.per_10 * edge(receiver.speed, chase)):
            yards = start + b.extra + b.spread * (2.0 * rnd() - 1.0)
            pool = call.l3
            tackler = None if yards >= room else dm[pool[int(rnd() * len(pool))]]
            assist, broken = None, 0  # nobody laid a hand on him: no tackle broken
            if defender is not None:
                res.encounters.append((start, defender, BEATEN))
            if tackler is not None:
                res.encounters.append((yards, tackler, TACKLED))
        else:
            yards, tackler, assist, broken = run_down(
                rng, tk, receiver, dm, (call.l1, call.l2, call.l3), 1 if depth == 0 else 2,
                start, float(room), first, chain=yac.chain, log=res.encounters)
    res.air = _round(air)
    oob = getattr(fb.tuning.clock.out_of_bounds, ("short_out", "short_in", "mid_out", "mid_in",
                                                  "deep_out", "deep_mid")[r.zone])
    finish_run(g, s, res, receiver, yards, tackler, assist, broken, oob, list(call.l2))
    _catch_clock(g, s, res)
    return res


def _catch_clock(g: "Game", s: Snap, res: Result) -> None:
    base, per = g.fb.tuning.clock.duration.catch
    res.duration = base + per * max(0, res.yards)


def _interception(g: "Game", s: Snap, res: PassResult, receiver: Man, defender: Man,
                  air: float) -> Result:
    it = g.fb.tuning.pass_.interception
    rng = g.rng
    res.intercepted = True
    res.interceptor = defender
    res.target = receiver
    spot = s.yardline + _round(air)  # where he caught it, from the offense's goal
    res.duration = g.fb.tuning.clock.duration.catch[0] + 2.0
    if spot >= 100:  # caught in the end zone and downed there: a touchback
        res.turnover_spot = 100
        return res
    res.turnover_spot = max(1, spot)
    # he catches it at 100 - spot from his own goal; returning it `spot` yards scores
    ret = max(0.0, it.return_.mean + it.return_.sd * normal(rng))
    if rng.random() < it.pick_six or ret >= res.turnover_spot:
        res.def_td = True
        res.ret = res.turnover_spot
    else:
        res.ret = _round(ret)
    return res


def _sack(g: "Game", s: Snap, res: PassResult, qb: Man, rusher: Man, at: float) -> Result:
    fb = g.fb
    tp = fb.tuning.pass_
    rng = g.rng
    res.kind = "sack"
    res.sacker = rusher
    res.carrier = qb
    loss = max(1.0, tp.sack_yards.mean + tp.sack_yards.sd * normal(rng))
    y = -_round(loss)
    if s.yardline + y <= 0:
        y = -s.yardline
        res.safety = True
    res.yards = y
    res.tackler = rusher
    res.duration = fb.tuning.clock.duration.sack[0] + at - 2.5
    tk = fb.tuning.tackle
    if fumbles(rng, tk, qb, rusher, tk.fumble.sack):
        res.fumble = True
        res.forcer = rusher
        lost, who = recovery(rng, tk, s.off_men, s.def_men, qb,
                             [slot for slot, _ in s.call.rushers] if s.call else [0])
        res.fumble_lost = lost
        res.recoverer = who
        res.turnover_spot = max(1, s.yardline + y)
        res.safety = False
    return res


def _scramble(g: "Game", s: Snap, res: PassResult, qb: Man) -> Result:
    fb = g.fb
    tp = fb.tuning.pass_
    rng = g.rng
    call = s.call
    assert call is not None
    res.kind = "scramble"
    sc = tp.scramble
    gain = sc.mean + sc.per_10 * edge(qb.speed, 75.0) + sc.sd * normal(rng)
    res.contact = max(-2.0, gain)
    yards, tackler, assist, broken = run_down(rng, fb.tuning.tackle, qb, s.def_men,
                                              (call.l1, call.l2, call.l3), 1, max(-2.0, gain),
                                              float(s.room), log=res.encounters)
    oob = 0.35 * (fb.tuning.clock.hurry_oob if s.hurry == CLOCK_HURRY else
                  fb.tuning.clock.protect_oob if s.hurry == CLOCK_PROTECT else 1.0)
    finish_run(g, s, res, qb, yards, tackler, assist, broken, min(0.9, oob), list(call.l2))
    base, per = fb.tuning.clock.duration.scramble
    res.duration = base + per * max(0, res.yards)
    return res
