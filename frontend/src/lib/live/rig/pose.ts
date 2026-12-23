// A player's pose (docs/LIVE.md, "Players"): one jointed body that both cameras draw. A pose says
// where the hips, feet and hands are and how the trunk leans; the knees and elbows follow
// (skeleton.ts). Poses are worked out from what the player is doing (acts.ts), in the body's own
// frame: f forward (the way he faces), s to his right, h up, in yards. Pure maths.

/** A pose's numbers, in one flat array so two poses can be blended. */
export const P = {
  hipF: 0,
  hipS: 1,
  hipH: 2,
  lean: 3, // the trunk tipped forward (radians)
  side: 4, // ...and to his right
  twist: 5, // the shoulders turned against the hips (to his right)
  nod: 6, // the head tipped down
  look: 7, // the head turned (to his right)
  fall: 8, // the whole body tipped over: +1 flat on his face, -1 flat on his back
  footL: 9, // f, s, h
  footR: 12,
  toeL: 15, // the toes pointing down (radians)
  toeR: 16,
  handL: 17,
  handR: 20,
  lift: 23, // off the ground
} as const
export const POSE_SIZE = 24
export type Pose = Float64Array

export const HIP = 0.95 // the hips' height standing
export const TRUNK = 0.5 // hips to shoulders
export const SHOULDER = 0.265 // the neck to a shoulder
const TAU = Math.PI * 2

/** Where the middle of the shoulders is for a pose's hips and lean. */
export function shoulders(p: Pose): [number, number, number] {
  const c = Math.cos(p[P.lean])
  return [p[P.hipF] + Math.sin(p[P.lean]) * TRUNK, p[P.hipS] + Math.sin(p[P.side]) * TRUNK, p[P.hipH] + c * Math.cos(p[P.side]) * TRUNK]
}

function set3(p: Pose, at: number, f: number, s: number, h: number) {
  p[at] = f
  p[at + 1] = s
  p[at + 2] = h
}

/** Both hands, given from the middle of the shoulders. */
function hands(p: Pose, left: [number, number, number], right: [number, number, number]) {
  const [f, s, h] = shoulders(p)
  set3(p, P.handL, f + left[0], s + left[1], h + left[2])
  set3(p, P.handR, f + right[0], s + right[1], h + right[2])
}

function blank(): Pose {
  const p = new Float64Array(POSE_SIZE)
  p[P.hipH] = HIP
  set3(p, P.footL, 0, -0.14, 0)
  set3(p, P.footR, 0, 0.14, 0)
  return p
}

const lerp = (a: number, b: number, k: number) => a + (b - a) * k
const smooth = (k: number) => (k <= 0 ? 0 : k >= 1 ? 1 : k * k * (3 - 2 * k))

/** ``b`` over ``a`` by ``k`` (0-1), into ``out``. */
export function blend(a: Pose, b: Pose, k: number, out: Pose = new Float64Array(POSE_SIZE)): Pose {
  for (let i = 0; i < POSE_SIZE; i++) out[i] = a[i] + (b[i] - a[i]) * k
  return out
}

// --- Feet -------------------------------------------------------------------------------------

/** How far a foot reaches either side of the hips at ``speed`` (yd/s): short steps, then strides. */
export function reach(speed: number): number {
  return Math.min(0.6, 0.12 + 0.075 * speed)
}

/** The ground covered in one full cycle (two steps) at ``speed``, for a body drawn ``size`` times
 * life: the feet stay with the grass while they're down, plus the time both are off it. */
export function cycle(speed: number, size: number): number {
  return 4 * reach(speed) * size * (1 + 0.05 * Math.min(8, speed))
}

/** The legs going over the ground: ``phase`` (radians) through the cycle at ``speed``, toward
 * (mf, ms), the way he's moving in his own frame. Forward it's a run; backward a backpedal; to the
 * side a shuffle. */
