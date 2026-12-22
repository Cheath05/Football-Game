"""Kicks: kickoffs and onside kicks, punts, field goals and extra points (special_teams.yaml).

Spots are yards from the kicking team's own goal line; what the receiving team gets is
``result.spot``, from its own goal line. Distances come from the kicker's leg (and the punter's
aim), returns from the returner's return skill against the coverage unit's tackling and pursuit,
with now and then a breakaway. A return that gets past the coverage meets the last man back, the
kicker or punter, who makes the tackle as often as not.
"""

import math
from typing import TYPE_CHECKING

from cfbcoach.core.rng import normal
from cfbcoach.engine.coordinator import fg_make
from cfbcoach.engine.lineup import Man, Roster
from cfbcoach.engine.matchup import edge
from cfbcoach.engine.penalties import Foul, kick_foul
from cfbcoach.engine.tackling import fumbles

if TYPE_CHECKING:  # game.py imports this module
    from cfbcoach.engine.game import Game


def _round(y: float) -> int:
    return math.floor(y + 0.5)


class Kick:
    """What a kick did."""

    __slots__ = ("blocked", "distance", "duration", "fair_catch", "foul", "fumble", "kicker",
                 "made", "muff", "oob", "recovered", "ret", "returner", "short", "spot",
                 "tackler", "td", "touchback", "downed")

    def __init__(self, kicker: Man) -> None:
        self.kicker = kicker
        self.distance = 0  # how far it went in the air (punts and kickoffs)
        self.spot = 25  # where the receiving team takes over, from its own goal line
        self.returner: Man | None = None
        self.ret = 0
        self.tackler: Man | None = None
        self.touchback = False
        self.fair_catch = False
        self.downed = False
        self.oob = False
        self.short = False  # a dynamic kickoff short of the landing zone
        self.td = False  # returned for a touchdown (or a blocked kick returned)
        self.recovered = False  # the kicking team has it back (onside kick, muffed punt, fumble)
        self.muff = False
        self.fumble = False
        self.blocked = False
        self.made = False
        self.foul: Foul | None = None
        self.duration = 0.0


def _coverage(kicking: Roster) -> float:
    unit = kicking.coverage
    return sum(0.5 * (m.tackling + m.pursuit) for m in unit) / len(unit)


def return_edge(kicking: Roster, receiving: Roster) -> float:
    """The kick returner's edge over the kicking team's coverage unit (the dynamic kickoff's
    choice weighs it)."""
    return edge(receiving.kr.returns, _coverage(kicking))


