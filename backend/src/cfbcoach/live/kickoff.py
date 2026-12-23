"""The NFL's dynamic kickoff drawn for the viewer (docs/LIVE.md, "NFL games"), from the engine's
resolved ``Kick`` as the choreographer draws every other kick (engine/choreo/kicks.py).

The kicker is alone at his 35. The other ten line up on the receiving team's 40 and the receivers'
front, seven on their 35 and two behind, faces them five yards away; two returners wait in the
landing zone (the goal line to the 20). Nobody but the kicker and the returners moves until the
ball is touched or comes down. Then it's returned, or it's dead: short of the zone, out of bounds,
in the end zone in the air (a touchback at the 35), or rolling into it from the zone (at the 20).
"""

from typing import Any

from cfbcoach.core.rng import derive_random
from cfbcoach.engine.choreo import choreograph
from cfbcoach.engine.choreo.config import load_choreo
from cfbcoach.engine.choreo.kicks import MID, Kicks, _unit
from cfbcoach.engine.choreo.scene import BALL, PT, Scene, clamp_x
from cfbcoach.engine.config import DynamicKickoffDef
from cfbcoach.engine.game import Game
from cfbcoach.engine.report import Play
from cfbcoach.engine.trace import Trace

# Along the field in the kicking team's frame: the receiving team's yard line r is at 100 - r.
COVER = 59.7  # the coverage's front feet on the receiving 40
FRONT = 65.3  # the receivers' front on their 35
SECOND = 69.2  # the two behind it, still in the setup zone (the 35 to the 30)
DEEP = 93.0  # the returners, in the landing zone
COVER_X = (4.5, 9.5, 14.5, 19.5, 24.2, 29.1, 33.8, 38.8, 43.8, 48.8)
FRONT_X = (6.5, 13.5, 20.0, 26.65, 33.3, 39.8, 46.8)