function gait(p: Pose, phase: number, speed: number, mf: number, ms: number, wide = 0.1) {
  const run = Math.min(1, speed / 6)
  // steps to the side or backward are shorter and flatter than a stride forward
  const back = Math.max(0, -mf)
  const across = Math.abs(ms)
  const a = reach(speed) * (1 - 0.3 * back) * (1 - 0.35 * across)
  const knee = (0.08 + 0.42 * run) * (1 - 0.45 * back) * (1 - 0.55 * across)
  for (const leg of [0, 1]) {
    const ph = phase + leg * Math.PI
    const c = Math.cos(ph)
    const s = Math.sin(ph) // under 0: the foot is in the air, swinging through
    const air = Math.max(0, -s)
    // the heel comes up behind first, then the knee drives through
    const h = knee * air * (1 + 0.5 * c * -1 * Math.max(0, mf))
    const at = leg ? P.footR : P.footL
    const side = leg ? 1 : -1
    p[at] = p[P.hipF] + mf * a * c - (mf > 0 ? 0.1 * run * air : 0)
    p[at + 1] = side * (wide + 0.05 * across) + ms * a * c * 0.9
    p[at + 2] = Math.max(0, h)
    p[leg ? P.toeR : P.toeL] = mf > 0 ? run * (air > 0 ? 0.9 * (c < 0 ? 1 : 0.2) : c < -0.6 ? 0.7 : 0) : 0
  }
  p[P.hipH] -= 0.05 * run + 0.05 * run * Math.abs(Math.cos(phase)) - 0.02 * run
}

// --- What he's doing ---------------------------------------------------------------------------

/** What a pose is made from: his movement, and the act's own numbers. */
export interface Motion {
  phase: number // the stride's phase (radians)
  speed: number // yards a second
  mf: number // which way he's going in his own frame (unit): forward...
  ms: number // ...and to his right
  leanF: number // the lean from speeding up or slowing down (radians)
  leanS: number // ...and from turning
  beat: number // a clock (seconds, each player's own offset) for what goes on standing still
}

/** Standing about between plays: the arms hanging, or the hands on the hips. */
export function relaxed(m: Motion, which: number): Pose {
  const p = blank()
  const breathe = Math.sin(m.beat * 2.1) * 0.012
  p[P.lean] = 0.06 + breathe
  p[P.look] = Math.sin(m.beat * 0.7) * 0.35
  if (m.speed > 0.4) {
    p[P.lean] = 0.1 + 0.02 * m.speed
    gait(p, m.phase, m.speed, m.mf, m.ms)
    const c = Math.cos(m.phase)
    hands(p, [0.02 - 0.2 * c, -0.31, -0.5], [0.02 + 0.2 * c, 0.31, -0.5])
    return p
  }
  p[P.hipS] = 0.03 * (which % 2 ? 1 : -1)
  if (which % 3 === 0) hands(p, [0.02, -0.3, -0.47], [0.02, 0.3, -0.47]) // on his hips
  else hands(p, [0.05, -0.33, -0.56 + breathe], [0.05, 0.33, -0.56 + breathe])
  if (which % 3 === 0) {
    set3(p, P.handL, 0.02, -0.2, HIP + 0.05)
    set3(p, P.handR, 0.02, 0.2, HIP + 0.05)
  }
  if (which % 5 === 4) {
    // bent over, hands on his knees, getting his breath back
    p[P.lean] = 0.75 + breathe
    p[P.nod] = -0.35
    p[P.hipF] = -0.12
    set3(p, P.handL, 0.18, -0.19, 0.56)
    set3(p, P.handR, 0.18, 0.19, 0.56)
  }
  return p
}

/** On his toes, knees bent, hands ready, the feet never still: a man with a job, reading the play. */
export function ready(m: Motion): Pose {
  const p = blank()
  p[P.hipH] = HIP - 0.13
  p[P.lean] = 0.42
  p[P.nod] = -0.25
  if (m.speed > 0.5) {
    gait(p, m.phase, m.speed, m.mf, m.ms, 0.17)
  } else {
    const c = Math.sin(m.beat * 13)
    set3(p, P.footL, 0.03, -0.24, Math.max(0, c) * 0.09)
    set3(p, P.footR, -0.03, 0.24, Math.max(0, -c) * 0.09)
    p[P.hipS] = c * 0.025
  }
  const w = Math.sin(m.beat * 6.5) * 0.03
  hands(p, [0.3, -0.24, -0.3 + w], [0.3, 0.24, -0.3 - w])
  p[P.lean] += m.leanF * 0.5
  p[P.side] = m.leanS * 0.6
  return p
}

/** Running, any way: forward it's a run (a jog to a sprint), else a backpedal or a shuffle.
 * ``ball``: tucked away under his right arm; ``stiff``: the other arm out at a tackler (0-1). */
