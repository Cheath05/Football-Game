"""Scrimmage downs drawn from their resolved ``Result``: runs (the mesh, the hole, contact, a cut
for every broken tackle, the tackle at the resolved spot by the named tacklers), passes (the drop,
routes timed to the throw, the winning rusher home at the pressure time, the covering man at the
resolved separation, the catch and the run after it, or the incompletion or interception),
sacks, scrambles, kneels, spikes, and fouls before the snap."""

import math
from typing import Any

from cfbcoach.engine.choreo import align
from cfbcoach.engine.choreo.scene import BALL, MARK, PT, STAY, Scene, clamp_x
from cfbcoach.engine.config import DROPS
from cfbcoach.engine.lineup import Man
from cfbcoach.engine.trace import Trace

QB, LT, LG, C, RG, RT, X, Z, SLOT, Y, RB = range(11)
D0 = 11  # the defense's first index
VERTICAL = frozenset({"go", "fade", "seam", "post", "corner", "sluggo", "wheel"})
SITS = frozenset({"curl", "hitch", "stick", "check", "snag", "sit"})
OUTSIDE_RUNS = frozenset({"outside_zone", "sweep", "option"})


def _index(men: list[Man], man: Man | None, base: int = 0) -> int:
    if man is None:
        return -1
    for i, m in enumerate(men):
        if m is man:
            return base + i
    return -1


