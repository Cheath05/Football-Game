"""The stage a snap is drawn on: 22 movers, the ball's track and the events, sampled into the
10 Hz frames of docs/LIVE.md's ``Anim``, plus who is on the ground when (``down``) and a kick's
phases and flight (``kick``).

A mover follows its scripted waypoints (timed, at speeds within his own top speed), then steers:
toward a point, the ball, or a man he is blocking or covering, never faster than his top speed
allows, gathering speed and slowing as a man does, and keeping off his own teammates. Nobody
stands and watches while the ball's live: a man who has got where he was going shuffles there on
his toes, a rusher works his blocker, a held-up defender sheds him after a while, and a man with
nobody to block looks for someone. The ball is held by a player, in flight on an arc, loose on
the ground, or dead.
"""

import math
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

HZ = 10
DT = 1.0 / HZ
WIDTH = 53.3
MID = WIDTH / 2.0
HASHES = (23.58, 29.75)

# Steering modes (a phase is (t_start, mode, a, b, frac))
PT = 0  # to the point (a, b)
BALL = 1  # pursue the ball carrier (or the ball), stopping ``stop`` yards short
MARK = 2  # stay at mover a's position plus (0, b): covering him
STAY = 3  # stand (before the snap, or by rule)
COAST = 4  # ease off: slow down over a second or so and walk on
BLOCK = 5  # get between mover a and the ball and stay on him; a = -1: look for a man to block
RUSH = 6  # to (a, b) through his blocker, there at about ``due``; then keep working
ZONE = 7  # drop to the landmark (a, b), then shade with the ball and any receiver near it

NEAR = 1.5  # a blocker this close to his man (yards) is on him


def clamp_x(x: float) -> float:
    return 0.6 if x < 0.6 else WIDTH - 0.6 if x > WIDTH - 0.6 else x


def clamp_y(y: float) -> float:
    return -9.5 if y < -9.5 else 109.5 if y > 109.5 else y


class Mover:
    __slots__ = ("beat", "calm", "due", "near", "phases", "rest", "shed", "stop", "v", "wp")

    def __init__(self, x: float, y: float, v: float, beat: float = 0.0, shed: float = 1.5
                 ) -> None:
        self.v = v  # top speed, yards a second
        self.wp: list[tuple[float, float, float]] = [(0.0, x, y)]
        self.phases: list[tuple[float, int, float, float, float]] = []
        self.stop = 1.2  # how close he closes on the ball carrier when pursuing
        self.rest = 0.0  # on the ground till then: nothing new is scripted before it
        self.near = 0.0  # how close he goes to a point he's sent to (PT)
        self.calm = 0.0  # till then, standing is standing (set for the kick, a holder)
        self.due = 0.0  # when a rusher is to be where he's going
        self.beat = beat  # where in its beat his footwork starts (radians)
        self.shed = shed  # how long a blocker holds him up (seconds)

    @property
    def end(self) -> float:
        """When his script ends."""
        return self.wp[-1][0]

    @property
    def last(self) -> tuple[float, float]:
        w = self.wp[-1]
        return w[1], w[2]

    def at(self, t: float) -> tuple[float, float]:
        """His scripted position at ``t`` (held before the first and after the last)."""
        wp = self.wp
        if t >= wp[-1][0]:
            return wp[-1][1], wp[-1][2]
        if t <= wp[0][0]:
            return wp[0][1], wp[0][2]
        lo, hi = 0, len(wp) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if wp[mid][0] <= t:
                lo = mid
            else:
                hi = mid
        t0, x0, y0 = wp[lo]
        t1, x1, y1 = wp[hi]
        k = (t - t0) / (t1 - t0) if t1 > t0 else 1.0
        return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k

    def time_to(self, x: float, y: float, frac: float) -> float:
        x0, y0 = self.last
        return math.hypot(x - x0, y - y0) / (self.v * frac)

    def go(self, x: float, y: float, frac: float, start: float | None = None) -> float:
        """Run from his last waypoint (after waiting until ``start``) to (x, y) at ``frac`` of his
        top speed; returns the arrival time."""
        if start is not None and start > self.end + 1e-9:
            self.hold(start)
        if self.rest > self.end + 1e-9:
            self.hold(self.rest)
        t = self.end + self.time_to(x, y, frac)
        self.wp.append((t, clamp_x(x), clamp_y(y)))
        return t

    def go_by(self, x: float, y: float, t: float) -> float:
        """Arrive at (x, y) at ``t``, or as soon after as his top speed allows; returns when."""
        if self.rest > self.end + 1e-9:
            self.hold(self.rest)
        earliest = self.end + self.time_to(x, y, 1.0)
        t = max(t, earliest)
        if t <= self.end + 1e-9:
            t = self.end + 0.05
        self.wp.append((t, clamp_x(x), clamp_y(y)))
        return t

    def hold(self, t: float) -> None:
        if t > self.end + 1e-9:
            x, y = self.last
            self.wp.append((t, x, y))

    def then(self, t: float, mode: int, a: float = 0.0, b: float = 0.0,
             frac: float = 0.85) -> None:
        """From ``t`` (once his script is over), steer: ``mode`` with its arguments."""
        self.phases.append((t, mode, a, b, frac))

    def cap(self) -> None:
        """Pull in any scripted waypoint he couldn't reach in time (nobody runs faster than his
        top speed): it's moved toward the one before."""
        wp = self.wp
        for i in range(1, len(wp)):
            t0, x0, y0 = wp[i - 1]
            t1, x1, y1 = wp[i]
            reach = self.v * (t1 - t0)
            d = math.hypot(x1 - x0, y1 - y0)
            if d > reach + 1e-6:
                k = reach / d
                wp[i] = (t1, x0 + (x1 - x0) * k, y0 + (y1 - y0) * k)