export function running(m: Motion, ball = false, stiff = 0): Pose {
  const p = blank()
  const run = Math.min(1, m.speed / 6.5)
  const fwd = Math.max(0, m.mf)
  const other = 1 - fwd
  p[P.hipH] = HIP - 0.12 * other
  p[P.lean] = lerp(0.36, 0.14 + 0.3 * run, fwd) + m.leanF
  p[P.nod] = -0.55 * p[P.lean]
  p[P.side] = m.leanS
  gait(p, m.phase, m.speed, m.mf, m.ms, lerp(0.17, 0.09, fwd))
  const c = Math.cos(m.phase)
  // the arms pump against the legs, the elbows bent
  const amp = (0.12 + 0.24 * run) * (0.35 + 0.65 * fwd)
  const pump = (k: number, side: number): [number, number, number] => [0.1 + amp * k, side * (0.29 - 0.08 * Math.max(0, k)), -0.36 + 0.2 * run * Math.max(0, k)]
  const left = pump(-c, -1)
  const right: [number, number, number] = ball ? [0.24, 0.17, -0.3] : pump(c, 1)
  if (stiff > 0) {
    left[0] = lerp(left[0], 0.5, stiff)
    left[1] = lerp(left[1], -0.36, stiff)
    left[2] = lerp(left[2], -0.02, stiff)
  }
  p[P.twist] = 0.22 * c * run * fwd * (ball ? 0.5 : 1)
  hands(p, left, right)
  return p
}

/** Standing (or jogging on the spot) with the ball in both hands at his chest: a quarterback. */
export function holding(m: Motion): Pose {
  const p = running(m)
  const quiet = m.speed < 0.5
  if (quiet) {
    // his feet stay busy in the pocket
    const c = Math.sin(m.beat * 10)
    set3(p, P.footL, 0.14, -0.13, Math.max(0, c) * 0.07)
    set3(p, P.footR, -0.12, 0.16, Math.max(0, -c) * 0.07)
    p[P.hipH] = HIP - 0.06
  }
  p[P.lean] = 0.12 + m.leanF * 0.5
  p[P.nod] = 0
  p[P.twist] = 0.35
  hands(p, [0.24, 0.02, -0.16], [0.22, 0.14, -0.14])
  return p
}

/** The throw: ``k`` from -1 (starting back) through 0 (the release) to 1 (followed through). */
export function throwing(k: number): Pose {
  const p = blank()
  const back = smooth(Math.min(1, (k + 1) / 0.6)) // the ball going back
  const come = smooth((k + 0.35) / 0.4) // the arm coming over
  const down = smooth(k) // and down across his body
  set3(p, P.footL, lerp(0.1, 0.42, come), -0.16, 0)
  set3(p, P.footR, lerp(-0.18, -0.3, come), 0.17, lerp(0, 0.1, down))
  p[P.toeR] = down * 0.8
  p[P.hipF] = lerp(-0.08, 0.14, come)
  p[P.hipH] = HIP - 0.08
  p[P.lean] = lerp(-0.08, 0.3, come) + 0.2 * down
  p[P.twist] = lerp(lerp(0.3, 0.8, back), -0.6, come)
  const r: [number, number, number] = [lerp(lerp(0.15, -0.26, back), 0.34, come), lerp(lerp(0.16, 0.34, back), 0.16, come), lerp(lerp(-0.12, 0.2, back), 0.42, come)]
  r[0] = lerp(r[0], 0.4, down)
  r[1] = lerp(r[1], -0.14, down)
  r[2] = lerp(r[2], -0.3, down)
  hands(p, [lerp(0.4, 0.02, come), lerp(-0.12, -0.24, come), lerp(0, -0.24, come)], r)
  return p
}

/** Reaching for a ball ``k`` (0-1) of the way there, at ``high`` (0 at his chest, 1 over his head),
 * on the run. */
export function catching(m: Motion, k: number, high: number): Pose {
  const p = m.speed > 0.8 ? running(m) : ready(m)
  const e = smooth(k)
  const [f, s, h] = shoulders(p)
  const to = [lerp(0.46, 0.3, high), 0.09, lerp(-0.08, 0.5, high)]
  p[P.nod] = lerp(p[P.nod], -0.35 - 0.3 * high, e)
  p[P.lean] = lerp(p[P.lean], 0.1, e * high)
  for (const [at, side] of [[P.handL, -1], [P.handR, 1]] as const) {
    p[at] = lerp(p[at], f + to[0], e)
    p[at + 1] = lerp(p[at + 1], s + side * to[1], e)
    p[at + 2] = lerp(p[at + 2], h + to[2], e)
  }
  return p
}

/** Locked up with a man: low, the hands into his chest, the feet driving. ``k``: how far the arms
 * are out (a punch, then steering him). */