class Down:
    """One scrimmage down's picture (see the module's docstring)."""

    def __init__(self, sc: Scene, tr: Trace) -> None:
        self.sc = sc
        self.tr = tr
        self.cfg = sc.cfg
        self.rnd = sc.rnd
        assert tr.formation is not None and tr.call is not None
        self.los = float(tr.yardline)
        self.bx = sc.bx
        off_xy, off_labels = align.offense(tr.formation, tr.off_men, self.los, self.bx)
        def_xy, def_labels = align.defense(tr.call, tr.def_men, off_xy, self.los, self.bx,
                                           tr.press)
        for m, (x, y), label in zip(tr.off_men, off_xy, off_labels, strict=True):
            sc.add(m.id, label, x, y, m.speed)
        for m, (x, y), label in zip(tr.def_men, def_xy, def_labels, strict=True):
            sc.add(m.id, label, x, y, m.speed)
        self.mv = sc.movers
        self.gun = tr.formation.family != align.UNDER_CENTER
        self.scripted: set[int] = set()
        self.rushers = [D0 + slot for slot, _ in tr.call.rushers]

    # --- helpers --------------------------------------------------------------------------------

    def u(self, lo: float, hi: float) -> float:
        return lo + (hi - lo) * self.rnd()

    def pos0(self, i: int) -> tuple[float, float]:
        w = self.mv[i].wp[0]
        return w[1], w[2]

    def snap(self) -> float:
        """The snap: the ball to the quarterback. Returns when he has it."""
        sc, cfg = self.sc, self.cfg
        sc.event(0.0, "snap")
        qx, qy = self.pos0(QB)
        if self.gun:
            t = float(cfg.ball.snap_gun)
            sc.ball.fly(0.0, t, (self.bx, self.los, 0.3), (qx, qy, cfg.ball.hand_height))
            sc.ball.hold(t, QB)
            return t
        sc.ball.hold(0.0, C)
        sc.ball.hold(0.1, QB)
        return 0.1

    def nearest(self, x: float, y: float, pool: list[int], used: set[int]) -> int:
        best, bd = -1, math.inf
        for i in pool:
            if i in used:
                continue
            p = self.pos0(i)
            d = (p[0] - x) ** 2 + (p[1] - y) ** 2
            if d < bd:
                best, bd = i, d
        return best

    def carry(self, i: int, start: float, contact: float, end: tuple[float, float], broken: int,
              forward: int, levels: list[list[int]], exclude: set[int]) -> float:
        """Mover ``i`` carries from his last waypoint (from ``start``): to contact at ``contact``
        (yards, in the frame), a cut for each broken tackle, to ``end``. The defenders he beats
        (from ``levels``) meet him at the cuts. Returns when he gets to ``end``."""
        m = self.mv[i]
        cfg = self.cfg
        sc = self.sc
        m.hold(start)
        x0, y0 = m.last
        ex, ey = end
        frac = cfg.speed.burst
        if forward * (contact - y0) > 0.5 and forward * (ey - contact) > 0.5:
            cx = x0 + (ex - x0) * 0.25 + self.u(-1.0, 1.0)
            m.go(cx, contact, cfg.speed.run)
            x0, y0 = cx, contact
        cut_lo, cut_hi = cfg.run.cut
        sign = 1.0 if self.rnd() < 0.5 else -1.0
        beaten: set[int] = set(exclude)
        for k in range(broken):
            share = (k + 1) / (broken + 1)
            y = y0 + (ey - y0) * share
            x = clamp_x(x0 + (ex - x0) * share + sign * self.u(cut_lo, cut_hi))
            sign = -sign
            t_meet = m.go(x, y, frac)
            pool = levels[min(k, len(levels) - 1)] if levels else []
            choices = [d for d in pool if d not in beaten]
            if choices:
                d = choices[int(self.rnd() * len(choices))]
                beaten.add(d)
                dm = self.mv[d]
                self.react(d, 0.3)
                arrived = dm.go_by(x + 0.6 * sign, y + 0.5 * forward, t_meet)
                if arrived <= t_meet + 0.25:  # he got there: he misses the tackle
                    sc.event(t_meet, "broken_tackle", "missed tackle", who=d)
                dm.hold(arrived + 0.5)
                dm.then(arrived + 0.5, BALL, frac=cfg.speed.run)
                self.scripted.add(d)
        return m.go(ex, ey, frac)

    def react(self, i: int, t: float) -> None:
        """A defender's read step before he's scripted to a spot."""
        m = self.mv[i]
        if len(m.wp) == 1:
            x, y = m.last
            m.wp.append((t, x, y))

    def tackle(self, ci: int, tackler: int, assist: int, t_end: float, forward: int) -> float:
        """The tackler (and an assist) meet the carrier at his last spot: the carrier waits for
        them if they can't get there by ``t_end``. Returns the tackle's time."""
        cm = self.mv[ci]
        ex, ey = cm.last
        t = t_end
        for k, d in enumerate((tackler, assist)):
            if d < 0 or d == ci:
                continue
            dm = self.mv[d]
            self.react(d, 0.3)
            sx, sy = dm.last
            vx, vy = sx - ex, sy - ey
            n = math.hypot(vx, vy) or 1.0
            off = 0.7 if k == 0 else 1.0
            tx, ty = ex + vx / n * off, ey + vy / n * off
            arrive = dm.go_by(tx, ty, t + 0.15 * k)
            if k == 0 and arrive > t + 1e-6:  # the carrier runs on till he's caught
                t = arrive
            self.scripted.add(d)
        if t > cm.end:
            tl, xl, yl = cm.wp[-1]
            if len(cm.wp) >= 2:
                cm.wp[-1] = (t, xl, yl)
            else:
                cm.wp.append((t, xl, yl))
        for d in (tackler, assist):
            if d >= 0 and d != ci:
                self.mv[d].hold(t + 0.5)
        return t

    def end_spot(self, yards: float, td: bool, safety: bool, x: float) -> tuple[float, float]:
        los = self.los
        if td:
            return x, 100.0 + self.u(1.0, 4.0)
        y = los + yards
        if safety:
            y = min(y, -0.6)
        return x, y

    def finish(self, t: float, extra: list[tuple[str, str | None]] | None = None,
               who: int = -1) -> None:
        """The whistle at ``t`` (and everyone not scripted pursues or stands); ``who`` is the
        player the first extra event is about."""
        sc = self.sc
        for n, (kind, text) in enumerate(extra or []):
            sc.event(t, kind, text, who=who if n == 0 else -1)
        sc.event(t + 0.3, "whistle")
        sc.end = t + 0.3

    def flag(self, t: float) -> None:
        foul = self.tr.foul
        if foul is not None:
            self.sc.event(t, "flag", foul.penalty.name)

    # --- the line -----------------------------------------------------------------------------

    def line(self, rush_to: tuple[float, float], until: float, run: bool) -> None:
        """Linemen engage: each blocker takes the nearest rusher in front of him, rushers push
        toward ``rush_to`` (the pocket, or into the backfield on a run) until ``until``, then
        pursue."""
        cfg = self.cfg
        rushers = [d for d in self.rushers if d not in self.scripted]
        if run and self.tr.call is not None:
            rushers = [D0 + s for s, _ in self.tr.call.rushers] or rushers
        used: set[int] = set()
        for o in (LT, LG, C, RG, RT):
            if o in self.scripted:
                continue
            x, y = self.pos0(o)
            d = self.nearest(x, y + 1.5, [r for r in rushers if r not in self.scripted], used)
            if d < 0:
                d = self.nearest(x, y + 4, list(range(D0, D0 + 11)), self.scripted)
            if d < 0:
                continue
            used.add(d)
            m = self.mv[o]
            m.then(0.0, MARK, d, -1.0, 0.95)
            m.then(until + 0.8, BALL, frac=cfg.speed.jog)  # done blocking: he follows the play
            m.stop = 4.0 + 5.0 * self.rnd()
        for d in rushers:
            if d in self.scripted:
                continue
            m = self.mv[d]
            x, y = self.pos0(d)
            tx = x + (rush_to[0] - x) * 0.5
            m.then(0.0, PT, tx, rush_to[1], cfg.speed.push)
            m.then(until, BALL, frac=cfg.speed.run if run else cfg.speed.push)

    def secondary(self, start: float, marks: dict[int, int] | None = None,
                  zones: dict[int, tuple[float, float]] | None = None, ball_at: float = 0.0,
                  catch: tuple[float, float] | None = None) -> None:
        """The defenders not rushing and not scripted: man defenders trail their men, zone
        defenders drop to their landmarks and break on the throw, then everyone pursues."""
        cfg = self.cfg
        rush = set(self.rushers)
        for d in range(D0, D0 + 11):
            if d in self.scripted or d in rush:
                continue
            m = self.mv[d]
            slot = d - D0
            if marks and slot in marks:
                m.then(0.0, MARK, marks[slot], 1.2, cfg.speed.run)
            elif zones and slot in zones:
                zx, zy = zones[slot]
                m.then(0.0, PT, zx, zy, cfg.speed.run)
            else:
                x, y = self.pos0(d)
                m.then(0.0, PT, x, y + 1.5, cfg.speed.jog)
            if catch is not None:
                m.then(ball_at + 0.15, PT, catch[0], catch[1], cfg.speed.burst)
            m.then(start, BALL, frac=cfg.speed.run)
            m.stop = 1.0 + 2.0 * self.rnd()

    # --- runs ---------------------------------------------------------------------------------

    def run(self) -> None:
        tr, cfg, sc = self.tr, self.cfg, self.sc
        res, play, call = tr.res, tr.play, tr.call
        assert res is not None and play is not None and call is not None
        mv = self.mv
        ci = _index(tr.off_men, res.carrier)
        if ci < 0:
            ci = RB
        d = 1.0 if self.rnd() < 0.5 else -1.0
        wide = play.scheme in OUTSIDE_RUNS
        lo, hi = cfg.run.outside if wide else cfg.run.inside
        hole = clamp_x(self.bx + d * self.u(lo, hi))
        t_have = self.snap()
        mesh_t = cfg.run.mesh[0 if self.gun else 1]
        qx, qy = self.pos0(QB)
        qb = mv[QB]
        mx, my = (qx + d * 0.7, qy + 0.3) if self.gun else (self.bx + d * 1.2, self.los - 3.2)
        if not self.gun:
            qb.go_by(mx - d * 0.6, self.los - 2.6, mesh_t * 0.8)
        rb = mv[RB]
        keep = ci == QB and play.carrier == RB  # the option kept: the back carries out a fake
        pitch = ci == play.pitch  # the triple option kept, then pitched
        if ci != QB or keep:
            rb.go_by(mx, my, mesh_t)
        if keep or pitch:
            rb.go(hole, self.los + 1.0, cfg.speed.run)
            rb.then(rb.end, STAY)
            # the zone read keeps away from the dive; the triple option keeps to the same side
            hole = clamp_x(self.bx + (d if play.pitch >= 0 else -d) * self.u(*cfg.run.outside))
        if pitch:
            # the quarterback rides the dive, attacks the pitch key and pitches to the slotback
            qb.hold(mesh_t)
            px, py = clamp_x(self.bx + (hole - self.bx) * 0.45), self.los - 1.0
            t_pitch = qb.go(px, py, cfg.speed.run)
            t_got = t_pitch + 0.35
            cm = mv[ci]
            sx, sy = clamp_x(px + (hole - self.bx) * 0.5), self.los - 4.0
            cm.go_by(sx, sy, t_got)
            sc.ball.fly(t_pitch, t_got, (px, py, sc.ball.hand), (sx, sy, sc.ball.hand))
            sc.ball.hold(t_got, ci)
            sc.event(t_pitch, "pitch")
            qb.then(qb.end, STAY)
            start = t_got
        elif ci == QB:
            qb.hold(mesh_t if play.carrier == RB else t_have)
            start = qb.end
        else:
            sc.ball.hold(mesh_t, ci)
            sc.event(mesh_t, "handoff")
            cm = mv[ci]
            if ci != RB:
                cm.go_by(mx, my, mesh_t)
            start = mesh_t
            qb.hold(mesh_t + 0.2)
            qb.go(qx - d * 3.0, qy - 1.0, cfg.speed.jog)  # the fake, away from the play
            qb.then(qb.end, STAY)
        cm = mv[ci]
        cm.hold(start)
        t_hole = cm.go(hole, self.los - 0.4, cfg.speed.run)
        self.scripted.update({QB, ci} | ({RB} if keep or pitch else set()))
        drift = d * self.u(0.0, 3.0) * min(1.0, abs(res.yards) / 10.0)
        ex = hole + drift
        if res.oob:
            ex = 0.5 if (hole < 26.65) else 52.8
        end = self.end_spot(res.yards, res.td, res.safety, ex)
        levels = [list(call.l2), list(call.l3)]
        tackler = _index(tr.def_men, res.tackler, D0)
        assist = _index(tr.def_men, res.assist, D0)
        levels = [[D0 + s for s in lv] for lv in levels]
        t_end = self.carry(ci, cm.end, self.los + res.contact, end, res.broken, 1, levels,
                           {tackler, assist})
        t = t_end if res.td else self.tackle(ci, tackler, assist, t_end, 1)
        self.line((hole, self.los - 1.0), t_hole, True)
        for o in (X, Z, SLOT, Y, RB):
            if o in self.scripted:
                continue
            x, y = self.pos0(o)
            target = self.nearest(x, y + 6, list(range(D0, D0 + 11)), self.scripted)
            mv[o].then(0.2, MARK, target, -1.2, cfg.speed.run)
        for dd in range(D0, D0 + 11):
            if dd not in self.scripted:
                mv[dd].then(0.5, BALL, frac=cfg.speed.run)
                mv[dd].stop = 1.0 + 2.5 * self.rnd()
        self.outcome(ci, t, end, res.td, res.safety, res.oob, tackler)

    def outcome(self, ci: int, t: float, end: tuple[float, float], td: bool, safety: bool,
                oob: bool, tackler: int = -1) -> None:
        """The end of a carry: touchdown, safety, out of bounds or the tackle, and a fumble. A
        stop for no gain or a loss, a forced fumble or a receiver hit as he catches it is a big
        hit (by ``tackler``)."""
        tr, sc = self.tr, self.sc
        res = tr.res
        assert res is not None
        self.flag(min(t, 1.5))
        if td:
            self.finish(t, [("td", None)], who=ci)
            return
        caught = res.kind == "pass" and res.air >= 8 and res.yards - res.air <= 0.5
        if tackler >= 0 and not oob and (res.yards <= 0 or res.fumble or caught):
            sc.event(t, "big_hit", None, who=tackler)
        kinds: list[tuple[str, str | None]] = []
        if safety:
            kinds.append(("safety", None))
        kinds.append(("out_of_bounds" if oob else "tackle", None))
        if res.fumble:
            sc.event(t, "fumble")
            ex, ey = end
            spot = (clamp_x(ex + self.u(-1.5, 1.5)), ey + self.u(-1.0, 1.5))
            sc.ball.loose(t, t + 0.7, (ex, ey), spot)
            rec = res.recoverer
            ri = _index(tr.off_men, rec) if rec is not None else -1
            if ri < 0:
                ri = _index(tr.def_men, rec, D0)
            if ri >= 0 and ri != ci:
                rm = self.mv[ri]
                self.react(ri, 0.3)
                got = rm.go_by(spot[0], spot[1], t + 0.8)
                sc.ball.hold(got, ri)
                sc.event(got, "recovery")
                if "td" in sc.tags and ri >= D0:  # scooped and scored
                    t2 = rm.go(rm.last[0], -2.0, self.cfg.speed.burst)
                    self.scripted.add(ri)
                    self.finish(t2, [("td", None)], who=ri)
                    return
                rm.hold(got + 0.5)
                self.scripted.add(ri)
                self.finish(got)
                return
            sc.ball.hold(t + 0.7, ci)
            self.finish(t + 0.7)
            return
        self.finish(t, kinds)

    # --- passes -------------------------------------------------------------------------------

    def drop(self) -> tuple[float, float, float]:
        """The quarterback's drop: returns where he sets up and when."""
        tr, cfg = self.tr, self.cfg
        play = tr.play
        assert play is not None
        name = DROPS[play.drop] if play.drop >= 0 else "dropback"
        depth, t_set = cfg.pass_.drops.get(name, (7.0, 1.3))
        if not self.gun:
            t_set += cfg.pass_.under_center
        x = self.bx + (cfg.pass_.boot_width if name == "boot" else 0.0)
        return x, self.los - depth, t_set

    def routes(self, t0: float) -> dict[int, list[tuple[float, float]]]:
        """Every receiver's route (the reads', and a clear-out for the rest), as points."""
        tr = self.tr
        play = tr.play
        assert play is not None
        keep = align.blockers_for(play)
        out: dict[int, list[tuple[float, float]]] = {}
        reads = {r.spot: r for r in play.reads}
        for o in (X, Z, SLOT, Y, RB):
            if o in keep:
                continue
            x0, y0 = self.pos0(o)
            r = reads.get(o)
            if r is not None:
                out[o] = self.route(r.route, x0, max(1.0, r.air), o)
            elif tr.off_men[o].pos in ("WR",):
                out[o] = self.route("go", x0, 22.0, o)
            else:
                out[o] = self.route("flat", x0, 2.0, o)
        return out

    def route(self, name: str, x0: float, depth: float, o: int) -> list[tuple[float, float]]:
        """A route's points from a receiver at ``x0`` to his catch spot ``depth`` past the line."""
        los = self.los
        out = 1.0 if x0 >= self.bx else -1.0  # toward his sideline
        if o == RB and x0 == self.bx:
            out = 1.0 if self.rnd() < 0.5 else -1.0
        D = depth
        y = los + D
        side = 53.3 - 2.5 if out > 0 else 2.5

        def toward_side(x: float, dx: float) -> float:
            return min(x + dx, side) if out > 0 else max(x - dx, side)

        if name in ("go", "seam", "fade"):
            pts = [(x0 + out * (1.5 if name == "fade" else 0.0), y)]
        elif name == "sluggo":
            pts = [(x0 - out * 1.0, los + 5.0), (x0 + out * 1.0, y)]
        elif name == "post":
            stem = min(D, 11.0)
            pts = [(x0, los + stem), (x0 - out * (D - stem) * 0.6, y)] if stem + 1 < D else [
                (x0, y)]
        elif name == "corner":
            stem = min(D * 0.6, 11.0)
            pts = [(x0, los + stem), (toward_side(x0, (D - stem) * 0.8), y)]
        elif name == "out":
            pts = [(x0, y), (toward_side(x0, 5.0), y)]
        elif name == "dig":
            pts = [(x0, y), (x0 - out * 8.0, y)]
        elif name == "cross":
            pts = [(x0 - out * 3.0, los + D * 0.6), (x0 - out * 13.0, y)]
        elif name in ("drag", "mesh"):
            pts = [(x0 - out * 1.5, y), (x0 - out * 12.0, y)]
        elif name == "slant":
            pts = [(x0, los + 1.5), (x0 - out * (D + 2.0) * 0.9, y)]
        elif name == "choice":  # a stem, then away from the defender's leverage
            way = -out if self.rnd() < 0.5 else out
            pts = [(x0, los + max(1.0, D - 1.5)), (x0 + way * 3.0, y)]
        elif name == "angle":  # out a step, then back in under the linebacker
            pts = [(x0 + out * 2.5, los + 1.0), (x0 - out * 3.0, y)]
        elif name == "glance":
            pts = [(x0, los + 3.0), (x0 - out * 4.0, y)]
        elif name in SITS:
            pts = [(x0, y + 1.5), (x0 - out * 0.6, y)]
        elif name == "bubble":
            pts = [(x0 - out * 1.5, los - 1.0), (x0 + out * 1.0, y)]
        elif name == "tunnel":
            pts = [(x0 - out * 3.5, y)]
        elif name == "screen":
            pts = [(x0 + out * 3.0, los - 1.0), (x0 + out * 5.0, y)]
        elif name == "wheel":
            pts = [(toward_side(x0, 5.0), los + 1.5), (toward_side(x0, 6.5), y)]
        elif name == "flat":
            pts = [(toward_side(x0, 6.0), los + max(1.0, D))]
        else:
            pts = [(x0, y)]
        return [(clamp_x(px), py) for px, py in pts]

    def run_route(self, o: int, pts: list[tuple[float, float]], name: str, start: float,
                  until: float | None = None) -> float:
        """Run route ``pts`` from ``start``; with ``until``, timed to be at its end then (a
        vertical route paces itself, others sit or keep running their break). Returns when he's
        at the end."""
        m = self.mv[o]
        cfg = self.cfg
        m.hold(start)
        x, y = m.last
        length = 0.0
        for px, py in pts:
            length += math.hypot(px - x, py - y)
            x, y = px, py
        frac = cfg.speed.run
        if until is not None and name in VERTICAL and until > start:
            frac = max(0.5, min(0.97, length / (m.v * (until - start))))
        for px, py in pts:
            m.go(px, py, frac)
        return m.end

    def pass_(self) -> None:
        tr, cfg, sc = self.tr, self.cfg, self.sc
        res, play, call = tr.res, tr.play, tr.call
        assert res is not None and play is not None and call is not None
        mv = self.mv
        los = self.los
        t_have = self.snap()
        qx, qy, t_set = self.drop()
        qb = mv[QB]
        self.scripted.add(QB)
        name = DROPS[play.drop] if play.drop >= 0 else "dropback"
        if name in ("pa", "boot"):  # the fake
            mesh = cfg.run.mesh[0 if self.gun else 1]
            fx = self.bx + (1.0 if name == "pa" else -1.0) * 0.8
            qb.go_by(fx, self.los - (4.5 if self.gun else 2.8), max(t_have + 0.2, mesh))
            if RB not in align.blockers_for(play):
                mv[RB].go_by(fx + 0.6, self.los - 4.0, mesh)
                mv[RB].go(fx + 2.0, self.los + 1.0, cfg.speed.run)
        t_set = qb.go_by(qx, qy, t_set)
        rusher = _index(tr.def_men, res.rusher, D0)
        kind = res.kind
        routes = self.routes(t_have)
        reads = play.reads
        target = _index(tr.off_men, res.target) if res.target is not None else -1
        if kind == "sack":
            self.sack(rusher, t_set, routes)
            return
        if kind == "scramble":
            self.scramble(rusher, t_set, routes)
            return
        t_throw = max(res.t_throw, t_set * 0.6, t_have + 0.3)
        qb.hold(t_throw)
        # the receivers
        read = reads[res.read] if 0 <= res.read < len(reads) else None
        catch_xy: tuple[float, float] | None = None
        t_catch = t_throw
        for o, pts in routes.items():
            rname = read.route if read is not None and o == target else \
                next((r.route for r in reads if r.spot == o), "go")
            if o == target and read is not None and not res.throwaway:
                pts = list(pts)
                if res.complete:
                    air = float(res.air)
                    if res.td and los + air >= 100.0:
                        air = max(read.air, 100.5 - los)
                        air = min(air, 108.0 - los)
                else:
                    air = read.air
                last = pts[-1]
                pts[-1] = (last[0], los + air)
                # the throw's flight to where he'll be
                fx, fy = pts[-1]
                flight = cfg.ball.pass_release + math.hypot(fx - qx, fy - qy) / cfg.ball.pass_speed
                t_ball = t_throw + flight
                arrive = self.run_route(o, pts, rname, t_have + 0.1, t_ball)
                if arrive < t_ball and rname not in SITS and rname not in VERTICAL and \
                        len(pts) >= 2:  # he keeps running his break till the ball gets there
                    px, py = pts[-2]
                    dx, dy = fx - px, fy - py
                    n = math.hypot(dx, dy) or 1.0
                    run_on = mv[o].v * cfg.speed.run * (t_ball - arrive)
                    nx = clamp_x(fx + dx / n * run_on)
                    mv[o].wp[-1] = (mv[o].wp[-1][0], fx, fy)
                    mv[o].go_by(nx, fy, t_ball)
                    fx = nx
                mv[o].hold(t_ball)
                t_catch = max(t_ball, mv[o].end) if mv[o].end > t_ball + 1e-6 else t_ball
                catch_xy = (mv[o].last[0], mv[o].last[1])
                self.scripted.add(o)
            else:
                self.run_route(o, pts, rname, t_have + 0.1)
                mv[o].then(mv[o].end, STAY)
        if res.throwaway or catch_xy is None or target < 0:
            self.throwaway(t_throw, rusher, qx, qy)
            return
        self.pressure(rusher, t_throw, res.t_pressure, qx, qy)
        sc.event(t_throw, "throw")
        cx, cy = catch_xy
        caught = res.complete
        picked = res.intercepted
        h_end = 1.3 if caught else 1.6 if picked else 0.0
        if not caught and not picked:  # past him, or batted down at him
            dx, dy = cx - qx, cy - qy
            n = math.hypot(dx, dy) or 1.0
            over = 0.4 if res.pbu is not None else 2.5
            sc.ball.fly(t_throw, t_catch + 0.12, (qx, qy, 2.0),
                        (cx + dx / n * over, cy + dy / n * over, h_end))
        else:
            sc.ball.fly(t_throw, t_catch, (qx, qy, 2.0), (cx, cy, h_end))
        # the covering man
        cover = _index(tr.def_men, res.defender, D0)
        if picked:
            cover = _index(tr.def_men, res.interceptor, D0)
        if cover >= 0:
            self.trail(cover, target, t_catch, 0.3 if (picked or res.pbu is not None)
                       else max(0.4, min(5.0, res.sep)), picked)
        marks = {s: o for s, o in align.man_marks(call).items()}
        zones = align.zone_marks(call, los)
        self.line((qx, qy + 1.8), t_catch, False)
        self.blockers()
        mv[QB].then(t_catch + 0.2, STAY)
        if picked:
            self.interception(cover, target, t_catch, cx, cy, marks, zones, t_throw)
            return
        if not caught:
            sc.event(t_catch, "breakup" if res.pbu is not None else "incomplete",
                     None if res.pbu is None else "pass broken up")
            if res.pbu is not None:
                sc.event(t_catch + 0.05, "incomplete")
            sc.ball.dead(t_catch + 0.12, *self._ball_end())
            self.secondary(t_catch + 0.4, marks, zones, t_throw, (cx, cy))
            self.receivers_after(t_catch + 0.3, block=False)
            self.flag(min(t_catch, 1.5))
            self.finish(t_catch + 0.4)
            return
        sc.ball.hold(t_catch, target)
        sc.event(t_catch, "catch")
        tackler = _index(tr.def_men, res.tackler, D0)
        assist = _index(tr.def_men, res.assist, D0)
        ex = cx + (cx - self.bx) * 0.15 + self.u(-2.0, 2.0)
        if res.oob:
            ex = 0.5 if cx < 26.65 else 52.8
        end = self.end_spot(res.yards, res.td, False, ex)
        levels = [[D0 + s for s in call.l2], [D0 + s for s in call.l3]]
        t_end = self.carry(target, t_catch + 0.1, los + max(res.contact, float(res.air)), end,
                           res.broken, 1, levels, {tackler, assist, cover})
        t = t_end if res.td else self.tackle(target, tackler, assist, t_end, 1)
        if cover >= 0 and cover not in (tackler, assist):
            mv[cover].then(mv[cover].end, BALL, frac=cfg.speed.burst)
        self.secondary(t_catch, marks, zones, t_throw, (cx, cy))
        self.receivers_after(t_catch + 0.2, block=True)
        self.outcome(target, t, end, res.td, False, res.oob, tackler)

    def _ball_end(self) -> tuple[float, float]:
        seg = self.sc.ball.segs[-1]
        return seg[6], seg[7]

    def trail(self, d: int, o: int, t_catch: float, sep: float, onto: bool) -> None:
        """The covering defender trails receiver ``o``, ``sep`` yards off him when the ball
        arrives (on it, ``onto``, for a pick or a breakup)."""
        dm, rm = self.mv[d], self.mv[o]
        sx, sy = dm.last
        n = 5
        x0, y0 = rm.at(0.0)
        ox, oy = sx - x0, sy - y0
        d0 = math.hypot(ox, oy) or 1.0
        ux, uy = ox / d0, oy / d0
        for k in range(1, n + 1):
            t = t_catch * k / n
            rx, ry = rm.at(t)
            mag = d0 + (sep - d0) * (k / n)
            if onto and k == n:
                mag = 0.3
            dm.go_by(rx + ux * mag, ry + max(0.3, uy * mag) if uy > 0 else ry + uy * mag, t)
        self.scripted.add(d)

    def pressure(self, rusher: int, t_throw: float, t_pressure: float, qx: float,
                 qy: float) -> None:
        """The rusher who won gets home at the pressure time (if that's before the ball's out,
        or just after it: he hits the quarterback)."""
        if rusher < 0 or t_pressure > t_throw + 0.6:
            return
        m = self.mv[rusher]
        x, y = m.last
        side = 1.0 if x >= qx else -1.0
        m.go_by(x + side * 0.8, self.los - 0.8, max(0.5, t_pressure * 0.45))
        got = m.go_by(qx + side * 0.6, qy + 0.6, t_pressure)
        self.sc.event(got, "pressure")
        m.hold(got + 0.6)
        m.then(got + 0.6, BALL, frac=self.cfg.speed.run)
        self.scripted.add(rusher)

    def blockers(self) -> None:
        """Backs and tight ends kept in to block pick up a rusher."""
        cfg = self.cfg
        for o in align.blockers_for(self.tr.play):
            if o in self.scripted:
                continue
            x, y = self.pos0(o)
            d = self.nearest(x, y + 3, self.rushers, self.scripted)
            if d >= 0:
                self.mv[o].then(0.3, MARK, d, -1.0, cfg.speed.run)

    def receivers_after(self, t: float, block: bool) -> None:
        cfg = self.cfg
        for o in (X, Z, SLOT, Y, RB):
            if o in self.scripted:
                continue
            m = self.mv[o]
            if block:
                m.then(t, BALL, frac=cfg.speed.run)
                m.stop = 2.0 + 3.0 * self.rnd()
            else:
                m.then(t, STAY)

    def throwaway(self, t_throw: float, rusher: int, qx: float, qy: float) -> None:
        tr, sc = self.tr, self.sc
        call = tr.call
        assert call is not None
        self.pressure(rusher, t_throw, max(t_throw, tr.res.t_pressure if tr.res else t_throw),
                      qx, qy)
        sx = 0.0 if qx < 26.65 else 53.3
        sy = qy + 14.0
        t_land = t_throw + 1.0
        sc.event(t_throw, "throw", "thrown away")
        sc.ball.fly(t_throw, t_land, (qx, qy, 2.0), (sx, sy, 0.5))
        sc.ball.dead(t_land, sx, sy)
        self.line((qx, qy + 1.8), t_throw, False)
        self.blockers()
        self.secondary(t_land, align.man_marks(call), align.zone_marks(call, self.los))
        self.receivers_after(t_land, block=False)
        sc.event(t_land, "incomplete")
        self.flag(min(t_land, 1.5))
        self.finish(t_land)

    def sack(self, rusher: int, t_set: float, routes: dict[int, list[tuple[float, float]]]) -> None:
        tr, sc = self.tr, self.sc
        res, call = tr.res, tr.call
        assert res is not None and call is not None
        qb = self.mv[QB]
        for o, pts in routes.items():
            self.run_route(o, pts, "go", 0.2)
            self.mv[o].then(self.mv[o].end, STAY)
        spot = (clamp_x(qb.last[0] + self.u(-1.5, 1.5)), self.los + res.yards)
        if res.safety:
            spot = (spot[0], min(spot[1], -0.6))
        t_p = max(res.t_pressure, 1.0)
        t_sack = qb.go_by(spot[0], spot[1], t_p)
        if rusher >= 0:
            m = self.mv[rusher]
            x, y = m.last
            side = 1.0 if x >= spot[0] else -1.0
            m.go_by(x + side * 1.0, self.los - 0.8, t_sack * 0.45)
            got = m.go_by(spot[0] + side * 0.5, spot[1] + 0.5, t_sack)
            if got > t_sack:
                qb.wp[-1] = (got, qb.wp[-1][1], qb.wp[-1][2])
                t_sack = got
            m.hold(t_sack + 0.6)
            self.scripted.add(rusher)
        sc.event(t_sack, "sack", who=rusher)
        self.line((spot[0], spot[1] + 1.5), t_sack, False)
        self.blockers()
        self.secondary(t_sack + 0.3, align.man_marks(call), align.zone_marks(call, self.los))
        self.receivers_after(t_sack + 0.2, block=False)
        if res.fumble:
            self.outcome(QB, t_sack, spot, False, False, False)
            return
        self.finish(t_sack, [("safety", None)] if res.safety else None)

    def scramble(self, rusher: int, t_set: float,
                 routes: dict[int, list[tuple[float, float]]]) -> None:
        tr, sc, cfg = self.tr, self.sc, self.cfg
        res, call = tr.res, tr.call
        assert res is not None and call is not None
        qb = self.mv[QB]
        for o, pts in routes.items():
            self.run_route(o, pts, "go", 0.2)
            self.mv[o].then(self.mv[o].end, STAY)
        t_go = max(res.t_pressure, t_set)
        qb.hold(t_go)
        sc.event(t_go, "scramble")
        d = 1.0 if self.rnd() < 0.5 else -1.0
        lane = clamp_x(qb.last[0] + d * self.u(4.0, 7.0))
        qb.go(lane, self.los - 0.5, cfg.speed.run)
        ex = lane + d * self.u(0.0, 3.0)
        if res.oob:
            ex = 0.5 if d < 0 else 52.8
        end = self.end_spot(res.yards, res.td, res.safety, ex)
        tackler = _index(tr.def_men, res.tackler, D0)
        assist = _index(tr.def_men, res.assist, D0)
        levels = [[D0 + s for s in call.l2], [D0 + s for s in call.l3]]
        if rusher >= 0:
            m = self.mv[rusher]
            m.go_by(m.last[0], self.los - 0.5, t_go * 0.6)
            m.go_by(qb.wp[-2][1] + 1.0, qb.wp[-2][2] + 1.0, t_go + 0.2)
            m.then(m.end, BALL, frac=cfg.speed.run)
            self.scripted.add(rusher)
        t_end = self.carry(QB, qb.end, self.los + res.contact, end, res.broken, 1, levels,
                           {tackler, assist, rusher})
        t = t_end if res.td else self.tackle(QB, tackler, assist, t_end, 1)
        self.line((qb.wp[1][1], self.los - 5.0), t_go, False)
        self.blockers()
        self.secondary(t_go + 0.3, align.man_marks(call), align.zone_marks(call, self.los))
        self.receivers_after(t_go + 0.5, block=True)
        self.outcome(QB, t, end, res.td, res.safety, res.oob, tackler)

    def interception(self, d: int, o: int, t_catch: float, cx: float, cy: float,
                     marks: dict[int, int], zones: dict[int, tuple[float, float]],
                     t_throw: float) -> None:
        tr, sc, cfg = self.tr, self.sc, self.cfg
        res = tr.res
        assert res is not None
        sc.ball.hold(t_catch, d)
        sc.event(t_catch, "interception", who=d)
        m = self.mv[d]
        if res.turnover_spot >= 100:  # in the end zone, downed there
            m.hold(t_catch + 0.6)
            self.secondary(t_catch, marks, zones, t_throw, (cx, cy))
            self.receivers_after(t_catch, block=False)
            self.finish(t_catch + 0.6, [("touchback", None)])
            return
        if res.def_td:
            end = (clamp_x(cx + self.u(-8.0, 8.0)), -self.u(1.0, 4.0))
        else:
            end = (clamp_x(cx + self.u(-6.0, 6.0)), float(res.turnover_spot - res.ret))
        t_end = self.carry(d, t_catch + 0.1, cy - 2.0, end, 0, -1, [], set())
        self.scripted.add(d)
        offense = [i for i in (X, Z, SLOT, Y, RB, QB) if i != o]
        t = t_end
        if not res.def_td:
            tk = self.nearest(end[0], end[1], offense, set())
            t = self.tackle(d, tk, -1, t_end, -1)
        for i in range(11):
            if i not in self.scripted:
                self.mv[i].then(t_catch + 0.2, BALL, frac=cfg.speed.run)
        self.secondary(t_catch + 0.2, marks, zones, t_throw, (cx, cy))
        self.finish(t, [("td", None)] if res.def_td else [("tackle", None)])

    # --- the rest --------------------------------------------------------------------------------

    def kneel(self) -> None:
        sc = self.sc
        t = self.snap()
        qb = self.mv[QB]
        qb.go_by(qb.last[0], self.los - 1.0, max(0.6, t + 0.4))
        sc.event(qb.end, "kneel")
        for i in range(22):
            if i != QB:
                self.mv[i].then(0.0, STAY)
        self.finish(qb.end + 0.4)

    def spike(self) -> None:
        sc = self.sc
        t = self.snap()
        qx, qy = self.mv[QB].last
        t_spike = t + 0.5
        sc.event(t_spike, "spike")
        sc.ball.fly(t_spike, t_spike + 0.2, (qx, qy, 1.5), (qx, qy + 0.5, 0.1))
        sc.ball.dead(t_spike + 0.2, qx, qy + 0.5)
        for i in range(22):
            if i != QB:
                self.mv[i].then(0.0, STAY)
        self.finish(t_spike + 0.2)

    def presnap(self) -> None:
        """A foul before the snap: one man moves, the flag, the whistle."""
        tr, sc = self.tr, self.sc
        foul = tr.foul
        sc.ball.hold(0.0, C)
        offender = -1
        if foul is not None:
            offender = _index(tr.off_men, foul.man)
            if offender < 0:
                offender = _index(tr.def_men, foul.man, D0)
        if offender >= 0:
            m = self.mv[offender]
            x, y = m.last
            m.go_by(x, y + (0.8 if offender < D0 else -0.8), 0.35)
        for i in range(22):
            self.mv[i].then(0.0, STAY)
        if foul is not None:
            sc.event(0.4, "flag", foul.penalty.name)
        self.finish(0.9)

    def draw(self) -> None:
        tr = self.tr
        res, play = tr.res, tr.play
        if tr.kind == "presnap" or res is None:
            self.presnap()
            return
        assert play is not None
        if res.kind == "kneel":
            self.kneel()
        elif res.kind == "spike":
            self.spike()
        elif res.kind == "run":
            self.run()
        else:
            self.pass_()


def draw_down(sc: Scene, tr: Trace) -> dict[str, Any]:
    Down(sc, tr).draw()
    return sc.anim()