class Ball:
    """The ball's track: segments in time order."""

    HOLD, FLY, LOOSE, DEAD = 0, 1, 2, 3

    def __init__(self, gravity: float, hand: float) -> None:
        self.g = gravity
        self.hand = hand
        self.segs: list[tuple[Any, ...]] = []

    def hold(self, t: float, who: int) -> None:
        self.segs.append((self.HOLD, t, who))

    def fly(self, t0: float, t1: float, p0: tuple[float, float, float],
            p1: tuple[float, float, float]) -> None:
        self.segs.append((self.FLY, t0, t1, *p0, *p1))

    def loose(self, t0: float, t1: float, p0: tuple[float, float],
              p1: tuple[float, float]) -> None:
        self.segs.append((self.LOOSE, t0, t1, *p0, *p1))

    def dead(self, t: float, x: float, y: float, h: float = 0.15) -> None:
        self.segs.append((self.DEAD, t, x, y, h))

    def at(self, t: float, pos: list[list[float]]) -> tuple[float, float, float, int]:
        seg = self.segs[0]
        for s in self.segs:
            if s[1] <= t + 1e-9:
                seg = s
            else:
                break
        kind = seg[0]
        if kind == self.HOLD:
            p = pos[seg[2]]
            return p[0], p[1], self.hand, seg[2]
        if kind == self.FLY:
            _, t0, t1, x0, y0, h0, x1, y1, h1 = seg
            if t >= t1:
                return x1, y1, h1, -1
            k = (t - t0) / (t1 - t0)
            h = h0 + (h1 - h0) * k + 0.5 * self.g * (t - t0) * (t1 - t)
            return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k, h, -1
        if kind == self.LOOSE:
            _, t0, t1, x0, y0, x1, y1 = seg
            k = min(1.0, (t - t0) / (t1 - t0)) if t1 > t0 else 1.0
            h = 0.15 + 0.6 * abs(math.sin(k * 9.0)) * (1.0 - k)
            return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k, h, -1
        _, _, x, y, h = seg
        return x, y, h, -1