export function blocking(m: Motion, k = 1): Pose {
  const p = blank()
  p[P.hipH] = HIP - 0.2
  p[P.hipF] = -0.16
  p[P.lean] = 0.62
  p[P.nod] = -0.55
  const chop = m.beat * 15
  const c = Math.sin(chop)
  if (m.speed > 0.5) gait(p, m.phase, Math.max(1.6, m.speed), m.mf, m.ms, 0.2)
  else {
    set3(p, P.footL, -0.06 + 0.05 * c, -0.25, Math.max(0, c) * 0.1)
    set3(p, P.footR, -0.22 - 0.05 * c, 0.25, Math.max(0, -c) * 0.1)
  }
  p[P.hipS] = Math.sin(m.beat * 4.1) * 0.045
  p[P.side] = Math.sin(m.beat * 3.3) * 0.09
  p[P.twist] = Math.sin(m.beat * 5.2) * 0.16
  const j = Math.sin(m.beat * 7.7) * 0.05
  hands(p, [0.24 + 0.2 * k + j, -0.15, -0.02], [0.24 + 0.2 * k - j, 0.15, -0.02])
  return p
}

/** A lineman's stance: down on one hand (``both``: on two), the back flat. */
export function stance(m: Motion, both: boolean): Pose {
  const p = blank()
  const w = Math.sin(m.beat * 1.7) * 0.008
  p[P.hipH] = 0.72 + w
  p[P.hipF] = -0.28
  p[P.lean] = 1.22
  p[P.nod] = -0.8
  set3(p, P.footL, -0.2, -0.22, 0)
  set3(p, P.footR, -0.42, 0.22, 0)
  p[P.toeR] = 0.5
  const [f, s] = shoulders(p)
  set3(p, P.handR, f + 0.1, s + 0.14, 0.04)
  if (both) set3(p, P.handL, f + 0.1, s - 0.14, 0.04)
  else set3(p, P.handL, 0.04, -0.24, 0.56)
  return p
}

/** Up but set: hands on the knees (a back, a linebacker), or one foot back (a receiver at the
 * line), or the hands out for the snap (a quarterback). */
export function crouch(m: Motion, kind: 'knees' | 'line' | 'snap'): Pose {
  const p = blank()
  const w = Math.sin(m.beat * 1.9) * 0.01
  if (kind === 'line') {
    p[P.lean] = 0.42 + w
    p[P.hipH] = HIP - 0.08
    p[P.nod] = -0.3
    set3(p, P.footL, 0.24, -0.1, 0)
    set3(p, P.footR, -0.3, 0.1, 0.03)
    p[P.toeR] = 0.6
    hands(p, [0.14, -0.24, -0.4], [0.2, 0.22, -0.32])
  } else if (kind === 'snap') {
    p[P.lean] = 0.28 + w
    p[P.hipH] = HIP - 0.1
    set3(p, P.footL, 0.05, -0.2, 0)
    set3(p, P.footR, -0.05, 0.2, 0)
    hands(p, [0.38, -0.09, -0.24], [0.38, 0.09, -0.24])
  } else {
    p[P.lean] = 0.62 + w
    p[P.hipH] = HIP - 0.2
    p[P.hipF] = -0.16
    p[P.nod] = -0.5
    set3(p, P.footL, 0, -0.23, 0)
    set3(p, P.footR, -0.05, 0.23, 0)
    set3(p, P.handL, 0.16, -0.24, 0.52)
    set3(p, P.handR, 0.16, 0.24, 0.52)
  }
  return p
}

/** The kicking leg: ``k`` from -1 (drawn back) to 1 (swung through). */
export function kicking(k: number): Pose {
  const p = blank()
  const e = smooth((k + 1) / 2)
  p[P.lean] = lerp(0.15, -0.12, e)
  p[P.twist] = lerp(-0.3, 0.35, e)
  p[P.nod] = -0.1 + 0.4 * (1 - e)
  set3(p, P.footL, 0.02, -0.12, 0)
  // the foot's arc: up behind, down through the ball, up in front
  const a = lerp(-1.05, 1.25, e)
  set3(p, P.footR, Math.sin(a) * 0.9, 0.12, HIP - Math.cos(a) * 0.9 + 0.02)
  p[P.toeR] = 0.9
  hands(p, [lerp(0.35, -0.1, e), -0.5, lerp(-0.05, 0, e)], [lerp(-0.25, 0.25, e), 0.45, -0.15])
  return p
}

/** The ball held out in both hands (a punter before his drop), or taken from the snap. */
export function offering(m: Motion): Pose {
  const p = m.speed > 0.5 ? running(m) : crouch(m, 'snap')
  p[P.lean] = 0.2
  hands(p, [0.42, -0.08, -0.2], [0.42, 0.08, -0.2])
  return p
}

