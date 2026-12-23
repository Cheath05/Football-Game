"""Kicks drawn from their resolved ``Kick``: kickoffs and onside kicks, punts, field goals and
extra points. The kicking team is the offense (players 0-10) and kicks toward y = 110; the
receiving team returns toward y = 0. A spot on the receiving team's yard line r is at y = 100 - r.
"""

import math
from typing import Any

from cfbcoach.engine.choreo.scene import (
    BALL,
    BLOCK,
    MARK,
    PT,
    RUSH,
    WIDTH,
    Mover,
    Scene,
    clamp_x,
)
from cfbcoach.engine.lineup import Man, Roster
from cfbcoach.engine.resolve_special import Kick
from cfbcoach.engine.trace import Trace

MID = 26.65


def _unit(roster: Roster, first: list[Man | None], pool: list[Man], n: int) -> list[Man]:
    """``n`` different players: ``first`` (who the kick named), then ``pool``, then anyone."""
    out: list[Man] = []
    seen: set[int] = set()
    for m in [*first, *pool, *roster.men]:
        if m is None or m.out or id(m) in seen:
            continue
        out.append(m)
        seen.add(id(m))
        if len(out) == n:
            break
    for m in roster.men:  # a roster short of healthy men still fills the field
        if len(out) == n:
            break
        if id(m) not in seen:
            out.append(m)
            seen.add(id(m))
    return out


def _chart(roster: Roster, pos: str, n: int) -> list[Man]:
    return [m for m in roster.charts.get(pos, []) if not m.out][:n]