class Scene:
    """Everything a snap's picture is made of (see the module's docstring)."""

    def __init__(self, cfg: SimpleNamespace, rnd: Callable[[], float], los: float,
                 bx: float) -> None:
        self.cfg = cfg
        self.rnd = rnd
        self.los = los
        self.bx = bx
        self.movers: list[Mover] = []
        self.ids: list[int] = []
        self.roles: list[str] = []
        self.ball = Ball(cfg.ball.gravity, cfg.ball.hand_height)
        self.events: list[dict[str, Any]] = []
        self.end = 3.0  # the whistle
        self.tags: list[str] = []  # the play's tags (a touchdown, a turnover...)
        self.downs: list[tuple[int, float, float]] = []  # (who, from, to): on the ground
        self.kick: dict[str, Any] | None = None  # a kick's phases and flight (Anim.kick)

    def add(self, pid: int, role: str, x: float, y: float, speed: float) -> Mover:
        sp = self.cfg.speed
        k = (speed - sp.low) / (sp.high - sp.low)
        k = 0.0 if k < 0.0 else 1.0 if k > 1.0 else k
        lo, hi = self.cfg.steer.shed
        m = Mover(clamp_x(x), clamp_y(y), sp.slow + (sp.fast - sp.slow) * k,
                  2.0 * math.pi * self.rnd(), lo + (hi - lo) * self.rnd())
        self.movers.append(m)
        self.ids.append(pid)
        self.roles.append(role)
        return m

    def est(self, i: int, t: float, tx: float, ty: float) -> tuple[float, float]:
        """Where mover ``i`` is about at ``t``: on his script, or (past it) closing on (tx, ty)
        at a run from where it ends."""
        m = self.movers[i]
        if t <= m.end + 1e-9:
            return m.at(t)
        x, y = m.last
        dx, dy = tx - x, ty - y
        d = math.hypot(dx, dy)
        go = m.v * self.cfg.speed.run * (t - max(m.end, 0.4))
        if go <= 0.0 or d < 1e-6:
            return x, y
        k = min(1.0, go / d)
        return x + dx * k, y + dy * k

    def angle(self, d: int, x: float, y: float, t: float, frac: float | None = None,
              on: int = -1) -> float:
        """Mover ``d`` takes his angle to (x, y) to be there at ``t``. With time to spare he flows
        with the carrier (``on``) on his way, sliding across the field with him and closing, then
        bursts to the spot when he has to (as fast as he needs, at most ``frac`` of his top
        speed). Returns when he gets there."""
        m = self.movers[d]
        frac = self.cfg.speed.burst if frac is None else frac
        if on >= 0 and t - m.time_to(x, y, frac) > m.end + 0.15:
            c, st = self.movers[on], self.cfg.steer
            sx, sy = m.last
            t0 = m.end
            cx0, _ = c.at(t0)
            while True:
                tn = m.end + st.flow_step
                if tn >= t:
                    break
                g = st.flow_close * (tn - t0) / (t - t0)
                slide = st.flow_slide * (c.at(tn)[0] - cx0) * (1.0 - g)
                nx, ny = clamp_x(sx + (x - sx) * g + slide), sy + (y - sy) * g
                if tn + math.hypot(x - nx, y - ny) / (m.v * frac) >= t - 0.05:
                    break
                if m.go_by(nx, ny, tn) > tn + 1e-6:
                    break
        return m.go_by(x, y, t)

    def event(self, t: float, kind: str, text: str | None = None, who: int = -1,
              **extra: Any) -> dict[str, Any]:
        """An event at ``t``; ``who`` is the player it's about (an index, 0-21), if any;
        ``extra`` adds fields (``on``, ``dir``, ``force``...). Returns it."""
        e: dict[str, Any] = {"t": round(t, 2), "kind": kind}
        if text:
            e["text"] = text
        if who >= 0:
            e["who"] = who
        e.update(extra)
        self.events.append(e)
        return e

    def ground(self, who: int, t: float, until: float | None = None) -> None:
        """Player ``who`` goes to the ground at ``t`` and is up again at ``until`` (None: he
        stays down to the end of the picture). He doesn't move while he's down."""
        if who < 0:
            return
        self.downs.append((who, t, math.inf if until is None else until))
        if until is None:
            return
        # whatever he was scripted to do from then on waits until he's up
        m = self.movers[who]
        dur = until - t
        x, y = m.at(t)
        wp = [w for w in m.wp if w[0] <= t]
        wp.append((t, x, y))
        wp += [(w[0] + dur, w[1], w[2]) for w in m.wp if w[0] > t]
        m.wp = wp
        m.phases = [(ph[0] + dur if ph[0] > t else ph[0], *ph[1:]) for ph in m.phases]
        m.rest = max(m.rest, until)

    def hit(self, t: float, kind: str, who: int, on: int, text: str | None = None,
            fall: bool = True, down_for: float | None = 0.9) -> dict[str, Any]:
        """A collision at ``t``: ``who`` (the tackler, or the man who missed) hits ``on`` (the
        carrier). The event carries the hit's direction (``dir``: the tackler's unit heading
        into the carrier) and ``force`` (0-1: the closing speed, from the scripts). The carrier
        goes down with ``fall``; the hitter goes down for ``down_for`` seconds (None: he
        stays down)."""
        mv = self.movers
        dx = dy = 0.0
        force = 0.3
        if 0 <= who < len(mv) and 0 <= on < len(mv):
            a, b = mv[who], mv[on]
            ax0, ay0 = a.at(t - 0.2)
            ax1, ay1 = a.at(t)
            bx0, by0 = b.at(t - 0.2)
            bx1, by1 = b.at(t)
            vx, vy = (ax1 - ax0) / 0.2, (ay1 - ay0) / 0.2
            wx, wy = (bx1 - bx0) / 0.2, (by1 - by0) / 0.2
            n = math.hypot(vx, vy)
            if n < 0.5:  # standing: the line from him to the carrier
                vx, vy = bx1 - ax1, by1 - ay1
                n = math.hypot(vx, vy)
            if n > 1e-6:
                dx, dy = vx / n, vy / n
            force = min(1.0, math.hypot(vx - wx, vy - wy) / 14.0 + 0.15)
        e = self.event(t, kind, text, who=who, on=on, dir=[round(dx, 2), round(dy, 2)],
                       force=round(force, 2))
        if fall:
            self.ground(on, t + 0.15)
        if down_for is not None:
            self.ground(who, t + 0.1, t + 0.1 + down_for)
        elif who >= 0:
            self.ground(who, t + 0.1)
        return e

    def footwork(self, m: Mover, n: int) -> list[tuple[float, float]]:
        """Mover ``m``'s scripted positions, a frame at a time to the end of his script (``n`` at
        most): his path with its corners rounded, and short quick steps where it has him wait."""
        st = self.cfg.steer
        wp = m.wp
        last = min(n, math.ceil(wp[-1][0] * HZ - 1e-6) + 1)
        raw: list[tuple[float, float]] = []
        j = 0
        for k in range(last):
            t = k * DT
            while j < len(wp) - 2 and wp[j + 1][0] < t:
                j += 1
            if j + 1 >= len(wp):
                raw.append((wp[j][1], wp[j][2]))
                continue
            t0, x0, y0 = wp[j]
            t1, x1, y1 = wp[j + 1]
            span = t1 - t0
            q = min(1.0, max(0.0, (t - t0) / span)) if span > 0 else 1.0
            x, y = x0 + (x1 - x0) * q, y0 + (y1 - y0) * q
            if span >= 0.4 and t > m.calm:
                slow = 1.0 - math.hypot(x1 - x0, y1 - y0) / span / st.lively
                if slow > 0.0:  # waiting (or as good as): on his toes, back on the path by its end
                    env = slow * min(1.0, (t - max(t0, m.calm)) / 0.25, (t1 - t) / 0.25)
                    if env > 0.0:
                        th = m.beat + st.beat * t
                        x = clamp_x(x + env * st.bounce * math.sin(th))
                        y += env * st.bounce * 0.5 * math.sin(2.0 * th)
            raw.append((x, y))
        out = raw[:]
        for k in range(1, len(raw) - 1):
            (ax, ay), (cx, cy), (bx, by) = raw[k - 1], raw[k], raw[k + 1]
            out[k] = (0.2 * ax + 0.6 * cx + 0.2 * bx, 0.2 * ay + 0.6 * cy + 0.2 * by)
        return out

    def look(self, i: int, pos: list[list[float]], busy: list[int], down: list[bool],
             bx: float, by: float) -> int:
        """Who mover ``i``, with nobody of his own, goes to block: the nearest opponent on his
        feet nobody else has, those nearer the ball first."""
        lo = 11 if i < 11 else 0
        x, y = pos[i]
        best, score = -1, 30.0
        for d in range(lo, lo + 11):
            if down[d] or (busy[d] >= 0 and busy[d] != i):
                continue
            q = pos[d]
            s = abs(q[0] - x) + abs(q[1] - y) + 0.3 * (abs(q[0] - bx) + abs(q[1] - by))
            if s < score:
                best, score = d, s
        return best

    def anim(self) -> dict[str, Any]:
        """Sample the scene into the Anim of docs/LIVE.md."""
        movers, cfg, st = self.movers, self.cfg, self.cfg.steer
        for m in movers:
            m.cap()
            m.phases.sort(key=lambda ph: ph[0])
        n = int((self.end + cfg.after) * HZ) + 1
        pos = [[m.wp[0][1], m.wp[0][2]] for m in movers]
        vel = [[0.0, 0.0] for _ in movers]
        pre = [round(v, 2) for p in pos for v in p]
        frames: list[list[float]] = []
        ball = self.ball
        pbx, pby = self.bx, self.los
        hypot, sin, cos = math.hypot, math.sin, math.cos
        end_t = (n - 1) * DT
        downs = sorted((w, a, min(b, end_t + DT)) for w, a, b in self.downs if a <= end_t)
        down_at: list[list[tuple[float, float]]] = [[] for _ in movers]
        for who, a, b in downs:
            down_at[who].append((a, b))
        script = [self.footwork(m, n) for m in movers]
        nm = len(movers)
        room = st.room
        mates = [[(o, pos[o]) for o in range(nm) if o != i and (o < 11) == (i < 11)]
                 for i in range(nm)]
        man = [-1] * nm  # who each blocker has
        held = [-1] * nm  # the blocker on each man (a frame old)
        since = [0.0] * nm  # how long he's been held up
        on: list[list[float]] = []  # the blocks: [blocker, man, from, to]
        now: dict[tuple[int, int], int] = {}
        for k in range(n):
            t = k * DT
            steering: list[int] = []
            down = [False] * nm
            for i in range(nm):
                p, v = pos[i], vel[i]
                if down_at[i] and any(a <= t <= b for a, b in down_at[i]):
                    down[i] = True  # on the ground: he stays where he fell
                    v[0] = v[1] = 0.0
                elif k < len(script[i]):
                    x, y = script[i][k]
                    v[0], v[1] = (x - p[0]) * HZ, (y - p[1]) * HZ
                    p[0], p[1] = x, y
                elif down_at[i] and any(0.0 < a - t <= 0.25 for a, _ in down_at[i]):
                    v[0] = v[1] = 0.0  # hit: he's going down here
                else:
                    steering.append(i)
            bx, by, bh, carrier = ball.at(t, pos)
            vx, vy = (bx - pbx) * HZ, (by - pby) * HZ
            pbx, pby = bx, by
            taken = [-1] * nm
            for i in steering:
                if man[i] >= 0 and not down[man[i]]:
                    taken[man[i]] = i
            for i in steering:
                m = movers[i]
                mode, a, b, frac = COAST, 0.0, 0.0, 0.5
                for ph in m.phases:
                    if ph[0] <= t + 1e-9:
                        _, mode, a, b, frac = ph
                    else:
                        break
                p, v = pos[i], vel[i]
                if mode == STAY or t < m.calm:
                    v[0] = v[1] = 0.0
                    continue
                top = m.v * frac
                x, y = p
                dx = dy = 0.0  # the way he wants to go, yards a second
                th = m.beat + st.beat * t
                if mode == BALL:  # an angle: where the carrier will be when he gets there
                    ox, oy = bx - x, by - y
                    d = hypot(ox, oy)
                    if d <= m.stop + 0.3:  # there: he goes with him, a step off
                        dx, dy = 0.9 * vx, 0.9 * vy
                    else:
                        lead = min(1.5, d / top)
                        ox, oy = ox + lead * vx, oy + lead * vy
                        d0 = hypot(ox, oy) or 1.0
                        go = min(top, 4.0 * (d - m.stop) + hypot(vx, vy))
                        dx, dy = ox / d0 * go, oy / d0 * go
                elif mode == MARK:
                    q, w = pos[int(a)], vel[int(a)]
                    dx, dy = w[0] + 3.5 * (q[0] - x), w[1] + 3.5 * (q[1] + b - y)
                elif mode == BLOCK:
                    d = int(a) if a >= 0 else man[i]
                    if d < 0 or down[d] or (a < 0 and (k + i) % 5 == 0):
                        d = self.look(i, pos, taken, down, bx, by)
                    man[i] = d
                    if d < 0:  # nobody left: he goes with the play
                        ox, oy = bx - x, by - y
                        d0 = hypot(ox, oy) or 1.0
                        go = min(top, 2.0 * max(0.0, d0 - 4.0))
                        dx, dy = ox / d0 * go, oy / d0 * go
                    else:
                        taken[d] = i
                        q, w = pos[d], vel[d]
                        ox, oy = bx - q[0], by - q[1]
                        d0 = hypot(ox, oy) or 1.0
                        r = min(st.arm, 0.6 * d0)
                        ox, oy = q[0] + ox / d0 * r - x, q[1] + oy / d0 * r - y
                        dx, dy = 0.8 * w[0] + 4.0 * ox, 0.8 * w[1] + 4.0 * oy
                elif mode == COAST:
                    s = hypot(v[0], v[1])
                    if s > 0.4:
                        go = max(st.walk, s - st.ease * DT)
                        dx, dy = v[0] / s * go, v[1] / s * go
                else:  # PT, RUSH, ZONE
                    tx, ty = a, b
                    if mode == RUSH:
                        tx += st.weave * sin(0.6 * th)
                    elif mode == ZONE:
                        s = 0.22 * (bx - a)
                        tx += -4.0 if s < -4.0 else 4.0 if s > 4.0 else s
                        for o in range(6, 11) if i >= 11 else ():
                            q = pos[o]
                            if abs(q[0] - a) < 7.0 and abs(q[1] - b) < 6.0:
                                tx, ty = tx + 0.35 * (q[0] - tx), ty + 0.35 * (q[1] - ty)
                                break
                    ox, oy = tx - x, ty - y
                    d = hypot(ox, oy)
                    if d > m.near + 0.25:
                        go = min(top, 3.0 * (d - m.near))
                        if mode == RUSH:  # paced, so the pocket closes as the play goes
                            go = min(go, max(st.grind, d / max(0.3, m.due - t)))
                        dx, dy = ox / d * go, oy / d * go
                if held[i] >= 0 and mode in (BALL, RUSH):
                    since[i] += DT
                    if since[i] < m.shed:  # held up: he works across his man's face
                        s = hypot(dx, dy)
                        lim = m.v * cfg.speed.push
                        if s > lim:
                            dx, dy = dx / s * lim, dy / s * lim
                        dx += st.wrestle * cos(0.8 * th)
                s = hypot(dx, dy)
                if s < st.walk:  # on his toes
                    dx += st.shuffle * cos(th)
                    dy += 0.35 * st.shuffle * cos(2.0 * th)
                # off his own men
                for o, q in mates[i]:
                    ox = x - q[0]
                    if ox > room or ox < -room:
                        continue
                    oy = y - q[1]
                    if oy > room or oy < -room or down[o]:
                        continue
                    d = hypot(ox, oy)
                    if d >= room:
                        continue
                    if d < 0.05:
                        ox, oy, d = (1.0 if i > o else -1.0), 0.0, 1.0
                    push = st.shove * (1.0 - d / room)
                    dx += ox / d * push
                    dy += oy / d * push
                s = hypot(dx, dy)
                if s > top:
                    dx, dy = dx / s * top, dy / s * top
                # he gathers speed, slows and turns as a man can
                ox, oy = dx - v[0], dy - v[1]
                s = hypot(ox, oy)
                lim = st.accel * DT
                if s > lim:
                    ox, oy = ox / s * lim, oy / s * lim
                nx, ny = clamp_x(x + (v[0] + ox) * DT), clamp_y(y + (v[1] + oy) * DT)
                v[0], v[1] = (nx - x) * HZ, (ny - y) * HZ
                p[0], p[1] = nx, ny
            # who's on whom
            held = [-1] * nm
            for i in steering:
                d = man[i]
                if d < 0 or down[d] or down[i]:
                    continue
                p, q = pos[i], pos[d]
                if hypot(p[0] - q[0], p[1] - q[1]) > NEAR or t > self.end:
                    continue
                held[d] = i
                g = now.get((i, d), -1)
                if g >= 0 and t - on[g][3] <= 0.31:
                    on[g][3] = t
                else:
                    now[(i, d)] = len(on)
                    on.append([i, d, t, t])
            row = [round(t, 2), round(bx, 2), round(by, 2), round(bh, 2), carrier]
            for p in pos:
                row.append(round(p[0], 2))
                row.append(round(p[1], 2))
            frames.append(row)
        self.events.sort(key=lambda e: e["t"])
        out: dict[str, Any] = {
            "hz": HZ, "ids": list(self.ids), "roles": list(self.roles), "pre": pre,
            "frames": frames, "events": self.events,
            "down": [[who, round(a, 2), round(b, 2)] for who, a, b in downs],
            "blocks": [[i, d, round(a, 1), round(b, 1)] for i, d, a, b in on if b - a >= 0.19]}
        if self.kick is not None:
            out["kick"] = self.kick
        return out