/** Down on his right knee, his hands on the ball on the ground: a holder. */
export function kneeling(): Pose {
  const p = blank()
  p[P.hipH] = 0.52
  p[P.lean] = 0.6
  p[P.nod] = -0.2
  set3(p, P.footL, 0.28, -0.16, 0)
  set3(p, P.footR, -0.42, 0.14, 0.04)
  p[P.toeR] = 1.2
  set3(p, P.handL, 0.56, -0.05, 0.42)
  set3(p, P.handR, 0.56, 0.1, 0.2)
  return p
}

/** Stretched out at a man's legs: ``k`` (0-1) into the dive. */
export function diving(k: number): Pose {
  const p = blank()
  const e = smooth(k)
  p[P.lean] = 0.5
  p[P.nod] = -0.6
  p[P.fall] = 0.25 + 0.5 * e
  p[P.lift] = 0.22 * Math.sin(Math.PI * Math.min(1, e))
  set3(p, P.footL, -0.2, -0.12, 0.12)
  set3(p, P.footR, -0.34, 0.12, 0.3)
  p[P.toeL] = p[P.toeR] = 1
  hands(p, [0.44, -0.18, 0.22], [0.46, 0.16, 0.26])
  return p
}

/** Going down, ``k`` from 0 (hit) to 1 (flat), onto his face or his back; ``ball``: he keeps it
 * wrapped up. ``n`` varies how the arms and legs land. */
export function falling(k: number, front: boolean, n: number, ball: boolean): Pose {
  const p = blank()
  const e = smooth(k)
  const v = (n % 3) - 1
  p[P.fall] = (front ? 1 : -1) * e
  p[P.lean] = front ? 0.35 * (1 - e) : lerp(-0.1, 0.12, e)
  p[P.nod] = front ? -0.4 * e : 0.35 * e
  p[P.hipH] = HIP - 0.12 * Math.sin(Math.PI * e)
  set3(p, P.footL, front ? -0.1 * e : 0.18 * e, -0.16 - 0.1 * e, front ? 0.05 : 0.16 * e)
  set3(p, P.footR, front ? -0.3 * e * (v ? 1 : 0.3) : 0.3 * e, 0.17 + 0.08 * e * v, 0.22 * e)
  p[P.toeL] = p[P.toeR] = front ? 0.9 * e : 0.2
  const out = 0.36 + 0.12 * e
  hands(p, [0.12 + (front ? 0.06 : -0.02), -out, lerp(0.1, 0.3 + 0.1 * v, e)], ball ? [0.24, 0.12, -0.28] : [0.1, out, lerp(0.05, 0.2 - 0.15 * v, e)])
  return p
}

/** Getting up: ``k`` from 0 (on his hands and knees) to 1 (standing). */
export function rising(k: number): Pose {
  const p = blank()
  const e = smooth(k)
  p[P.hipH] = lerp(0.5, HIP, e)
  p[P.hipF] = lerp(-0.2, 0, e)
  p[P.lean] = lerp(1.2, 0.1, e)
  p[P.nod] = -0.4 * (1 - e)
  set3(p, P.footL, lerp(0.2, 0, e), -0.16, 0)
  set3(p, P.footR, lerp(-0.45, 0, e), 0.16, 0)
  p[P.toeR] = 1 - e
  const [f, s, h] = shoulders(p)
  set3(p, P.handL, f + 0.05, s - 0.26, Math.max(0.05, h - 0.55))
  set3(p, P.handR, f + 0.05, s + 0.26, Math.max(0.05, h - 0.55))
  return p
}

/** A touchdown: arms up and jumping, a flex, or the ball held high, by ``which``. */
export function celebrating(m: Motion, which: number, ball: boolean): Pose {
  if (m.speed > 1.5) {
    // running to him with an arm up
    const r = running(m, ball)
    const [f, s, h] = shoulders(r)
    set3(r, P.handL, f + 0.08, s - 0.26, h + 0.5)
    return r
  }
  const p = blank()
  const b = Math.abs(Math.sin(m.beat * 5.2))
  p[P.lift] = b * 0.24
  p[P.hipH] = HIP - 0.1 * (1 - b)
  p[P.nod] = 0.2
  set3(p, P.footL, 0.03, -0.17, 0)
  set3(p, P.footR, -0.05 - 0.16 * b, 0.17, 0.12 * b)
  const sway = Math.sin(m.beat * 7) * 0.05
  if (which % 3 === 1 && !ball) hands(p, [0.12, -0.42, 0.2], [0.12, 0.42, 0.2])
  else hands(p, [0.05 + sway, -0.24, 0.52], [0.05 - sway, 0.24, 0.52])
  return p
}

export const TWO_PI = TAU