def _return(g: "Game", k: Kick, kicking: Roster, receiving: Roster, returner: Man, catch: float,
            cfg: object) -> None:
    """A return from ``catch`` (the receiving team's yard line, below 0 in the end zone)."""
    rng = g.rng
    rnd = rng.random
    r = cfg.return_  # type: ignore[attr-defined]
    b = cfg.breakaway  # type: ignore[attr-defined]
    skill = edge(returner.returns, _coverage(kicking))
    yards = r.mean + r.per_10 * skill + r.sd * normal(rng)
    if rnd() < b.chance + b.per_10 * skill:
        yards = 200.0 if rnd() < b.td else yards + b.extra + b.sd * normal(rng)
    yards = max(0.0, yards)
    end = catch + yards
    k.returner = returner
    if end >= 100:
        k.td = True
        k.spot = 100
        k.ret = _round(100 - catch)
        return
    end_i = max(1, _round(end))
    k.ret = end_i - _round(catch)
    unit = kicking.coverage
    k.tackler = unit[int(rnd() * len(unit))]
    sf = cfg.safety  # type: ignore[attr-defined]
    if k.ret >= sf.past and rnd() < sf.share:  # past the coverage: the last man back gets him
        k.tackler = k.kicker
    if fumbles(rng, g.fb.tuning.tackle, returner, k.tackler):
        k.fumble = True
        k.recovered = rnd() < 0.5
    foul = kick_foul(g.fb, rng, receiving.coverage)
    if foul is not None and not k.recovered:
        back = min(foul.penalty.yards, end_i // 2)
        foul.yards = -back
        end_i -= back
        k.foul = foul
    k.spot = end_i


def kickoff(g: "Game", kicking: Roster, receiving: Roster, spot: int, onside: bool,
            surprise: bool, aim_zone: bool | None = None) -> Kick:
    """A kickoff (or a free kick after a safety) from the kicking team's ``spot``. ``aim_zone``
    is a dynamic kickoff's aim (special_teams.yaml ``kickoff.dynamic``): True for the landing
    zone, False deep into the end zone; None is a free kick of the old kind (college football's
    kickoffs, and the NFL's after a safety)."""
    fb = g.fb
    rng = g.rng
    rnd = rng.random
    ko = fb.special.kickoff
    rules = fb.rules
    k = Kick(kicking.specialist("K"))
    if onside:
        o = fb.special.onside
        land = spot + o.distance
        k.distance = o.distance
        k.recovered = rnd() < (o.surprise if surprise else o.expected)
        k.spot = land if k.recovered else 100 - land  # the kicking team's view if it kept it
        k.duration = 3.0
        return k
    if aim_zone is not None:
        _dynamic(g, k, kicking, receiving, spot, aim_zone)
        return k
    distance = (ko.distance.mean + ko.distance.per_10_leg * (k.kicker.leg - 75.0) / 10.0
                + ko.distance.sd * normal(rng))
    k.distance = _round(distance)
    catch = 100.0 - (spot + distance)  # the receiving team's yard line where it comes down
    if rnd() < ko.out_of_bounds:
        k.oob = True
        k.spot = rules.kickoff_out_of_bounds
        return k
    if catch <= 0.0:
        if rnd() < ko.touchback:
            k.touchback = True
            k.spot = rules.kickoff_touchback
            return k
    elif catch <= rules.kickoff_touchback and rnd() < ko.fair_catch:
        k.fair_catch = True
        k.returner = receiving.kr
        k.spot = rules.kickoff_touchback
        return k
    _return(g, k, kicking, receiving, receiving.kr, catch, ko)
    k.duration = ko.duration + max(0, k.ret) * 0.05
    return k


def _dynamic(g: "Game", k: Kick, kicking: Roster, receiving: Roster, spot: int,
             aim_zone: bool) -> None:
    """The NFL's dynamic kickoff: where it lands (from the receiving goal line) decides it.
    Out of bounds or short of the landing zone: the ball at the receiving ``short_spot``. In the
    end zone in the air: a touchback at ``end_zone_touchback``, unless it's returned. Landing in
    the zone: returned, or now and then (landing close to the goal line) let roll into the end
    zone for a touchback at ``zone_touchback``. No fair catch."""
    fb = g.fb
    rng = g.rng
    rnd = rng.random
    ko = fb.special.kickoff
    d = ko.dynamic
    assert d is not None
    aim = d.aim_zone if aim_zone else d.deep
    land = (aim.mean - aim.per_10_leg * (k.kicker.leg - 75.0) / 10.0 + aim.sd * normal(rng)
            - (spot - fb.rules.kickoff_spot))
    k.distance = _round(100.0 - spot - land)
    if rnd() < ko.out_of_bounds:
        k.oob = True
        k.spot = d.short_spot
        return
    if land > d.zone:
        k.short = True
        k.spot = d.short_spot
        return
    if land <= 0.0:
        if rnd() >= d.end_zone_return:
            k.touchback = True
            k.spot = d.end_zone_touchback
            return
    elif land < d.roll_inside and rnd() < d.roll_in:
        k.touchback = True
        k.spot = d.zone_touchback
        return
    _return(g, k, kicking, receiving, receiving.kr, land, ko)
    k.duration = ko.duration + max(0, k.ret) * 0.05


def punt(g: "Game", kicking: Roster, receiving: Roster, yardline: int) -> Kick:
    """A punt from the kicking team's ``yardline`` (the line of scrimmage)."""
    fb = g.fb
    rng = g.rng
    rnd = rng.random
    p = fb.special.punt
    k = Kick(kicking.specialist("P"))
    k.duration = 4.0
    if rnd() < p.block:
        k.blocked = True
        behind = max(1, yardline - 7)
        k.spot = 100 - behind
        k.recovered = rnd() < 0.35
        if not k.recovered and rnd() < 0.15:
            k.td = True
            k.spot = 100
        return k
    to_goal = 100 - yardline
    if yardline >= p.pooch_from:
        distance = to_goal - p.pooch_to + p.pooch_sd * normal(rng)
    else:
        distance = (p.distance.mean + p.distance.per_10_leg * (k.kicker.leg - 75.0) / 10.0
                    + p.distance.per_10_aim * (k.kicker.aim - 75.0) / 10.0
                    + p.distance.sd * normal(rng))
    distance = max(15.0, distance)
    land = yardline + distance
    k.distance = _round(min(distance, float(to_goal)))
    k.duration = p.duration
    if land >= 100.0:
        k.touchback = True
        k.spot = fb.rules.punt_touchback
        return k
    catch = 100.0 - land
    u = rnd()
    downed = p.downed * (2.5 if catch <= 10 else 1.0)
    if u < downed:
        k.downed = True
        k.spot = max(1, _round(catch))
        return k
    if u < downed + p.fair_catch * (1.4 if catch <= 15 else 1.0):
        k.fair_catch = True
        k.returner = receiving.pr
        k.spot = max(1, _round(catch))
        return k
    if rnd() < p.muff:
        k.muff = True
        k.returner = receiving.pr
        k.recovered = rnd() < 0.5
        k.spot = max(1, _round(catch))
        return k
    _return(g, k, kicking, receiving, receiving.pr, catch, p)
    k.duration = p.duration + 0.05 * max(0, k.ret)
    return k


def field_goal(g: "Game", kicking: Roster, yardline: int) -> Kick:
    """A field goal try from the kicking team's ``yardline``: made, missed or blocked. A miss
    gives the ball over at the spot of the kick (the 20 if that's inside it)."""
    fb = g.fb
    rnd = g.rng.random
    f = fb.special.field_goal
    k = Kick(kicking.specialist("K"))
    k.distance = 100 - yardline + f.snap
    k.duration = f.duration
    kick_spot = yardline - (f.snap - 10)  # the holder sets up 7 yards behind the line
    if rnd() < f.block * (1.0 + max(0, k.distance - 45) / 20.0):
        k.blocked = True
        k.spot = 100 - max(1, kick_spot)
        if rnd() < 0.08:
            k.td = True
            k.spot = 100
        return k
    k.made = rnd() < fg_make(fb, k.kicker.leg, k.kicker.aim, 100 - yardline)
    if not k.made:
        k.spot = max(20, 100 - kick_spot)
    return k


def extra_point(g: "Game", kicking: Roster) -> Kick:
    fb = g.fb
    rnd = g.rng.random
    x = fb.special.extra_point
    k = Kick(kicking.specialist("K"))
    if rnd() < x.block:
        k.blocked = True
        return k
    logit = x.logit + x.per_10_aim * (k.kicker.aim - 75.0) / 10.0
    k.made = rnd() < 1.0 / (1.0 + math.exp(-logit))
    return k
