"""Kicks drawn from their resolved ``Kick``: kickoffs and onside kicks, punts, field goals and
extra points. The kicking team is the offense (players 0-10) and kicks toward y = 110; the
receiving team returns toward y = 0. A spot on the receiving team's yard line r is at y = 100 - r.
"""

import math
from typing import Any

from cfbcoach.engine.choreo.scene import BALL, MARK, PT, STAY, Mover, Scene, clamp_x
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
            px, py = self.sc.movers[i].at(t) if self.sc.movers[i].end >= t else \
                self.sc.movers[i].last
            d = (px - x) ** 2 + (py - y) ** 2
            if d < bd:
                best, bd = i, d
        return best

    def finish(self, t: float, kinds: list[str] | None = None) -> None:
        for kind in kinds or []:
            self.sc.event(t, kind)
        self.sc.event(t + 0.3, "whistle")
        self.sc.end = t + 0.3

    def ret(self, r: int, t_catch: float, start: tuple[float, float], end_y: float,
            td: bool, tackler: int, cover: list[int]) -> float:
        """Returner ``r`` brings it back from ``start`` to ``end_y`` (toward y = 0), past a
        cover man or two on a long one; the tackler meets him there. Returns the tackle's (or
        the touchdown's) time."""
        sc, cfg = self.sc, self.cfg
        m = sc.movers[r]
        m.hold(t_catch)
        x0, y0 = start
        ex = clamp_x(x0 + self.u(-12.0, 12.0))
        length = y0 - end_y
        beat = 0 if length < 25 else 1 if length < 45 else 2
        sign = 1.0 if self.rnd() < 0.5 else -1.0
        mid_x = clamp_x(x0 + (ex - x0) * 0.3 + sign * 3.0)
        m.go(mid_x, y0 - min(12.0, length * 0.3), cfg.speed.run)
        used = {tackler}
        for b in range(beat):
            share = (b + 1) / (beat + 1)
            y = y0 - length * share
            x = clamp_x(mid_x + (ex - mid_x) * share - sign * self.u(2.0, 4.0))
            sign = -sign
            t_meet = m.go(x, y, cfg.speed.burst)
            d = self.nearest(x, y, cover, t_meet, used)
            if d >= 0:
                used.add(d)
                dm = sc.movers[d]
                got = dm.go_by(x - 0.5, y - 0.6, t_meet)
                if got <= t_meet + 0.25:
                    sc.event(t_meet, "broken_tackle", "missed tackle", who=d)
                dm.hold(got + 0.5)
                dm.then(got + 0.5, BALL, frac=cfg.speed.run)
        t = m.go(ex, end_y, cfg.speed.burst)
        if td or tackler < 0:
            return t
        tm = sc.movers[tackler]
        sx, sy = tm.last
        vx, vy = sx - ex, sy - end_y
        n = math.hypot(vx, vy) or 1.0
        got = tm.go_by(ex + vx / n * 0.7, end_y + vy / n * 0.7, t)
        if got > t:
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
        """The returner gets under the ball early, settles a step behind it, and comes forward
        to catch it as it lands. Returns when he has it."""
        cfg = self.cfg
        rm.hold(t_kick)
        under = rm.go(lx + self.u(-0.6, 0.6), min(109.0, ly + 1.0), cfg.speed.run)
        if under <= t_land - 0.3:
            rm.hold(t_land - 0.3)  # under it early: he waits, then steps up to it
        return rm.go_by(lx, ly, t_land)

    def set_up_return(self, blockers: list[int], spots: list[tuple[float, float]],
                      cover: list[int], start: float, ahead: float) -> None:
        """Return blockers fall back from ``start`` to their ``spots`` and wait; each takes the
        cover man (paired across the field, left to right) as he arrives, staying ``ahead``
        yards in front of him."""
        sc, cfg = self.sc, self.cfg
        mv = sc.movers
        free = sorted(cover, key=lambda c: mv[c].last[0])
        order = sorted(range(len(blockers)), key=lambda j: spots[j][0])
        for n, j in enumerate(order):
            i = blockers[j]
            x, y = clamp_x(spots[j][0]), spots[j][1]
            m = mv[i]
            m.hold(start)
            t_set = m.go(x, y, cfg.speed.run)
            if not free:
                m.then(t_set, STAY)
                continue
            c = free[min(len(free) - 1, n * len(free) // len(blockers))]
            free.remove(c)
            cx, cy = mv[c].last
            t_arrive = start + math.hypot(x - cx, y - cy) / (mv[c].v * cfg.speed.burst)
            m.then(max(t_set, t_arrive - 0.6), MARK, c, ahead, cfg.speed.run)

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
        sc.event(0.0, "snap")
        sc.event(t_kick, "kick", "onside kick" if onside else None)
        for i in range(1, 11):
            mv[i].hold(max(0.0, t_kick - 0.3))
            mv[i].go(*mv[i].last, cfg.speed.jog)
        if onside:
            land = (clamp_x(MID + self.u(-10.0, 10.0)), los + float(k.distance))
            t_land = t_kick + 1.2
            sc.ball.loose(t_kick, t_land, (MID, los), land)
            pool = range(1, 11) if k.recovered else range(12, 22)
            for i in range(1, 11):
                mv[i].then(t_kick, PT, land[0] + self.u(-3, 3), land[1] + self.u(-2, 2),
                           cfg.speed.burst)
            for i in range(12, 22):
                mv[i].then(t_kick, PT, land[0] + self.u(-3, 3), land[1] + self.u(-2, 2),
                           cfg.speed.burst)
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
        r_i = 11
        rm = mv[r_i]
        cover = list(range(1, 11))
        for i in cover:
            mv[i].then(t_kick, PT, mv[i].last[0] * 0.6 + lx * 0.4, ly - 8.0, cfg.speed.burst)
            mv[i].then(t_land, BALL, frac=cfg.speed.burst)
            mv[i].stop = 1.0 + 2.0 * self.rnd()
        mv[0].then(t_kick + 0.3, PT, MID, los + 30.0, cfg.speed.run)
        # the return forms from the kick: the front line falls back into a wall, the middle three
        # into a wedge, the two deep men in front of the returner; each takes a cover man as he
        # arrives
        wall = [(lx + dx, ly - 17.0) for dx in (-10.0, -5.0, 0.0, 5.0, 10.0)] + \
            [(lx + dx, ly - 11.0) for dx in (-4.0, 0.0, 4.0)] + \
            [(lx + dx, ly - 6.0) for dx in (-2.5, 2.5)]
        self.set_up_return(list(range(12, 22)), wall, cover, t_kick, 1.0)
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
        back = 0
        if k.foul is not None:
            back = -k.foul.yards
        end_spot = k.spot + back
        end_y = -2.0 if k.td else 100.0 - end_spot
        tackler = self.index(k.tackler, 0)
        t = self.ret(r_i, t_catch, start, end_y, k.td, tackler, cover)
        if k.foul is not None:
            sc.event(t_catch + 1.0, "flag", k.foul.penalty.name)
        if k.td:
            self.finish(t, ["td"])
            return
        if k.fumble:
            x, y = sc.movers[r_i].last
            got = self.loose(t, x, y, k.recovered, {r_i})
            self.finish(got, ["tackle"])
            return
        self.finish(t, ["tackle"])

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
        for i in range(1, 9):
            mv[i].then(0.0, PT, mv[i].last[0], los - 1.6, cfg.speed.push)
        mv[0].then(0.0, STAY)
        for i in range(12, 18):  # the front rushes or holds up the line
            mv[i].then(0.0, PT, mv[i].last[0], los - 0.5, cfg.speed.push)
        for i, g in ((18, 9), (19, 10)):  # the jammers ride the gunners down the field
            mv[i].then(0.0, MARK, g, 1.2, cfg.speed.burst)
        if k.blocked:
            self.blocked_punt(t_punt)
            return
        sc.event(t_punt, "punt")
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
            sc.ball.fly(t_punt, t_land, (bx, los - pd + 1.5, 1.0), (short[0], short[1], 0.2))
            sc.ball.loose(t_land, t_land + 1.2, short, (lx, ly))
        else:
            sc.ball.fly(t_punt, t_land, (bx, los - pd + 1.5, 1.0), (lx, ly, 1.2))
        cover = list(range(1, 11))
        for i in cover:
            if i < 9:
                mv[i].then(t_punt + 0.3, PT, mv[i].last[0] * 0.5 + lx * 0.5, ly - 6.0,
                           cfg.speed.run)
            mv[i].then(t_land, BALL, frac=cfg.speed.burst)
            mv[i].stop = 1.0 + 2.0 * self.rnd()
        for i in (9, 10):  # the gunners fly
            mv[i].then(0.0, PT, lx + (i - 9.5) * 4.0, ly - 3.0, cfg.speed.burst)
        mv[0].then(t_punt + 0.2, PT, bx, los + 5.0, cfg.speed.jog)
        # the front peels back from the punt into a wall, the two deep men in front of the
        # returner; each takes a cover man as he comes
        if not (k.fair_catch or k.touchback or k.downed or k.muff):
            wall = [(lx + dx, ly - 13.0) for dx in (-9.0, -4.5, 0.0, 4.5, 9.0)] + \
                [(lx - 14.0, ly - 9.0), (lx + 3.0, ly - 6.0), (lx - 3.0, ly - 6.0)]
            self.set_up_return([12, 13, 14, 15, 16, 17, 20, 21], wall, list(range(1, 9)),
                               t_punt + 0.2, 1.0)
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
        sc.ball.fly(0.0, 0.4, (bx, los, 0.3), (bx, los - hd, 0.3))
        sc.ball.dead(0.4, bx, los - hd, 0.3)
        t_kick = mv[0].go_by(bx - 0.4, los - hd - 0.6, cfg.kick.kick_at)
        for i in range(2, 11):
            mv[i].then(0.0, PT, mv[i].last[0], los - 1.4, cfg.speed.push)
        for i in range(11, 21):
            mv[i].then(0.0, PT, mv[i].last[0] * 0.7 + bx * 0.3, los - 1.0, cfg.speed.push)
        mv[21].then(0.0, STAY)
        sc.event(t_kick, "kick")
        if k.blocked:
            b = self.nearest(bx, los - 3.0, range(11, 19), 0.0, set())
            hit = (bx + self.u(-0.8, 0.8), los - 3.5)
            got = mv[b].go_by(hit[0], hit[1] + 0.6, t_kick + 0.15)
            mv[b].hold(got + 0.3)
            sc.ball.fly(t_kick, t_kick + 0.15, (bx, los - hd, 0.3), (hit[0], hit[1], 2.0))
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
        sc.ball.fly(t_kick, t_end, (bx, los - hd, 0.3), end)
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
