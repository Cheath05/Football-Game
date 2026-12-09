"""The stage a snap is drawn on: 22 movers, the ball's track and the events, sampled into the
10 Hz frames of docs/LIVE.md's ``Anim``, plus who is on the ground when (``down``) and a kick's
phases and flight (``kick``).

A mover follows its scripted waypoints (timed, at speeds within his own top speed), then steers:
toward a point, the ball, or a man he is blocking or covering, never faster than his top speed
allows. The ball is held by a player, in flight on an arc, loose on the ground, or dead.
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
MARK = 2  # stay at mover a's position plus (0, b): a blocker in front of his man
STAY = 3  # stand
DRIFT = 4  # move by (a, b) yards a second (an engaged pair giving ground)


def clamp_x(x: float) -> float:
    return 0.6 if x < 0.6 else WIDTH - 0.6 if x > WIDTH - 0.6 else x


def clamp_y(y: float) -> float:
    return -9.5 if y < -9.5 else 109.5 if y > 109.5 else y


class Mover:
    __slots__ = ("phases", "rest", "stop", "v", "wp")

    def __init__(self, x: float, y: float, v: float) -> None:
        self.v = v  # top speed, yards a second
        self.wp: list[tuple[float, float, float]] = [(0.0, x, y)]
        self.phases: list[tuple[float, int, float, float, float]] = []
        self.stop = 1.2  # how close he closes on the ball carrier when pursuing
        self.rest = 0.0  # on the ground till then: nothing new is scripted before it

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
        m = Mover(clamp_x(x), clamp_y(y), sp.slow + (sp.fast - sp.slow) * k)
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

    def angle(self, d: int, x: float, y: float, t: float, frac: float | None = None) -> float:
        """Mover ``d`` takes his angle to (x, y) to be there at ``t``: if he has time, a read
        step toward it where he is, then straight at the spot (as fast as he needs, at most
        ``frac`` of his top speed: the burst). Returns when he gets there."""
        m = self.movers[d]
        frac = self.cfg.speed.burst if frac is None else frac
        leave = t - m.time_to(x, y, frac)
        if leave > m.end + 0.15:
            sx, sy = m.last
            k = min(0.25, 1.5 / max(1.0, math.hypot(x - sx, y - sy)))
            m.go_by(sx + (x - sx) * k, sy + (y - sy) * k, leave)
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

    def anim(self) -> dict[str, Any]:
        """Sample the scene into the Anim of docs/LIVE.md."""
        movers = self.movers
        for m in movers:
            m.cap()
            m.phases.sort(key=lambda ph: ph[0])
        n = int((self.end + self.cfg.after) * HZ) + 1
        pos = [[m.wp[0][1], m.wp[0][2]] for m in movers]
        pre = [round(v, 2) for p in pos for v in p]
        frames: list[list[float]] = []
        ball = self.ball
        pbx, pby = self.bx, self.los
        hypot = math.hypot
        end_t = (n - 1) * DT
        downs = sorted((w, a, min(b, end_t + DT)) for w, a, b in self.downs if a <= end_t)
        down_at: list[list[tuple[float, float]]] = [[] for _ in movers]
        for w, a, b in downs:
            down_at[w].append((a, b))
        for k in range(n):
            t = k * DT
            steering: list[int] = []
            for i, m in enumerate(movers):
                if down_at[i] and any(a <= t <= b for a, b in down_at[i]):
                    continue  # on the ground: he stays where he fell
                if t <= m.wp[-1][0] + 1e-9 or not m.phases:
                    x, y = m.at(t)
                    pos[i][0] = x
                    pos[i][1] = y
                else:
                    steering.append(i)
            bx, by, bh, carrier = ball.at(t, pos)
            vx, vy = (bx - pbx) * HZ, (by - pby) * HZ
            pbx, pby = bx, by
            for i in steering:
                m = movers[i]
                phase = m.phases[0]
                for ph in m.phases:
                    if ph[0] <= t + 1e-9:
                        phase = ph
                    else:
                        break
                if phase[0] > t + 1e-9:  # his first phase hasn't started: he waits
                    continue
                _, mode, a, b, frac = phase
                p = pos[i]
                if mode == STAY:
                    continue
                if mode == DRIFT:
                    tx, ty = p[0] + a * DT, p[1] + b * DT
                    short = 0.0
                elif mode == PT:
                    tx, ty, short = a, b, 0.0
                elif mode == BALL:  # an angle: where the carrier will be when he gets there
                    lead = hypot(bx - p[0], by - p[1]) / (m.v * frac)
                    lead = 1.5 if lead > 1.5 else lead
                    tx, ty, short = bx + lead * vx, by + lead * vy, m.stop
                else:  # MARK
                    q = pos[int(a)]
                    tx, ty, short = q[0], q[1] + b, 0.0
                dx, dy = tx - p[0], ty - p[1]
                d = hypot(dx, dy) - short
                if d <= 0.0:
                    continue
                step = m.v * frac * DT
                if step > d:
                    step = d
                d0 = d + short
                p[0] = clamp_x(p[0] + dx / d0 * step)
                p[1] = clamp_y(p[1] + dy / d0 * step)
            row = [round(t, 2), round(bx, 2), round(by, 2), round(bh, 2), carrier]
            for p in pos:
                row.append(round(p[0], 2))
                row.append(round(p[1], 2))
            frames.append(row)
        self.events.sort(key=lambda e: e["t"])
        out: dict[str, Any] = {
            "hz": HZ, "ids": list(self.ids), "roles": list(self.roles), "pre": pre,
            "frames": frames, "events": self.events,
            "down": [[w, round(a, 2), round(b, 2)] for w, a, b in downs]}
        if self.kick is not None:
            out["kick"] = self.kick
        return out
