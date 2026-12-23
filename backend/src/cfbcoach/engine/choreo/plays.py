"""Scrimmage downs drawn from their resolved ``Result``: runs (the mesh, the hole, contact, a cut
for every broken tackle, the tackle at the resolved spot by the named tacklers), passes (the drop,
routes timed to the throw, the winning rusher home at the pressure time, the covering man at the
resolved separation, the catch and the run after it, or the incompletion or interception),
sacks, scrambles, kneels, spikes, and fouls before the snap."""

import math
from typing import Any

from cfbcoach.engine.choreo import align
from cfbcoach.engine.choreo.scene import (
    BALL,
    BLOCK,
    COAST,
    MARK,
    PT,
    RUSH,
    STAY,
    WIDTH,
    ZONE,
    Scene,
    clamp_x,
)
from cfbcoach.engine.config import DROPS
from cfbcoach.engine.lineup import Man
from cfbcoach.engine.resolve_pass import PassResult
from cfbcoach.engine.tackling import BEATEN, BROKEN, OUTRUN, Encounter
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
        self.zones: dict[int, tuple[float, float]] = {}  # zone defenders' landmarks (passes)

    # --- helpers --------------------------------------------------------------------------------

    def u(self, lo: float, hi: float) -> float:
        return lo + (hi - lo) * self.rnd()

    def pos0(self, i: int) -> tuple[float, float]:
        w = self.mv[i].wp[0]
        return w[1], w[2]

    def sep_yards(self, sep: float) -> float:
        """A read's separation (the engine's units, about 1 being open) as yards on the field."""
        c = self.cfg.pass_.sep_yards
        return float(min(c.max, max(c.base, c.base + c.per * sep)))

    def est(self, i: int, t: float, tx: float, ty: float) -> tuple[float, float]:
        return self.sc.est(i, t, tx, ty)

    def meet(self, d: int, x: float, y: float, t: float, on: int) -> float:
        """Defender ``d`` takes his angle on carrier ``on`` to be at (x, y) at ``t``
        (Scene.angle), after his read step. Returns when he gets there."""
        self.react(d, 0.3)
        self.scripted.add(d)
        return self.sc.angle(d, x, y, t, on=on)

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

    def encounters(self, res: object, base: int) -> list[tuple[float, int, int]]:
        """The engine's encounters on this carry (tackling.py) as (yards, mover, how), the
        defenders indexed from ``base``; the last tackle (the Result's tackler) is left to
        ``tackle``."""
        log: list[Encounter] = getattr(res, "encounters", None) or []
        out = []
        for yards, man, how in log:
            d = _index(self.tr.def_men, man, base)
            if d >= 0:
                out.append((yards, d, how))
        return out

    def daylight(self, x: float, y: float, d: int, t: float, forward: int,
                 others: list[int]) -> float:
        """Where across the field the carrier at (x, y) heads to get by defender ``d``: away from
        him, toward the open grass (the fewest defenders, the sideline when it's open), cutting
        back when the sideline closes it off. Returns the x."""
        lo, hi = self.cfg.run.cut
        dx, _ = self.est(d, t, x, y)
        away = -1.0 if dx > x else 1.0
        best, score = x, -math.inf
        for k in (lo, 0.5 * (lo + hi), hi):
            for sign in (away, -away):
                nx = x + sign * k
                if nx < 2.0 or nx > WIDTH - 2.0:
                    continue
                room = min((math.hypot(nx - px, y + 4.0 * forward - py)
                            for px, py in (self.est(o, t, nx, y) for o in others)),
                           default=8.0)
                s = min(room, 8.0) - (1.5 if sign != away else 0.0) - 0.15 * k
                if s > score:
                    best, score = nx, s
        return best

    def carry(self, i: int, start: float, end: tuple[float, float],
              met: list[tuple[float, int, int]], forward: int, exclude: set[int],
              oob: bool = False) -> float:
        """Mover ``i`` carries from his last waypoint (from ``start``) to ``end``, past the
        defenders the engine says he met (``met``: (yards, mover, how), in order): each comes at
        him on his own angle to where they meet, and the carrier makes his cut away from him,
        to daylight. A man who missed the tackle goes to the ground; one he got by untouched
        overruns it. He finishes in his lane, or at ``end`` exactly when he goes out of bounds
        (``oob``). Returns when he gets to ``end``."""
        m = self.mv[i]
        cfg = self.cfg
        sc = self.sc
        m.hold(start)
        x, y = m.last
        ex, ey = end
        frac = cfg.speed.burst
        pool = [d for d in range(D0, D0 + 11) if d not in exclude] if forward > 0 else \
            [o for o in range(11) if o != i]
        passed = [(yd, d, how) for yd, d, how in met if how in (BROKEN, BEATEN)]
        n = len(passed)
        for k, (yd, d, how) in enumerate(passed):
            py = self.los + yd * forward
            if forward * (py - y) < 1.0:  # met as good as where he is
                py = y + forward * 1.0
            if forward * (ey - py) < 1.0:
                py = ey - forward * min(1.0, abs(ey - y) * (k + 1) / (n + 1))
            t_est = m.end + m.time_to(x, py, frac)
            others = [o for o in pool if o != d]
            nx = self.daylight(x, y, d, t_est, forward, others)
            t_meet = m.go(nx, py, frac)
            dx, dy = self.est(d, t_meet, nx, py)
            side = 1.0 if dx >= nx else -1.0
            if how == BROKEN:  # he gets there and misses: on the ground
                got = self.meet(d, nx + side * 0.6, py + 0.3 * forward, t_meet, i)
                if got <= t_meet + 0.25:
                    sc.hit(got, "broken_tackle", d, i, "missed tackle", fall=False,
                           down_for=cfg.down.missed)
                    self.mv[d].hold(got + 0.2)
                    self.mv[d].then(got + 0.2, BALL, frac=cfg.speed.run)
                    x, y = nx, py
                    continue
            else:  # he never got a clean shot: he takes his angle and arrives a step late
                got = self.meet(d, nx + side * 1.3, py - 0.8 * forward, t_meet + 0.15, i)
            self.mv[d].hold(got + 0.3)
            self.mv[d].then(got + 0.3, BALL, frac=cfg.speed.run)
            x, y = nx, py
        for _yd, d, how in met:  # the last chaser on a long run: he gives chase
            if how == OUTRUN and d not in self.scripted:
                self.mv[d].then(0.5, BALL, frac=cfg.speed.burst)
                self.scripted.add(d)
        if not oob:  # he finishes in the lane he cut to
            ex = x + max(-4.0, min(4.0, ex - x))
        return m.go(clamp_x(ex), ey, frac)

    def follow(self, i: int, t: float) -> None:
        """From ``t`` he follows the play at a jog, a few yards off the ball (a quarterback
        after the handoff or the throw: nobody stands still while the ball's live)."""
        m = self.mv[i]
        m.then(t, BALL, frac=self.cfg.speed.jog)
        m.stop = 6.0 + 4.0 * self.rnd()

    def react(self, i: int, t: float) -> None:
        """A man's read step before he's scripted to a spot: a short step up, or back if he's
        deep."""
        m = self.mv[i]
        if len(m.wp) == 1:
            x, y = m.last
            up = 1.0 if i < D0 or y - self.los > 7.0 else -1.0
            m.wp.append((t, clamp_x(x + self.u(-0.3, 0.3)), y + up * 0.45))

    def tackle(self, ci: int, tackler: int, assist: int, t_end: float, forward: int) -> float:
        """The tackler (and an assist) take their angles to meet the carrier at his last spot,
        coming from where they are: the carrier runs on till they get there if they can't by
        ``t_end``. Returns the tackle's time."""
        cm = self.mv[ci]
        ex, ey = cm.last
        t = t_end
        for k, d in enumerate((tackler, assist)):
            if d < 0 or d == ci:
                continue
            sx, sy = self.est(d, max(0.3, t - 0.6), ex, ey)
            vx, vy = sx - ex, sy - ey
            n = math.hypot(vx, vy) or 1.0
            off = 0.7 if k == 0 else 1.0
            arrive = self.meet(d, ex + vx / n * off, ey + vy / n * off, t + 0.15 * k, ci)
            if k == 0 and arrive > t + 1e-6:  # the carrier runs on till he's caught
                t = arrive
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
        """Linemen engage: each blocker takes the nearest rusher in front of him, and one with
        nobody helps on the nearest (a pass) or climbs to a linebacker (a run). Rushers work
        toward ``rush_to``, closing the pocket as they go; on a run they're moved off the ball by
        how well it's going. From ``until`` the rushers go after the ball and the blockers look
        for someone else."""
        cfg = self.cfg
        rushers = [d for d in self.rushers if d not in self.scripted]
        used: set[int] = set()
        for o in (LT, LG, C, RG, RT):
            if o in self.scripted:
                continue
            x, y = self.pos0(o)
            d = self.nearest(x, y + 1.5, rushers, used)
            if d < 0 and run:
                d = self.nearest(x, y + 4, list(range(D0, D0 + 11)), self.scripted | used)
            if d < 0:
                d = self.nearest(x, y + 1.5, rushers or self.rushers, set())
            m = self.mv[o]
            m.then(0.0, BLOCK, d, frac=cfg.speed.run)
            used.add(d)
            if run:
                m.then(until + 0.8, BLOCK, -1, frac=cfg.speed.run)
            else:  # it's away: they turn and go after it
                m.then(until + 0.3 + 0.4 * self.rnd(), BALL, frac=0.7)
                m.stop = 4.0 + 5.0 * self.rnd()
        res = self.tr.res
        drive = max(-1.5, min(2.0, 0.25 * res.yards)) if run and res is not None else 0.0
        for d in rushers:
            m = self.mv[d]
            x, y = self.pos0(d)
            tx = x + (rush_to[0] - x) * (0.5 if run else 0.3)
            m.due = until
            m.then(0.0, RUSH, tx, y - 0.4 + drive if run else rush_to[1], 0.7)
            m.then(until, BALL, frac=cfg.speed.run)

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
                m.then(0.0, ZONE, zx, zy, cfg.speed.run)
            else:
                x, y = self.pos0(d)
                m.then(0.0, ZONE, x, y + 1.5, cfg.speed.jog)
            if catch is not None:
                m.then(ball_at + 0.15, PT, catch[0], catch[1], cfg.speed.burst)
                m.near = 1.5 + 2.5 * self.rnd()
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
            # the fake carried out, he looks for someone to block
            rb.then(rb.end, BLOCK, -1, frac=cfg.speed.run)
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
            self.follow(QB, qb.end)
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
            self.follow(QB, qb.end + 0.4)
        cm = mv[ci]
        cm.hold(start)
        # to the hole (met behind the line, he never gets there)
        t_hole = cm.go(hole, self.los + min(-0.4, res.yards - 0.6), cfg.speed.run)
        self.scripted.update({QB, ci} | ({RB} if keep or pitch else set()))
        drift = d * self.u(0.0, 3.0) * min(1.0, abs(res.yards) / 10.0)
        ex = hole + drift
        if res.oob:
            ex = 0.5 if (hole < 26.65) else 52.8
        end = self.end_spot(res.yards, res.td, res.safety, ex)
        tackler = _index(tr.def_men, res.tackler, D0)
        assist = _index(tr.def_men, res.assist, D0)
        t_end = self.carry(ci, cm.end, end, self.encounters(res, D0), 1, {tackler, assist},
                           res.oob)
        t = t_end if res.td else self.tackle(ci, tackler, assist, t_end, 1)
        self.line((hole, self.los - 1.0), t_hole, True)
        taken = set(self.scripted) | set(self.rushers)
        for o in (X, Z, SLOT, Y, RB):
            if o in self.scripted:
                continue
            x, y = self.pos0(o)
            target = self.nearest(x, y + 6, list(range(D0, D0 + 11)), taken)
            taken.add(target)
            mv[o].then(0.1 * self.rnd(), BLOCK, target, frac=cfg.speed.run)
            mv[o].then(t_hole + 1.5, BLOCK, -1, frac=cfg.speed.run)
        for dd in range(D0, D0 + 11):
            if dd not in self.scripted and dd not in self.rushers:
                self.react(dd, 0.4 + 0.2 * self.rnd())
                mv[dd].then(mv[dd].end, BALL, frac=cfg.speed.run)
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
        kinds: list[tuple[str, str | None]] = []
        if safety:
            kinds.append(("safety", None))
        if oob:
            kinds.append(("out_of_bounds", None))
        elif tackler >= 0:  # he brings him down: both to the ground, the tackler up first
            e = sc.hit(t, "tackle", tackler, ci, down_for=self.cfg.down.tackler)
            if res.yards <= 0 or res.fumble or caught:
                sc.event(t, "big_hit", None, who=tackler, on=ci, dir=e["dir"], force=e["force"])
        else:
            kinds.append(("tackle", None))
            sc.ground(ci, t + 0.15)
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
        self.zones = align.zone_marks(call, los)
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
        others: list[int] = []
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
                others.append(o)
        for o in others:  # they keep working till the ball gets there
            self.work(o, (t_catch if catch_xy is not None else t_throw) + 0.3)
        if res.throwaway or catch_xy is None or target < 0:
            self.cover_reads(t_throw, -1)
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
        # the covering man, at the target's separation; every other read's man at his
        cover = _index(tr.def_men, res.defender, D0)
        if picked:
            cover = _index(tr.def_men, res.interceptor, D0)
        if cover >= 0:
            t_look = res.t_reads[res.read] if isinstance(res, PassResult) and \
                0 <= res.read < len(res.t_reads) else None
            self.trail(cover, target, t_catch, 0.3 if (picked or res.pbu is not None)
                       else self.sep_yards(res.sep), t_look, picked)
        for d in self.cover_reads(t_throw, target):
            if d != cover:  # he breaks on the throw, then pursues
                m = mv[d]
                m.then(t_throw + 0.15, PT, cx, cy, cfg.speed.burst)
                m.near = 1.5 + 2.0 * self.rnd()
                m.then(t_catch + 0.2, BALL, frac=cfg.speed.run)
                m.stop = 1.0 + 2.0 * self.rnd()
        marks = {s: o for s, o in align.man_marks(call).items()}
        zones = self.zones
        self.line((qx, qy + 1.8), t_catch, False)
        self.blockers()
        if picked:
            self.follow(QB, t_catch + 0.2)
            self.interception(cover, target, t_catch, cx, cy, marks, zones, t_throw)
            return
        if not caught:
            mv[QB].then(t_catch + 0.2, COAST)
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
        self.follow(QB, t_catch + 0.3)
        sc.ball.hold(t_catch, target)
        sc.event(t_catch, "catch")
        tackler = _index(tr.def_men, res.tackler, D0)
        assist = _index(tr.def_men, res.assist, D0)
        ex = cx + (cx - self.bx) * 0.15 + self.u(-2.0, 2.0)
        if res.oob:
            ex = 0.5 if cx < 26.65 else 52.8
        end = self.end_spot(res.yards, res.td, False, ex)
        t_end = self.carry(target, t_catch + 0.1, end, self.encounters(res, D0), 1,
                           {tackler, assist, cover}, res.oob)
        t = t_end if res.td else self.tackle(target, tackler, assist, t_end, 1)
        if cover >= 0 and cover not in (tackler, assist):
            mv[cover].then(mv[cover].end, BALL, frac=cfg.speed.burst)
        self.secondary(t_catch, marks, zones, t_throw, (cx, cy))
        self.receivers_after(t_catch + 0.2, block=True)
        self.outcome(target, t, end, res.td, False, res.oob, tackler)

    def _ball_end(self) -> tuple[float, float]:
        seg = self.sc.ball.segs[-1]
        return seg[6], seg[7]

    def trail(self, d: int, o: int, t_end: float, gap: float, t_look: float | None = None,
              onto: bool = False) -> None:
        """The covering defender stays with receiver ``o``: from where he lines up he closes
        (or gives ground) to ``gap`` yards off him by ``t_look`` (when the quarterback looks
        there; else ``t_end``) and keeps that till ``t_end``, on the side he played him from
        (on him at the end, ``onto``: a pick or a breakup)."""
        dm, rm = self.mv[d], self.mv[o]
        sx, sy = dm.last
        t = dm.end
        x0, y0 = rm.at(t)
        ux, uy = sx - x0, sy - y0
        d0 = math.hypot(ux, uy)
        if d0 < 0.3:
            ux, uy, d0 = 0.0, 1.0, 0.3
        else:
            ux, uy = ux / d0, uy / d0
        look = max(0.4, t_look if t_look is not None else t_end)
        step = self.cfg.pass_.work.beat
        while t < t_end - 1e-9:
            t = min(t_end, t + step)
            k = min(1.0, t / look)
            mag = d0 + (gap - d0) * k
            if onto and t >= t_end - 1e-9:
                mag = 0.3
            rx, ry = rm.at(t)
            dm.go_by(rx + ux * mag, ry + uy * mag, t)
        self.scripted.add(d)

    def cover_reads(self, until: float, target: int) -> list[int]:
        """Every read but the target's is covered as the engine resolved it: its covering
        defender stays at its separation (``PassResult.seps``) until ``until``. Returns them."""
        res, play = self.tr.res, self.tr.play
        if not isinstance(res, PassResult) or play is None:
            return []
        rush = set(self.rushers)
        out = []
        for j, r in enumerate(play.reads):
            if j >= len(res.seps) or j >= len(res.covers) or res.covers[j] < 0:
                continue
            o, d = r.spot, D0 + res.covers[j]
            if o == target or d in rush or d in self.scripted or self.mv[o].end < 0.5:
                continue
            look = res.t_reads[j] if j < len(res.t_reads) else None
            self.trail(d, o, until, self.sep_yards(res.seps[j]), look)
            out.append(d)
        return out

    def work(self, o: int, until: float) -> None:
        """After his route's last step receiver ``o`` keeps working till ``until``: against
        zone he settles in the window between the zone defenders and shuffles in it, in the
        quarterback's sight; against man he keeps running, stems and breaks back to the ball."""
        m = self.mv[o]
        cfg = self.cfg
        call = self.tr.call
        assert call is not None
        wk = cfg.pass_.work
        if m.end >= until - 0.15:
            return
        x, y = m.last
        qx = self.mv[QB].at(m.end)[0]
        if not call.coverage.is_man:
            zones = list(self.zones.values())
            best, score = x, -math.inf
            for dx in (-4.0, -2.0, 0.0, 2.0, 4.0):
                nx = min(WIDTH - 2.5, max(2.5, x + dx))
                room = min((math.hypot(nx - zx, y - zy) for zx, zy in zones), default=6.0)
                s = min(room, 8.0) - 0.12 * abs(dx)
                if s > score:
                    best, score = nx, s
            sy = y - wk.settle  # a half step back toward the ball
            m.go(best, sy, cfg.speed.jog)
            side = 1.0 if qx >= best else -1.0
            while m.end < until - 0.05:
                m.go_by(clamp_x(best + side * wk.shuffle), sy, m.end + wk.beat)
                side = -side
            return
        # man: he keeps running his line, then breaks back toward the quarterback, and again
        px, py = (m.wp[-2][1], m.wp[-2][2]) if len(m.wp) >= 2 else (x, y - 1.0)
        dx, dy = x - px, y - py
        n = math.hypot(dx, dy) or 1.0
        dx, dy = dx / n, dy / n
        legs = 0
        while m.end < until - 0.05 and legs < 8:
            legs += 1
            if legs % 2:  # run on
                if (x < 5.0 and dx < 0) or (x > WIDTH - 5.0 and dx > 0) or y > 106.0:
                    dx, dy = 0.0, 1.0 if y < 100.0 else 0.0
                    if dy == 0.0:
                        dx = 1.0 if x < self.bx else -1.0
                k = m.v * cfg.speed.run * wk.run
                x, y = clamp_x(x + dx * k), min(108.0, y + dy * k)
                m.go(x, y, cfg.speed.run)
            else:  # break back to the ball
                bx = (qx - x) / (abs(qx - x) or 1.0)
                x, y = clamp_x(x + bx * wk.back * 0.6), max(self.los + 1.0, y - wk.back)
                m.go(x, y, cfg.speed.run)
                dx, dy = bx, 0.0

    def scramble_drill(self, o: int, t_go: float, lane: float, t_cross: float) -> None:
        """The quarterback is out of the pocket: receiver ``o`` works back to him. A deep man
        comes back toward the line on his side, a short one runs upfield toward the sideline
        he's rolling to; once he's over the line they block."""
        m = self.mv[o]
        cfg = self.cfg
        self.work(o, t_go)
        m.hold(t_go)
        x, y = m.last
        if y - self.los > 10.0:
            tx, ty = x + (lane - x) * 0.35, max(self.los + 5.0, y - 7.0)
        else:
            tx, ty = x + (lane - x) * 0.25 + (3.0 if lane > x else -3.0), y + 5.0
        m.go(clamp_x(tx), min(108.0, ty), cfg.speed.run)
        self.scripted.add(o)
        m.then(max(m.end, t_cross), BLOCK, -1, frac=cfg.speed.run)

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
        self.sc.event(got, "pressure", who=rusher)
        if got >= t_throw - 0.05:  # he hits him as he lets it go: the quarterback goes down
            self.sc.hit(got, "qb_hit", rusher, QB, down_for=self.cfg.down.tackler)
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
                self.mv[o].then(0.0, BLOCK, d, frac=cfg.speed.run)

    def receivers_after(self, t: float, block: bool) -> None:
        """After the ball's caught by someone else they block downfield: each takes the nearest
        defender to him nobody has (``block``); after an incompletion they pull up."""
        cfg = self.cfg
        for o in (X, Z, SLOT, Y, RB):
            if o in self.scripted:
                continue
            m = self.mv[o]
            if block:
                m.then(t, BLOCK, -1, frac=cfg.speed.run)
            else:
                m.then(t, COAST)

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
        self.secondary(t_land, align.man_marks(call), self.zones)
        self.receivers_after(t_land, block=False)
        sc.event(t_land, "incomplete")
        self.flag(min(t_land, 1.5))
        self.finish(t_land)

    def _routes_to(self, routes: dict[int, list[tuple[float, float]]], until: float) -> None:
        """Everyone out on a route runs it (the play's own) and keeps working till ``until``."""
        play = self.tr.play
        assert play is not None
        names = {r.spot: r.route for r in play.reads}
        for o, pts in routes.items():
            self.run_route(o, pts, names.get(o, "go"), 0.2)
            self.work(o, until)

    def sack(self, rusher: int, t_set: float, routes: dict[int, list[tuple[float, float]]]) -> None:
        tr, sc, cfg = self.tr, self.sc, self.cfg
        res, call = tr.res, tr.call
        assert res is not None and call is not None
        qb = self.mv[QB]
        t_p = max(res.t_pressure, 1.0)
        self._routes_to(routes, t_p + 0.3)
        self.cover_reads(t_p, -1)
        spot = (clamp_x(qb.last[0] + self.u(-1.5, 1.5)), self.los + res.yards)
        if res.safety:
            spot = (spot[0], min(spot[1], -0.6))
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
            sc.hit(t_sack, "sack", rusher, QB, down_for=cfg.down.sacker)
        else:
            sc.event(t_sack, "sack")
            sc.ground(QB, t_sack + 0.15)
        self.line((spot[0], spot[1] + 1.5), t_sack, False)
        self.blockers()
        self.secondary(t_sack + 0.3, align.man_marks(call), self.zones)
        self.receivers_after(t_sack + 0.3, block=False)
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
        t_go = max(res.t_pressure, t_set)
        self._routes_to(routes, t_go)
        self.cover_reads(t_go, -1)
        qb.hold(t_go)
        sc.event(t_go, "scramble")
        d = 1.0 if self.rnd() < 0.5 else -1.0
        lane = clamp_x(qb.last[0] + d * self.u(4.0, 7.0))
        t_cross = qb.go(lane, self.los - 0.5, cfg.speed.run)
        for o in routes:
            if o not in self.scripted:
                self.scramble_drill(o, t_go, lane, t_cross)
        ex = lane + d * self.u(0.0, 3.0)
        if res.oob:
            ex = 0.5 if d < 0 else 52.8
        end = self.end_spot(res.yards, res.td, res.safety, ex)
        tackler = _index(tr.def_men, res.tackler, D0)
        assist = _index(tr.def_men, res.assist, D0)
        if rusher >= 0:
            m = self.mv[rusher]
            m.go_by(m.last[0], self.los - 0.5, t_go * 0.6)
            m.go_by(qb.wp[-2][1] + 1.0, qb.wp[-2][2] + 1.0, t_go + 0.2)
            m.then(m.end, BALL, frac=cfg.speed.run)
            self.scripted.add(rusher)
        t_end = self.carry(QB, qb.end, end, self.encounters(res, D0), 1,
                           {tackler, assist, rusher}, res.oob)
        t = t_end if res.td else self.tackle(QB, tackler, assist, t_end, 1)
        self.line((qb.wp[1][1], self.los - 5.0), t_go, False)
        self.blockers()
        self.secondary(t_go + 0.3, align.man_marks(call), self.zones)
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
        t_end = self.carry(d, t_catch + 0.1, end, [], -1, set())
        self.scripted.add(d)
        offense = [i for i in (X, Z, SLOT, Y, RB, QB) if i != o]
        t = t_end
        tk = -1
        if not res.def_td:
            tk = self.nearest(end[0], end[1], offense, set())
            t = self.tackle(d, tk, -1, t_end, -1)
        for i in range(11):
            if i not in self.scripted:
                self.mv[i].then(t_catch + 0.2, BALL, frac=cfg.speed.run)
        self.secondary(t_catch + 0.2, marks, zones, t_throw, (cx, cy))
        for dd in range(D0, D0 + 11):  # his own side turns and blocks for him
            if dd not in self.scripted:
                self.mv[dd].then(t_catch + 0.3 + 0.3 * self.rnd(), BLOCK, -1,
                                 frac=cfg.speed.run)
        if res.def_td:
            self.finish(t, [("td", None)])
            return
        if tk >= 0:
            sc.hit(t, "tackle", tk, d, down_for=cfg.down.tackler)
            self.finish(t)
        else:
            sc.ground(d, t + 0.15)
            self.finish(t, [("tackle", None)])

    # --- the rest --------------------------------------------------------------------------------

    def kneel(self) -> None:
        sc = self.sc
        t = self.snap()
        qb = self.mv[QB]
        qb.go_by(qb.last[0], self.los - 1.0, max(0.6, t + 0.4))
        sc.event(qb.end, "kneel")
        self.clinch(qb.end)
        self.finish(qb.end + 0.4)

    def spike(self) -> None:
        sc = self.sc
        t = self.snap()
        qx, qy = self.mv[QB].last
        t_spike = t + 0.5
        sc.event(t_spike, "spike")
        sc.ball.fly(t_spike, t_spike + 0.2, (qx, qy, 1.5), (qx, qy + 0.5, 0.1))
        sc.ball.dead(t_spike + 0.2, qx, qy + 0.5)
        self.clinch(t_spike)
        self.finish(t_spike + 0.2)

    def clinch(self, t: float) -> None:
        """A kneel or a spike: the lines fire out and lean on each other till ``t``, the rest
        come up a step, and everyone eases off."""
        self.mv[QB].calm = math.inf
        self.line((self.bx, self.los), t, True)
        for i in range(1, 22):
            m = self.mv[i]
            if not m.phases:
                self.react(i, 0.6)
            m.phases = [ph for ph in m.phases if ph[0] < t]
            m.then(t, COAST)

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
