// Between snaps (docs/LIVE.md, "Field view"): after the whistle both teams jog back to their
// huddles (the offense's behind the ball, the defense's beyond it), then break the huddle and jog
// to the formation for the next snap. A client-side tween, presentation only: nobody moves faster
// than a jog to the huddle or a run to the formation, and the same inputs give the same picture.

export const FIELD_WIDTH = 53.3
const HASHES = [23.58, 29.75]
export const JOG = 4.2 // yards a second, back to the huddle
export const BREAK = 6.0 // yards a second, out of the huddle to the formation
export const SETTLE = 0.45 // seconds everyone stands set before the snap

/** Where the next snap is spotted across the field: where the ball ended, brought in to the
 * nearer hash (the server's next_ball_x). */
export function spotX(x: number): number {
  return Math.min(HASHES[1], Math.max(HASHES[0], x))
}

/** Positions in the next snap's frame: the same picture seen from the other end when the ball
 * changed hands (x and y mirrored, and the two teams' halves of the array swapped). */
export function toFrame(positions: ArrayLike<number>, flip: boolean): Float64Array {
  const out = new Float64Array(44)
  for (let i = 0; i < 22; i++) {
    const j = flip ? (i + 11) % 22 : i
    out[2 * j] = flip ? FIELD_WIDTH - positions[2 * i] : positions[2 * i]
    out[2 * j + 1] = flip ? 100 - positions[2 * i + 1] : positions[2 * i + 1]
  }
  return out
}

/** The two huddles around the ball at (bx, los): the offense in a ring 8.5 yards behind it (the
 * quarterback at its front), the defense in one 6.5 yards beyond it. */
export function huddleSpots(bx: number, los: number): Float64Array {
  const out = new Float64Array(44)
  const ring = (first: number, cx: number, cy: number, r: number, start: number) => {
    for (let k = 0; k < 11; k++) {
      const a = start + (k / 11) * Math.PI * 2
      out[2 * (first + k)] = Math.min(FIELD_WIDTH - 1, Math.max(1, cx + Math.cos(a) * r))
      out[2 * (first + k) + 1] = cy + Math.sin(a) * r
    }
  }
  // rings wide enough that eleven players stand shoulder to shoulder without covering each other
  ring(0, bx, Math.max(-6, los - 8.5), 3.4, Math.PI / 2) // QB (index 0) on the side nearest the ball
  ring(11, bx, Math.min(106, los + 6.5), 3.4, -Math.PI / 2)
  return out
}

/** Each player from ``from`` toward ``to`` after ``t`` seconds at ``speed`` yards a second
 * (written into ``out``); returns whether everyone's there. */
export function moveToward(from: ArrayLike<number>, to: ArrayLike<number>, t: number, speed: number, out: Float64Array): boolean {
  let done = true
  const reach = Math.max(0, t) * speed
  for (let i = 0; i < 22; i++) {
    const dx = to[2 * i] - from[2 * i]
    const dy = to[2 * i + 1] - from[2 * i + 1]
    const d = Math.hypot(dx, dy)
    if (d <= reach || d < 1e-6) {
      out[2 * i] = to[2 * i]
      out[2 * i + 1] = to[2 * i + 1]
    } else {
      done = false
      // ease out over the last couple of yards so nobody stops dead
      const k = reach / d
      out[2 * i] = from[2 * i] + dx * k
      out[2 * i + 1] = from[2 * i + 1] + dy * k
    }
  }
  return done
}

/** How long breaking the huddle takes: the longest walk at BREAK speed, then SETTLE. */
export function breakTime(from: ArrayLike<number>, to: ArrayLike<number>): number {
  let far = 0
  for (let i = 0; i < 22; i++) far = Math.max(far, Math.hypot(to[2 * i] - from[2 * i], to[2 * i + 1] - from[2 * i + 1]))
  return far / BREAK + SETTLE
}

/** The longest anyone has to go from ``from`` to ``to``. */
export function farthest(from: ArrayLike<number>, to: ArrayLike<number>): number {
  let far = 0
  for (let i = 0; i < 22; i++) far = Math.max(far, Math.hypot(to[2 * i] - from[2 * i], to[2 * i + 1] - from[2 * i + 1]))
  return far
}

export const BREAK_MOST = 24 // yards: farther than this from the formation, they're simply in it at the set
const SET_MOST = 3.5 // seconds: the longest a set (breaking the huddle) takes

/** How the huddle breaks into the formation: how long the set takes, and how fast they go (at least
 * BREAK, so the snap isn't kept waiting; never more than a sprint). Null: too far to show. */
export function breakPlan(from: ArrayLike<number>, to: ArrayLike<number>, least: number): { length: number; speed: number } | null {
  const far = farthest(from, to)
  if (far > BREAK_MOST) return null
  const length = Math.min(SET_MOST, Math.max(least, far / BREAK + SETTLE))
  return { length, speed: Math.max(BREAK, far / Math.max(0.1, length - SETTLE)) }
}

const COAST = 3 // how quickly a run eases off after the whistle (a share each second)
const WALK = 1.9 // yards a second, back toward the huddle
const MOB = 5.5 // yards a second, to the man who scored