class DynamicKickoff(Kicks):
    def __init__(self, sc: Scene, tr: Trace, rule: DynamicKickoffDef) -> None:
        super().__init__(sc, tr)
        self.rule = rule

    def kickoff(self, onside: bool) -> None:
        if onside:  # declared: lined up the old way
            super().kickoff(True)
            return
        sc, cfg, k, los = self.sc, self.cfg, self.k, self.los
        mv = sc.movers
        kick_men = _unit(self.kicking, [k.kicker, k.tackler], self.kicking.coverage, 11)
        self.place(kick_men, [(MID - 1.0, los - 7.0)] + [(x, COVER) for x in COVER_X],
                   ["K"] + ["KC"] * 10)
        # the ball comes down on the first returner's side
        side = 1.0 if self.rnd() < 0.5 else -1.0
        recv = _unit(self.receiving, [k.returner or self.receiving.kr], self.receiving.coverage,
                     11)
        self.place(recv, [(MID + 8.0 * side, DEEP), (MID - 8.0 * side, DEEP),
                          (MID - 9.0, SECOND), (MID + 9.0, SECOND)]
                   + [(x, FRONT) for x in FRONT_X], ["KR", "KR"] + ["KR-B"] * 9)
        sc.ball.dead(0.0, MID, los, 0.2)
        t_kick = mv[0].go_by(MID - 0.3, los - 0.4, 0.9)
        self.t_kick = t_kick
        t_plant = t_kick - cfg.kick.plant
        sc.event(0.0, "snap")
        sc.event(t_plant, "plant", who=0)
        sc.event(t_kick, "kick", who=0)
        # where it comes down, and when
        ly = min(108.5, los + float(k.distance))
        lx = (53.0 if side > 0 else 0.3) if k.oob else clamp_x(MID + side * self.u(2.0, 14.0))
        live = not (k.oob or k.short or k.touchback)  # it's brought out
        a, b = cfg.kick.kickoff_hang
        t_land = t_kick + a + b * k.distance
        for i in range(1, 22):  # nobody else moves till it's touched or down
            if i not in (11, 12):
                mv[i].calm = t_land
        p0, p1 = (MID, los, 0.3), (lx, ly, 1.2 if live else 0.1)
        sc.ball.fly(t_kick, t_land, p0, p1)
        self.describe("kickoff", t_kick, t_land, p0, p1, snap=0.0, plant=t_plant)
        # the kicker drifts up behind the play (he may not cross midfield before it's touched)
        self.hang_back([0], t_kick + 0.2, lx, (9.0, 13.0), los)
        if not live:
            self.dead_ball(lx, ly, t_land)
            return
        self.brought_out(lx, ly, t_land)

    def dead_ball(self, lx: float, ly: float, t_land: float) -> None:
        """Out of bounds, short of the zone, or a touchback."""
        sc, cfg, k = self.sc, self.cfg, self.k
        rm = sc.movers[11]
        if k.oob:
            rm.then(self.t_kick, PT, lx + (-4.0 if lx > MID else 4.0), min(ly, 97.0),
                    cfg.speed.run)
            sc.ball.dead(t_land, lx, ly)
            self.finish(t_land, ["out_of_bounds"])
            return
        if k.short:  # it hits the ground in front of the zone
            t = t_land + 0.7
            sc.ball.loose(t_land, t, (lx, ly), (lx, ly + 2.0))
            sc.ball.dead(t, lx, ly + 2.0)
            self.finish(t_land + 0.4, ["short_kick"])
            return
        # A touchback: into the end zone in the air, or from the landing zone on the roll. The
        # returner gets out of its way.
        rolled = k.spot == self.rule.zone_touchback and self.rule.zone_touchback \
            != self.rule.end_zone_touchback
        start = min(ly, 98.5) if rolled else max(ly, 100.4)
        end = max(start + 3.0, 101.5) if rolled else min(109.0, start + 2.0)
        t = t_land + (end - start) / 4.5
        rm.then(self.t_kick, PT, lx + (3.0 if lx < MID else -3.0), min(start, 100.0),
                cfg.speed.run)
        sc.ball.loose(t_land, t, (lx, ly), (lx, end))
        sc.ball.dead(t, lx, end)
        if rolled:  # it has touched down in play: they're off
            for i in range(1, 11):
                sc.movers[i].then(t_land, PT, sc.movers[i].last[0], 92.0, cfg.speed.burst)
            for i in range(13, 22):
                sc.movers[i].then(t_land, PT, sc.movers[i].last[0], 82.0, cfg.speed.run)
        self.finish(t, ["touchback"])

    def brought_out(self, lx: float, ly: float, t_land: float) -> None:
        """A return: everyone goes when he has it."""
        sc, cfg, k = self.sc, self.cfg, self.k
        mv = sc.movers
        t_catch = self.settle(mv[11], lx, ly, self.t_kick, t_land)
        if t_catch > t_land:  # he can't get there: it comes down and he picks it up
            sc.ball.loose(t_land, t_catch, (lx, ly), (lx, ly))
        # The man who makes the tackle far upfield is the one who stayed home.
        tackler = self.index(k.tackler, 0)
        if tackler > 0 and not k.td and self.end_y() < COVER + 2.0:
            m = mv[tackler]
            m.hold(t_land)
            spot = (clamp_x(MID + (lx - MID) * 0.5 + self.u(-3.0, 3.0)), self.u(51.0, 56.0))
            m.go(*spot, cfg.speed.run)
            self.station[tackler] = spot
            self.safeties.append(tackler)
        cover = [i for i in range(1, 11) if i not in self.safeties]
        for i in cover:
            tx, ty = mv[i].last[0] * 0.6 + lx * 0.4, max(ly - 9.0, 74.0)
            mv[i].hold(t_land)
            mv[i].then(t_land, PT, tx, ty, cfg.speed.burst)
            mv[i].then(t_catch + 1.0, BALL, frac=cfg.speed.burst)
            mv[i].stop = 1.0 + 2.0 * self.rnd()
            self.lanes[i] = (tx, ty, t_land, cfg.speed.burst)
        # the other returner leads him out; the front gives ground and each takes a cover man
        lead = [(lx + (3.0 if lx < MID else -3.0), ly - 7.0)]
        front = [(mv[i].last[0] * 0.75 + lx * 0.25, mv[i].last[1] + 5.0) for i in range(13, 22)]
        self.set_up_return(list(range(12, 22)), lead + front, cover, t_land)
        sc.ball.hold(t_catch, 11)
        sc.event(t_catch, "catch")
        self.returned(11, t_catch, (lx, ly), cover)


def draw_snap(game: Game, play: Play, *, free_kick: bool, snap_no: int, ball_x: float | None
              ) -> dict[str, Any] | None:
    """The picture of the snap ``game`` just played: ``choreograph``, but for a dynamic kickoff
    this module's. ``free_kick``: the kick was the one after a safety (the old kind)."""
    setup, tr = game.setup, game.trace
    rule = game.fb.special.kickoff.dynamic
    dynamic = rule is not None and game.fb.special.kickoff.style == "dynamic" and not free_kick
    if tr is None or tr.kind != "kickoff" or not dynamic:
        return choreograph(tr, play, seed=setup.seed, key=setup.key, snap_no=snap_no,
                           ball_x=ball_x)
    assert rule is not None
    rnd = derive_random(setup.seed, "game", setup.key, "choreo", snap_no).random
    sc = Scene(load_choreo(), rnd, float(tr.yardline), MID)
    sc.tags = list(play.tags)
    DynamicKickoff(sc, tr, rule).draw()
    return sc.anim()