class Kicks:
    def __init__(self, sc: Scene, tr: Trace) -> None:
        self.sc = sc
        self.tr = tr
        self.cfg = sc.cfg
        self.rnd = sc.rnd
        self.los = float(tr.yardline)
        k = tr.kick
        assert k is not None
        self.k: Kick = k
        self.kicking = tr.rosters[tr.side]
        self.receiving = tr.rosters[1 - tr.side]
        self.t_kick = 0.0
        # the cover men's lanes after the kick: mover -> (x, y, from, frac), and who has been
        # scripted down his lane already
        self.lanes: dict[int, tuple[float, float, float, float]] = {}
        self.laned: set[int] = set()
        # the kicking team's safeties (the kicker or punter, and one more) and where they wait
        self.safeties: list[int] = []
        self.station: dict[int, tuple[float, float]] = {}

    def u(self, lo: float, hi: float) -> float:
        return lo + (hi - lo) * self.rnd()

    def place(self, men: list[Man], spots: list[tuple[float, float]], labels: list[str]) -> None:
        for m, (x, y), label in zip(men, spots, labels, strict=True):
            self.sc.add(m.id, label, x, y, m.speed)

    def index(self, man: Man | None, base: int) -> int:
        if man is None:
            return -1
        for i in range(base, base + 11):
            if self.sc.ids[i] == man.id:
                return i
        return -1

    def nearest(self, x: float, y: float, pool: range | list[int], t: float,
                skip: set[int]) -> int:
        best, bd = -1, math.inf
        for i in pool:
            if i in skip:
                continue
            px, py = self.sc.est(i, t, x, y)
            d = (px - x) ** 2 + (py - y) ** 2
            if d < bd:
                best, bd = i, d
        return best

    def finish(self, t: float, kinds: list[str] | None = None) -> None:
        for kind in kinds or []:
            self.sc.event(t, kind)
        self.sc.event(t + 0.3, "whistle")
        self.sc.end = t + 0.3

    def end_y(self) -> float:
        """Where the return ends (the receiving team's goal line is y = 0)."""
        k = self.k
        back = -k.foul.yards if k.foul is not None else 0
        return -2.0 if k.td else 100.0 - (k.spot + back)

    def lane(self, i: int, t: float) -> None:
        """Cover man ``i`` runs the lane he was sent down at the kick until ``t`` (scripted, so
        a later angle starts from where he got to)."""
        if i in self.laned or i not in self.lanes:
            return
        self.laned.add(i)
        m = self.sc.movers[i]
        tx, ty, t0, frac = self.lanes[i]
        m.hold(t0)
        x, y = m.last
        d = math.hypot(tx - x, ty - y)
        reach = m.v * frac * max(0.0, t - m.end)
        k = min(1.0, reach / d) if d > 1e-6 else 0.0
        m.go_by(x + (tx - x) * k, y + (ty - y) * k, t)

    def hang_back(self, men: list[int], t0: float, lx: float, depth: tuple[float, float],
                  base: float) -> None:
        """The kicking team's safeties: from ``t0`` they jog to ``depth`` yards past ``base``,
        shaded toward the ball (the second a few yards to one side), and wait there."""
        cfg = self.cfg
        lo, hi = depth
        sx = MID + (lx - MID) * 0.5
        sy = base + self.u(lo, hi)
        side = 1.0 if sx < MID else -1.0
        for n, i in enumerate(men):
            x = clamp_x(sx + (side * self.u(7.0, 11.0) if n else 0.0))
            y = sy + (self.u(-3.0, 3.0) if n else 0.0)
            m = self.sc.movers[i]
            m.hold(t0)
            m.go(x, y, cfg.speed.run)
            self.station[i] = (x, y)
        self.safeties = list(men)

    def shadow(self, s: int, r: int, spot: tuple[float, float], t_hit: float) -> None:
        """Safety ``s`` mirrors returner ``r`` from where he waits (shading across with him,
        giving ground to keep his cushion) until he has to go to be at ``spot`` by ``t_hit``."""
        sc, c = self.sc, self.cfg.kick
        m, rm = sc.movers[s], sc.movers[r]
        hx = self.station[s][0]
        frac = self.cfg.speed.burst
        for _ in range(80):
            t = m.end + c.shadow
            rx, ry = rm.at(t)
            sx, sy = m.last
            x = clamp_x(hx + 0.6 * (rx - hx))
            y = min(sy, ry - c.cushion)
            if t + math.hypot(spot[0] - x, spot[1] - y) / (m.v * frac) >= t_hit - 0.1:
                break
            m.go_by(x, y, t)

    def daylight(self, x: float, y: float, d: int, t: float, others: list[int]) -> float:
        """Where across the field the returner at (x, y) cuts to get by ``d``: away from him,
        toward the open grass (the fewest of ``others`` in front of him). Returns the x."""
        sc = self.sc
        lo, hi = self.cfg.kick.cut
        dx, _ = sc.est(d, t, x, y)
        away = -1.0 if dx > x else 1.0
        best, score = x, -math.inf
        ahead = [sc.est(o, t, x, y) for o in others]
        for k in (lo, 0.5 * (lo + hi), hi):
            for sign in (away, -away):
                nx = x + sign * k
                if nx < 2.0 or nx > WIDTH - 2.0:
                    continue
                room = min((math.hypot(nx - px, y - 5.0 - py) for px, py in ahead), default=8.0)
                v = min(room, 8.0) - (1.5 if sign != away else 0.0) - 0.15 * k
                if v > score:
                    best, score = nx, v
        return best

    def ret(self, r: int, t_catch: float, start: tuple[float, float], end_y: float,
            td: bool, tackler: int, cover: list[int]) -> float:
        """Returner ``r`` brings it back from ``start`` to ``end_y`` (toward y = 0): he gets by a
        cover man or two on a long one (each misses him), cutting away from each to daylight,
        and past any safety he outruns (he takes his angle and is a step late); the tackler
        takes his angle to meet him there. Returns the tackle's (or the touchdown's) time."""
        sc, cfg = self.sc, self.cfg
        mv = sc.movers
        m = mv[r]
        m.hold(t_catch)
        frac = cfg.speed.burst
        x, y = start
        length = y - end_y
        beat = 0 if length < 25 else 1 if length < 45 else 2
        m.go(clamp_x(x + self.u(-2.0, 2.0)), y - min(6.0, length * 0.2), cfg.speed.run)
        x, y = m.last
        # who he gets by, in the order he meets them: (y, mover, a safety)
        span = min(length, 30.0)
        obstacles: list[tuple[float, int, bool]] = [
            (start[1] - span * (b + 1) / (beat + 1), -1, False) for b in range(beat)]
        for s in self.safeties:
            sy = self.station[s][1]
            if s != tackler and (td or end_y < sy - 1.5):
                obstacles.append((sy - 1.0, s, True))
        obstacles.sort(key=lambda o: -o[0])
        used = {tackler, *self.safeties}
        beaten: set[int] = set()
        chasers = [c for c in cover if c != tackler] + self.safeties
        for py, d, safety in obstacles:
            py = min(py, y - 1.0)
            if py <= end_y + 1.0:
                continue
            t_est = m.end + m.time_to(x, py, frac)
            if d < 0:
                d = self.nearest(x, py, cover, t_est, used)
                if d < 0:
                    continue
                used.add(d)
                self.lane(d, t_catch)
            others = [o for o in chasers if o != d]
            nx = self.daylight(x, py, d, t_est, others)
            t_meet = m.go(nx, py, frac)
            dx, _ = sc.est(d, t_meet, nx, py)
            side = 1.0 if dx >= nx else -1.0
            got = math.inf
            if not safety:  # he gets there and misses: on the ground
                got = sc.angle(d, nx + side * 0.6, py - 0.3, t_meet, on=r)
                if got <= t_meet + 0.25:
                    sc.hit(got, "broken_tackle", d, r, "missed tackle", fall=False,
                           down_for=cfg.down.missed)
            if got > t_meet + 0.25:  # he never gets a clean shot: a step late, he gives chase
                spot = (nx + side * 1.3, py + 0.8)
                if safety:
                    self.shadow(d, r, spot, t_meet + 0.15)
                got = sc.angle(d, spot[0], spot[1], t_meet + 0.15, on=r)
            mv[d].hold(got + 0.2)
            mv[d].then(got + 0.2, BALL, frac=cfg.speed.burst if safety else cfg.speed.run)
            beaten.add(d)
            x, y = nx, py
        ex = clamp_x(x + self.u(-4.0, 4.0))
        t = m.go(ex, end_y, frac)
        for s in self.safeties:  # the ones he never got to close in on him
            if s != tackler and s not in beaten:
                mv[s].then(t_catch, BALL, frac=cfg.speed.run)
                mv[s].stop = 3.0
        if td or tackler < 0:
            return t
        tm = mv[tackler]
        if tackler in self.safeties:
            sx, sy = tm.last
        else:
            self.lane(tackler, t_catch)
            sx, sy = sc.est(tackler, max(t_catch, t - 0.6), ex, end_y)
        vx, vy = sx - ex, sy - end_y
        n = math.hypot(vx, vy) or 1.0
        spot = (ex + vx / n * 0.7, end_y + vy / n * 0.7)
        if tackler in self.safeties:
            self.shadow(tackler, r, spot, t)
        got = sc.angle(tackler, spot[0], spot[1], t, on=r)
        if got > t:  # the returner runs on till he's caught
            m.wp[-1] = (got, m.wp[-1][1], m.wp[-1][2])
            t = got
        tm.hold(t + 0.5)
        return t

    def loose(self, t: float, x: float, y: float, recovered_by_kicking: bool,
              skip: set[int]) -> float:
        """A loose ball at (x, y) from ``t``: the nearest man of the side that gets it falls on
        it. Returns when."""
        sc = self.sc
        spot = (clamp_x(x + self.u(-1.5, 1.5)), y + self.u(-1.5, 1.5))
        sc.event(t, "fumble")
        sc.ball.loose(t, t + 0.7, (x, y), spot)
        pool = range(0, 11) if recovered_by_kicking else range(11, 22)
        r = self.nearest(spot[0], spot[1], pool, t, skip)
        got = sc.movers[r].go_by(spot[0], spot[1], t + 0.8)
        sc.ball.hold(got, r)
        sc.event(got, "recovery")
        sc.movers[r].hold(got + 0.5)
        return got

    def settle(self, rm: Mover, lx: float, ly: float, t_kick: float, t_land: float) -> float:
        """The returner gets most of the way under the ball at a run, drifts the rest with his
        eyes on it, and comes forward from a step behind to catch it as it lands. Returns when
        he has it."""
        cfg = self.cfg
        rm.hold(t_kick)
        x, y = rm.last
        ux, uy = lx + self.u(-0.6, 0.6), min(109.0, ly + 1.0)
        ready = t_land - 0.3
        if rm.end + rm.time_to(ux, uy, cfg.speed.run) < ready - 0.5:  # time to spare
            rm.go(x + (ux - x) * 0.6, y + (uy - y) * 0.6, cfg.speed.run)
        rm.go_by(ux, uy, ready)
        return rm.go_by(lx, ly, t_land)

    def set_up_return(self, blockers: list[int], spots: list[tuple[float, float]],
                      cover: list[int], start: float) -> None:
        """Return blockers fall back from ``start`` to their ``spots``, timed to be there as the
        coverage is (looking over their shoulders, not standing and waiting); each takes the
        cover man (paired across the field, left to right) as he arrives, and stays on him,
        between him and the ball."""
        sc, cfg = self.sc, self.cfg
        mv = sc.movers
        free = sorted(cover, key=lambda c: mv[c].last[0])
        order = sorted(range(len(blockers)), key=lambda j: spots[j][0])
        for n, j in enumerate(order):
            i = blockers[j]
            x, y = clamp_x(spots[j][0]), spots[j][1]
            m = mv[i]
            m.hold(start)
            if not free:  # a man over: he leads the return
                m.then(m.go(x, y, cfg.speed.run), BALL, frac=cfg.speed.run)
                m.stop = 4.0
                continue
            c = free[min(len(free) - 1, n * len(free) // len(blockers))]
            free.remove(c)
            cx, cy = mv[c].last
            t_arrive = start + math.hypot(x - cx, y - cy) / (mv[c].v * cfg.speed.burst)
            # no slower than a jog, no faster than a run
            sx, sy = m.last
            far = math.hypot(x - sx, y - sy)
            t_set = m.go_by(x, y, min(max(t_arrive - 0.6, m.end + far / (m.v * cfg.speed.run)),
                                      m.end + far / 2.5))
            m.then(t_set, BLOCK, c, frac=cfg.speed.run)

    def second_safety(self, default: int, first_y: float) -> int:
        """Who hangs back with the kicker: ``default``, or the man who makes the tackle when
        the return gets that far."""
        k = self.k
        tackler = self.index(k.tackler, 0)
        if tackler > 0 and not k.td and self.end_y() < first_y + 4.0:
            return tackler
        return default

    def describe(self, kind: str, contact: float, land: float, p0: tuple[float, float, float],
                 p1: tuple[float, float, float], **phases: float) -> None:
        """The kick's phases and flight for the viewer (Anim.kick): its height between
        ``contact`` and ``land`` is h0 + (h1 - h0) k + gravity / 2 (t - contact) (land - t)."""
        g = self.cfg.ball.gravity
        span = max(1e-6, land - contact)
        t_top = min(land, max(contact, 0.5 * (contact + land) + (p1[2] - p0[2]) / (g * span)))
        k = (t_top - contact) / span
        top = p0[2] + (p1[2] - p0[2]) * k + 0.5 * g * (t_top - contact) * (land - t_top)
        out: dict[str, Any] = {"kind": kind}
        out.update({key: round(v, 2) for key, v in phases.items()})
        out.update({"contact": round(contact, 2), "land": round(land, 2),
                    "from": [round(v, 2) for v in p0], "to": [round(v, 2) for v in p1],
                    "apex": [round(t_top, 2), round(top, 2)], "gravity": g})
        self.sc.kick = out

    # --- kickoffs ---------------------------------------------------------------------------------

    def kickoff(self, onside: bool) -> None:
        sc, cfg, k, los = self.sc, self.cfg, self.k, self.los
        kick_men = _unit(self.kicking, [k.kicker, k.tackler], self.kicking.coverage, 11)
        kx = [4.0, 9.0, 14.0, 19.0, 23.5, 30.0, 34.5, 39.5, 44.5, 49.5]
        self.place(kick_men, [(MID - 1.0, los - 7.0)] + [(x, los - 1.0) for x in kx],
                   ["K"] + ["KC"] * 10)
        returner = k.returner or self.receiving.kr
        recv = _unit(self.receiving, [returner], self.receiving.coverage, 11)
        deep = min(106.0, los + 62.0)
        spots = [(MID, deep), (8.0, los + 12.0), (17.0, los + 11.0), (MID, los + 11.0),
                 (36.0, los + 11.0), (45.0, los + 12.0), (15.0, los + 25.0), (MID, los + 26.0),
                 (38.0, los + 25.0), (20.0, min(104.0, los + 42.0)),
                 (33.0, min(104.0, los + 42.0))]
        self.place(recv, spots, ["KR"] + ["KR-B"] * 10)
        mv = sc.movers
        sc.ball.dead(0.0, MID, los, 0.2)
        t_kick = mv[0].go_by(MID - 0.3, los - 0.4, 0.9)
        self.t_kick = t_kick
        t_plant = t_kick - cfg.kick.plant
        sc.event(0.0, "snap")
        sc.event(t_plant, "plant", who=0)
        sc.event(t_kick, "kick", "onside kick" if onside else None, who=0)
        for i in range(1, 22):  # everyone else is set till it's kicked
            mv[i].calm = t_kick - 0.1
        if onside:
            land = (clamp_x(MID + self.u(-10.0, 10.0)), los + float(k.distance))
            t_land = t_kick + 1.2
            sc.ball.loose(t_kick, t_land, (MID, los), land)
            self.describe("onside", t_kick, t_land, (MID, los, 0.3), (land[0], land[1], 0.15),
                          snap=0.0, plant=t_plant)
            pool = range(1, 11) if k.recovered else range(12, 22)
            for i in range(1, 11):
                mv[i].then(t_kick, PT, land[0] + self.u(-3, 3), land[1] + self.u(-2, 2),
                           cfg.speed.burst)
            for i in range(12, 22):
                mv[i].then(t_kick, PT, land[0] + self.u(-3, 3), land[1] + self.u(-2, 2),
                           cfg.speed.burst)
                mv[i].near = 1.0 + 2.0 * self.rnd()
            mv[11].then(t_kick, PT, MID, los + 20.0, cfg.speed.run)
            r = self.nearest(land[0], land[1], pool, 0.0, set())
            got = mv[r].go_by(land[0], land[1], t_land + 0.1)
            sc.ball.hold(got, r)
            sc.event(got, "recovery")
            mv[r].hold(got + 0.5)
            self.finish(got)
            return
        ly = los + float(k.distance)
        lx = (53.0 if self.rnd() < 0.5 else 0.3) if k.oob else clamp_x(MID + self.u(-9.0, 9.0))
        ly = min(109.5, ly)
        a, b = cfg.kick.kickoff_hang
        t_land = t_kick + a + b * k.distance
        h_catch = 0.1 if k.oob else 1.2
        sc.ball.fly(t_kick, t_land, (MID, los, 0.3), (lx, ly, h_catch))
        self.describe("kickoff", t_kick, t_land, (MID, los, 0.3), (lx, ly, h_catch), snap=0.0,
                      plant=t_plant)
        r_i = 11
        rm = mv[r_i]
        # the kicker and one more hang back as safeties; the rest cover
        lo, hi = cfg.kick.kicker_safety
        first_y = los + 0.5 * (lo + hi)
        self.hang_back([0, self.second_safety(5, first_y)], t_kick + 0.2, lx,
                       cfg.kick.kicker_safety, los)
        cover = [i for i in range(1, 11) if i not in self.safeties]
        for i in cover:
            tx, ty = mv[i].last[0] * 0.6 + lx * 0.4, ly - 6.0
            mv[i].then(t_kick, PT, tx, ty, cfg.speed.burst)
            mv[i].then(t_land, BALL, frac=cfg.speed.burst)
            mv[i].stop = 1.0 + 2.0 * self.rnd()
            self.lanes[i] = (tx, ty, t_kick, cfg.speed.burst)
        # the return forms from the kick: the front line falls back into a wall, the middle three
        # into a wedge, the two deep men in front of the returner; each takes a cover man as he
        # arrives
        wall = [(lx + dx, ly - 17.0) for dx in (-10.0, -5.0, 0.0, 5.0, 10.0)] + \
            [(lx + dx, ly - 11.0) for dx in (-4.0, 0.0, 4.0)] + \
            [(lx + dx, ly - 6.0) for dx in (-2.5, 2.5)]
        self.set_up_return(list(range(12, 22)), wall, cover, t_kick)
        if k.oob:
            rm.then(t_kick, PT, MID, ly - 3.0, cfg.speed.run)
            sc.ball.dead(t_land, lx, ly)
            self.finish(t_land, ["out_of_bounds"])
            return
        t_catch = self.settle(rm, lx, ly, t_kick, t_land)
        if t_catch > t_land:  # he can't get there: it lands and he picks it up
            sc.ball.loose(t_land, t_catch, (lx, ly), (lx, ly))
        sc.ball.hold(t_catch, r_i)
        sc.event(t_catch, "catch")
        if k.touchback:
            rm.go(lx, max(ly, 101.0), cfg.speed.jog)
            self.finish(rm.end, ["touchback"])
            return
        if k.fair_catch:
            rm.hold(t_catch + 0.3)
            self.finish(t_catch, ["fair_catch"])
            return
        self.returned(r_i, t_catch, (lx, ly), cover)

    def returned(self, r_i: int, t_catch: float, start: tuple[float, float],
                 cover: list[int]) -> None:
        sc, k = self.sc, self.k
        end_y = self.end_y()
        tackler = self.index(k.tackler, 0)
        t = self.ret(r_i, t_catch, start, end_y, k.td, tackler, cover)
        if k.foul is not None:
            sc.event(t_catch + 1.0, "flag", k.foul.penalty.name)
        if k.td:
            self.finish(t, ["td"])
            return
        if tackler >= 0:
            sc.hit(t, "tackle", tackler, r_i, down_for=self.cfg.down.tackler)
        else:
            sc.event(t, "tackle", who=r_i)
            sc.ground(r_i, t + 0.15)
        if k.fumble:
            x, y = sc.movers[r_i].last
            got = self.loose(t, x, y, k.recovered, {r_i, tackler})
            self.finish(got)
            return
        self.finish(t)

    # --- punts ------------------------------------------------------------------------------------

    def punt(self) -> None:
        sc, cfg, k, los = self.sc, self.cfg, self.k, self.los
        bx = sc.bx
        ls = _chart(self.kicking, "LS", 1) or _chart(self.kicking, "C", 1)
        line = _chart(self.kicking, "OG", 2) + _chart(self.kicking, "OT", 2) + \
            _chart(self.kicking, "TE", 2)
        kick_men = _unit(self.kicking, [k.kicker, *ls, k.tackler],
                         line + list(self.kicking.coverage), 11)
        pd = cfg.kick.punt_depth
        spots = [(bx, los - pd), (bx, los - 0.6), (bx - 1.6, los - 0.7), (bx + 1.6, los - 0.7),
                 (bx - 3.2, los - 0.8), (bx + 3.2, los - 0.8), (bx - 4.8, los - 1.0),
                 (bx + 4.8, los - 1.0), (bx, los - 5.5), (3.5, los - 1.0), (49.8, los - 1.0)]
        # the named tackler covers as a gunner
        self.place(kick_men, spots, ["P", "LS", "G", "G", "T", "T", "W", "W", "PP", "GUN", "GUN"])
        returner = k.returner or self.receiving.pr
        recv = _unit(self.receiving, [returner], self.receiving.coverage, 11)
        deep = min(105.0, los + 40.0)
        rs = [(MID, deep), (bx - 4.0, los + 1.0), (bx - 1.5, los + 1.0), (bx + 1.5, los + 1.0),
              (bx + 4.0, los + 1.0), (bx - 6.5, los + 1.2), (bx + 6.5, los + 1.2),
              (4.5, los + 1.5), (49.0, los + 1.5), (bx - 4.0, los + 9.0), (bx + 4.0, los + 9.0)]
        self.place(recv, rs, ["PR"] + ["PR-B"] * 10)
        mv = sc.movers
        sc.event(0.0, "snap")
        sc.ball.fly(0.0, 0.75, (bx, los, 0.3), (bx, los - pd, 1.0))
        sc.ball.hold(0.75, 0)
        t_punt = mv[0].go_by(bx, los - pd + 1.5, cfg.kick.punt_at)
        self.t_kick = t_punt
        t_drop = t_punt - cfg.kick.drop
        t_plant = t_punt - cfg.kick.plant
        for i in range(1, 9):
            x, y = mv[i].last
            d = self.nearest(x, y + 1.5, range(12, 18), 0.0, set())
            mv[i].then(0.0, BLOCK, d, frac=cfg.speed.run)
        mv[0].calm = t_punt + 0.2
        for i in range(12, 18):  # the front rushes or holds up the line
            mv[i].due = t_punt
            mv[i].then(0.0, RUSH, mv[i].last[0], los - 2.5, 0.7)
        for i, g in ((18, 9), (19, 10)):  # the jammers ride the gunners down the field
            mv[i].then(0.0, MARK, g, 1.2, cfg.speed.burst)
            mv[i].then(t_punt + 1.2, BLOCK, g, frac=cfg.speed.burst)
        # he drops it to his foot: it falls from his hands to his knee as the foot comes through
        dx, dy = mv[0].at(t_drop)
        foot = (bx, los - pd + 1.5, 0.5)
        sc.ball.fly(t_drop, t_punt, (dx, dy, cfg.ball.hand_height), foot)
        sc.event(t_drop, "drop", who=0)
        sc.event(t_plant, "plant", who=0)
        if k.blocked:
            self.describe("punt", t_punt, t_punt, foot, foot, snap=0.0, caught=0.75, drop=t_drop,
                          plant=t_plant, blocked=t_punt)
            self.blocked_punt(t_punt)
            return
        sc.event(t_punt, "punt", who=0)
        to = 100.0 - k.spot
        if k.touchback:
            ly = min(108.0, 100.0 + self.u(1.0, 8.0))
        elif k.fair_catch or k.muff or k.downed:
            ly = to
        else:
            back = -k.foul.yards if k.foul is not None else 0
            ly = float(k.ret) if k.td else to - back + k.ret
            ly = min(99.5, ly)
        lx = clamp_x(MID + self.u(-10.0, 10.0))
        a, b = cfg.kick.punt_hang
        t_land = t_punt + a + b * max(15.0, ly - (los - pd))
        if k.downed:  # it lands short, bounces and is downed
            short = (lx, ly - self.u(1.0, 5.0))
            end3 = (short[0], short[1], 0.2)
            sc.ball.fly(t_punt, t_land, foot, end3)
            sc.ball.loose(t_land, t_land + 1.2, short, (lx, ly))
        else:
            end3 = (lx, ly, 1.2)
            sc.ball.fly(t_punt, t_land, foot, end3)
        self.describe("punt", t_punt, t_land, foot, end3, snap=0.0, caught=0.75, drop=t_drop,
                      plant=t_plant)
        # the punter and his personal protector hang back as safeties; the rest cover
        lo, hi = cfg.kick.punter_safety
        first_y = los + 0.5 * (lo + hi)
        self.hang_back([0, self.second_safety(8, first_y)], t_punt + 0.2, lx,
                       cfg.kick.punter_safety, los)
        cover = [i for i in range(1, 11) if i not in self.safeties]
        for i in cover:
            if i < 9:
                tx, ty = mv[i].last[0] * 0.5 + lx * 0.5, ly - 6.0
                mv[i].then(t_punt + 0.3, PT, tx, ty, cfg.speed.run)
                self.lanes[i] = (tx, ty, t_punt + 0.3, cfg.speed.run)
            mv[i].then(t_land, BALL, frac=cfg.speed.burst)
            mv[i].stop = 1.0 + 2.0 * self.rnd()
            mv[i].near = 1.0 + 2.0 * self.rnd()
        for i in (9, 10):  # the gunners fly
            if i in self.safeties:
                continue
            tx, ty = lx + (i - 9.5) * 4.0, ly - 3.0
            mv[i].then(0.0, PT, tx, ty, cfg.speed.burst)
            self.lanes[i] = (tx, ty, 0.0, cfg.speed.burst)
        # the front peels back from the punt into a wall, the two deep men in front of the
        # returner; each takes a cover man as he comes
        if not (k.fair_catch or k.touchback or k.downed or k.muff):
            wall = [(lx + dx, ly - 13.0) for dx in (-9.0, -4.5, 0.0, 4.5, 9.0)] + \
                [(lx - 14.0, ly - 9.0), (lx + 3.0, ly - 6.0), (lx - 3.0, ly - 6.0)]
            self.set_up_return([12, 13, 14, 15, 16, 17, 20, 21], wall,
                               [i for i in range(1, 9) if i in cover], t_punt + 0.2)
        else:
            for i in (12, 13, 14, 15, 16, 17, 20, 21):
                x, y = mv[i].last
                mv[i].then(t_punt + 0.2, PT, x, min(ly - 12.0, y + 20.0), cfg.speed.run)
        rm = mv[11]
        if k.touchback:
            rm.then(t_punt, PT, MID, 97.0, cfg.speed.jog)
            sc.ball.loose(t_land, t_land + 0.8, (lx, ly), (lx, min(109.0, ly + 2.0)))
            sc.ball.dead(t_land + 0.8, lx, min(109.0, ly + 2.0))
            self.finish(t_land + 0.5, ["touchback"])
            return
        if k.downed:
            rm.then(t_punt, PT, MID, ly + 8.0, cfg.speed.jog)
            g = self.nearest(lx, ly, cover, t_land, set())
            got = mv[g].go_by(lx, ly - 0.5, t_land + 1.2)
            mv[g].hold(got + 0.5)
            sc.ball.dead(t_land + 1.2, lx, ly)
            for i in cover:  # they gather round it
                mv[i].stop = 2.0 + 2.5 * self.rnd()
            self.finish(max(got, t_land + 1.2), ["downed"])
            return
        t_catch = self.settle(rm, lx, ly, t_punt, t_land)
        if t_catch > t_land:
            sc.ball.loose(t_land, t_catch, (lx, ly), (lx, ly))
        if k.muff:
            sc.event(t_land, "muff")
            got = self.loose(t_land, lx, ly, k.recovered, {11})
            self.finish(got)
            return
        sc.ball.hold(t_catch, 11)
        sc.event(t_catch, "catch")
        if k.fair_catch:
            rm.hold(t_catch + 0.3)
            self.finish(t_catch, ["fair_catch"])
            return
        self.returned(11, t_catch, (lx, ly), cover)

    def blocked_punt(self, t_punt: float) -> None:
        sc, cfg, k = self.sc, self.cfg, self.k
        mv = sc.movers
        bx = sc.bx
        px, py = mv[0].last
        b = self.nearest(px, py, range(12, 19), 0.0, set())
        mv[b].go_by(px + 0.8, py + 1.2, t_punt)
        mv[b].hold(t_punt + 0.3)
        sc.event(t_punt, "blocked")
        spot_y = 100.0 - k.spot if not k.td else py - 3.0
        spot = (clamp_x(bx + self.u(-4.0, 4.0)), max(-8.0, spot_y))
        sc.ball.loose(t_punt, t_punt + 1.2, (px, py + 1.0), spot)
        pool = range(1, 11) if k.recovered else range(12, 22)
        r = self.nearest(spot[0], spot[1], pool, t_punt, {b})
        got = mv[r].go_by(spot[0], spot[1], t_punt + 1.3)
        sc.ball.hold(got, r)
        sc.event(got, "recovery")
        for i in range(22):
            if i not in (0, b, r):
                mv[i].then(t_punt + 0.2, BALL, frac=cfg.speed.run)
        if k.td:
            t = mv[r].go(spot[0], min(spot[1], -2.0), cfg.speed.burst)
            self.finish(t, ["td"])
            return
        mv[r].hold(got + 0.5)
        self.finish(got)

    # --- field goals and extra points -------------------------------------------------------------

    def place_kick(self, xp: bool) -> None:
        sc, cfg, k, los = self.sc, self.cfg, self.k, self.los
        bx = sc.bx
        holder = _chart(self.kicking, "P", 1)
        ls = _chart(self.kicking, "LS", 1) or _chart(self.kicking, "C", 1)
        line = _chart(self.kicking, "OG", 2) + _chart(self.kicking, "OT", 2) + \
            _chart(self.kicking, "TE", 3) + _chart(self.kicking, "OT", 3)[2:]
        kick_men = _unit(self.kicking, [k.kicker, *holder, *ls], line, 11)
        hd = cfg.kick.hold_depth
        spots = [(bx - 1.8, los - hd - 2.2), (bx, los - hd), (bx, los - 0.6),
                 (bx - 1.6, los - 0.7), (bx + 1.6, los - 0.7), (bx - 3.2, los - 0.8),
                 (bx + 3.2, los - 0.8), (bx - 4.8, los - 1.0), (bx + 4.8, los - 1.0),
                 (bx - 6.0, los - 1.8), (bx + 6.0, los - 1.8)]
        self.place(kick_men, spots, ["K", "H", "LS", "G", "G", "T", "T", "TE", "TE", "W", "W"])
        d = self.receiving
        block = _unit(d, [], _chart(d, "DT", 3) + _chart(d, "EDGE", 2) + _chart(d, "LB", 3)
                      + _chart(d, "CB", 2) + _chart(d, "S", 2), 11)
        deep = min(108.0, los + 14.0)
        rs = [(bx - 0.8, los + 1.0), (bx + 0.8, los + 1.0), (bx - 2.4, los + 1.0),
              (bx + 2.4, los + 1.0), (bx - 4.0, los + 1.0), (bx + 4.0, los + 1.0),
              (bx - 5.6, los + 1.2), (bx + 5.6, los + 1.2), (bx - 7.5, los + 1.5),
              (bx + 7.5, los + 1.5), (MID, deep)]
        self.place(block, rs, ["DL"] * 8 + ["CB", "CB", "S"])
        mv = sc.movers
        sc.event(0.0, "snap")
        t_hold = 0.4 + cfg.kick.set
        # the snap reaches the holder's hands and he puts it down on its point
        sc.ball.fly(0.0, 0.4, (bx, los, 0.3), (bx, los - hd, 0.6))
        sc.ball.fly(0.4, t_hold, (bx, los - hd, 0.6), (bx, los - hd, 0.3))
        sc.ball.dead(t_hold, bx, los - hd, 0.3)
        sc.event(t_hold, "hold", who=1)
        t_kick = mv[0].go_by(bx - 0.4, los - hd - 0.6, cfg.kick.kick_at)
        t_plant = t_kick - cfg.kick.plant
        kind_name = "xp" if xp else "fg"
        p0 = (bx, los - hd, 0.3)
        for i in range(2, 11):
            x, y = mv[i].last
            mv[i].then(0.0, BLOCK, self.nearest(x, y + 1.5, range(11, 21), 0.0, set()),
                       frac=cfg.speed.run)
            if not k.blocked:  # it's away: they release and cover, in case it's short
                off = t_kick + 0.3 + 0.4 * self.rnd()
                mv[i].then(off, PT, x + (MID - x) * 0.3 + self.u(-3.0, 3.0),
                           los + self.u(9.0, 15.0), 0.42)
        for i in range(11, 21):
            x, y = mv[i].last
            mv[i].due = t_kick + 0.2
            mv[i].then(0.0, RUSH, x * 0.6 + bx * 0.4, los - 2.6, 0.7)
            if not k.blocked:  # they turn and jog back, watching it
                mv[i].then(t_kick + 0.4 + 0.4 * self.rnd(), PT, x + self.u(-2.0, 2.0),
                           los + self.u(9.0, 15.0), 0.42)
        mv[21].then(t_kick, PT, MID, min(108.0, los + 24.0), cfg.speed.jog)
        mv[0].calm = t_kick + 0.6
        mv[1].calm = math.inf  # the holder stays down on his knee
        sc.event(t_plant, "plant", who=0)
        sc.event(t_kick, "kick", who=0)
        if k.blocked:
            b = self.nearest(bx, los - 3.0, range(11, 19), 0.0, set())
            hit = (bx + self.u(-0.8, 0.8), los - 3.5)
            got = mv[b].go_by(hit[0], hit[1] + 0.6, t_kick + 0.15)
            mv[b].hold(got + 0.3)
            sc.ball.fly(t_kick, t_kick + 0.15, p0, (hit[0], hit[1], 2.0))
            self.describe(kind_name, t_kick, t_kick + 0.15, p0, (hit[0], hit[1], 2.0), snap=0.0,
                          caught=0.4, hold=t_hold, plant=t_plant, blocked=t_kick + 0.15)
            sc.event(t_kick + 0.15, "blocked")
            if xp:
                rest = (clamp_x(hit[0] + self.u(-5.0, 5.0)), los - hd - self.u(2.0, 6.0))
                sc.ball.loose(t_kick + 0.15, t_kick + 1.3, hit, rest)
                sc.ball.dead(t_kick + 1.3, *rest)
                self.finish(t_kick + 1.3)
                return
            spot_y = 100.0 - k.spot if not k.td else hit[1] - 4.0
            spot = (clamp_x(hit[0] + self.u(-5.0, 5.0)), spot_y)
            sc.ball.loose(t_kick + 0.15, t_kick + 1.3, hit, spot)
            r = self.nearest(spot[0], spot[1], range(11, 22), t_kick, {b})
            got = mv[r].go_by(spot[0], spot[1], t_kick + 1.4)
            sc.ball.hold(got, r)
            sc.event(got, "recovery")
            for i in range(11):
                mv[i].then(t_kick + 0.3, BALL, frac=cfg.speed.run)
            if k.td:
                t = mv[r].go(spot[0], -2.0, cfg.speed.burst)
                self.finish(t, ["td"])
                return
            mv[r].hold(got + 0.5)
            self.finish(got)
            return
        a, b2 = cfg.kick.fg_hang
        dist = 110.0 - (los - hd)
        t_end = t_kick + a + b2 * dist
        if k.made:
            end = (MID + self.u(-2.4, 2.4), 110.0, 6.0 + 0.04 * dist)
            kind = "good"
        elif self.rnd() < 0.8:
            side = 1.0 if self.rnd() < 0.5 else -1.0
            end = (MID + side * self.u(3.6, 6.5), 110.0, 4.0 + 0.04 * dist)
            kind = "no_good"
        else:
            end = (MID + self.u(-3.0, 3.0), 100.0 + self.u(2.0, 8.0), 0.2)
            kind = "no_good"
        sc.ball.fly(t_kick, t_end, p0, end)
        self.describe(kind_name, t_kick, t_end, p0, end, snap=0.0, caught=0.4, hold=t_hold,
                      plant=t_plant)
        if end[2] < 1.0:  # short: it lands in the end zone
            sc.ball.dead(t_end, end[0], end[1], end[2])
            self.finish(t_end, [kind])
            return
        # over the end line (between the uprights or wide): it carries on past the posts and drops
        vx = (end[0] - bx) / (t_end - t_kick)
        beyond = (end[0] + vx * 0.35, end[1] + 3.0, 0.4)
        sc.ball.fly(t_end, t_end + 0.35, end, beyond)
        sc.ball.dead(t_end + 0.35, *beyond)
        sc.event(t_end, kind)
        self.finish(t_end + 0.35)

    def draw(self) -> None:
        kind = self.tr.kind
        if kind in ("kickoff", "onside"):
            self.kickoff(kind == "onside")
        elif kind == "punt":
            self.punt()
        else:
            self.place_kick(kind == "xp")


def draw_kick(sc: Scene, tr: Trace) -> dict[str, Any]:
    Kicks(sc, tr).draw()
    return sc.anim()