/** From the whistle till the huddle: nobody stops dead. Each man runs on a few steps, easing off, then
 * walks back toward his huddle; the men on the ground get up first. After a touchdown the scorer's
 * team runs to him. A tween from the picture's last moment: the same snap gives the same walk. */
export class WalkOff {
  private readonly from: Float64Array
  private readonly velocity: Float64Array
  private readonly target: Float64Array
  private readonly wait: Float64Array // when he sets off back
  private readonly pace: Float64Array
  private readonly out = new Float64Array(44)

  /** ``from``, ``velocity`` (yd/s): the picture's end. ``huddle``: where they're going (the same
   * frame). ``down``: who's on the ground, and when he's up. ``scorer``: who scored, or -1. */
  constructor(from: ArrayLike<number>, velocity: ArrayLike<number>, huddle: ArrayLike<number>, down: ReadonlyMap<number, number>, scorer: number) {
    this.from = Float64Array.from(from)
    this.velocity = Float64Array.from(velocity)
    this.target = Float64Array.from(huddle)
    this.wait = new Float64Array(22)
    this.pace = new Float64Array(22)
    let k = 0
    for (let i = 0; i < 22; i++) {
      const up = down.get(i)
      const speed = Math.hypot(velocity[2 * i], velocity[2 * i + 1])
      const most = up !== undefined ? 0 : Math.min(1, 7 / Math.max(0.01, speed))
      this.velocity[2 * i] *= most
      this.velocity[2 * i + 1] *= most
      this.wait[i] = up ?? 0.55 + ((i * 7) % 5) * 0.13
      this.pace[i] = WALK * (0.85 + ((i * 3) % 4) * 0.1)
      if (scorer < 0 || i < 11 !== scorer < 11) continue
      if (i === scorer) this.pace[i] = 0
      else if (Math.hypot(from[2 * i] - from[2 * scorer], from[2 * i + 1] - from[2 * scorer + 1]) < 30) {
        const a = k++ * 2.4
        const r = 1.3 + 0.28 * k
        this.target[2 * i] = Math.min(FIELD_WIDTH, Math.max(0, from[2 * scorer] + Math.cos(a) * r))
        this.target[2 * i + 1] = Math.min(110, Math.max(-10, from[2 * scorer + 1] + Math.sin(a) * r))
        this.pace[i] = MOB
        this.wait[i] = up ?? 0.15 + ((i * 7) % 5) * 0.06
      }
    }
  }

  /** Where everyone is ``t`` seconds after the picture ended. */
  at(t: number): Float64Array {
    const slip = (1 - Math.exp(-COAST * Math.max(0, t))) / COAST
    for (let i = 0; i < 22; i++) {
      const x = this.from[2 * i] + this.velocity[2 * i] * slip
      const y = this.from[2 * i + 1] + this.velocity[2 * i + 1] * slip
      const dx = this.target[2 * i] - x
      const dy = this.target[2 * i + 1] - y
      const d = Math.hypot(dx, dy)
      const on = Math.max(0, t - this.wait[i])
      // easing into his stride over the first half second
      const go = Math.min(d, this.pace[i] * (on < 0.5 ? on * on : on - 0.25))
      const k = d > 1e-6 ? go / d : 0
      this.out[2 * i] = Math.min(FIELD_WIDTH + 1, Math.max(-1, x + dx * k))
      this.out[2 * i + 1] = Math.min(111, Math.max(-11, y + dy * k))
    }
    return this.out
  }
}

/** Both teams between snaps: from where they were at the whistle (seen from the next snap's
 * offense) jogging to their huddles around the spot of the ball. */
export class Huddles {
  private from: Float64Array | null = null
  private target: Float64Array | null = null
  private out = new Float64Array(44)
  private t = 0
  jerseys: (number | null)[] = []
  ballX = 26.65

  /** The whistle: ``positions`` (null: nobody was seen, so they're already in their huddles) in the
   * last snap's frame, ``flip`` when the ball changed hands, the ball where it ended. No huddle: they
   * stay where they are and line up from there. */
  whistle(positions: ArrayLike<number> | null, jerseys: (number | null)[], flip: boolean, ballX: number, los: number, noHuddle: boolean) {
    this.ballX = spotX(flip ? FIELD_WIDTH - ballX : ballX)
    const spots = huddleSpots(this.ballX, los)
    const from = positions ? toFrame(positions, flip) : spots
    this.from = from
    this.target = noHuddle && positions ? from : spots
    this.jerseys = flip ? jerseys.map((_, i) => jerseys[(i + 11) % 22]) : jerseys
    this.t = 0
  }

  clear() {
    this.from = null
    this.target = null
  }

  get active(): boolean {
    return this.from !== null
  }

  advance(dt: number) {
    this.t += dt
  }

  /** Where everyone is now (``still``: no motion, so they're simply in their huddles). */
  now(still: boolean): Float64Array | null {
    if (!this.from || !this.target) return null
    if (still) return this.target
    moveToward(this.from, this.target, this.t, JOG, this.out)
    return this.out
  }
}
