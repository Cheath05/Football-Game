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

/** The two huddles around the ball at (bx, los): the offense in a ring seven yards behind it
 * (the quarterback at its front), the defense in a looser ring five yards beyond it. */
export function huddleSpots(bx: number, los: number): Float64Array {
  const out = new Float64Array(44)
  const ring = (first: number, cx: number, cy: number, r: number, start: number) => {
    for (let k = 0; k < 11; k++) {
      const a = start + (k / 11) * Math.PI * 2
      out[2 * (first + k)] = Math.min(FIELD_WIDTH - 1, Math.max(1, cx + Math.cos(a) * r))
      out[2 * (first + k) + 1] = cy + Math.sin(a) * r
    }
  }
  ring(0, bx, Math.max(-8, los - 7.5), 2.1, Math.PI / 2) // QB (index 0) on the side nearest the ball
  ring(11, bx, Math.min(108, los + 5.5), 2.8, -Math.PI / 2)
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
