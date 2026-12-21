import type { Anim, PlayKind } from '../../api/types'

// The camera's shot and easing (docs/LIVE.md, "Side view"): how wide a shot is for what's on
// screen (wider for passes and kicks, to see the receivers and the ball in the air, tighter on
// runs), where along the field the camera wants to be (the line with the field ahead before the
// snap, the ball and a little ahead of it during the play), a dead zone so it doesn't jerk, and
// easing that's the same at any frame rate. Pure maths: the side view's camera (pixel/sideCamera.ts)
// is built from these.

const KICKS = new Set<PlayKind>(['punt', 'kickoff', 'onside', 'fg', 'xp'])
const PASSES = new Set<PlayKind>(['pass', 'sack', 'scramble', 'spike'])
// the ball's come down: caught, picked off, on the ground, or the kick's over
const DOWN = new Set(['catch', 'interception', 'incomplete', 'breakup', 'fair_catch', 'touchback', 'recovery', 'good', 'no_good', 'blocked'])

export type Shot = 'tight' | 'normal' | 'wide'

const AHEAD = 0.12 // before the snap: the line sits this share of the view behind the centre
const LEAD = 0.45 // during the play: seconds of the ball's own speed it looks ahead
const MAX_LEAD = 9 // yards

export interface ShotInput {
  kind: PlayKind | null // the snap on screen (null between snaps)
  stage: 'between' | 'set' | 'play' // its set, or the play and its result
  landed: boolean // a throw or kick has come down (caught, on the ground, through the posts)
}

/** How wide the shot is: kicks wide until the ball comes down, then the return; passes wide from
 * the snap until the ball's caught (or falls), then the run after the catch; runs tight. Before
 * the snap only a kick formation goes wide (the call isn't given away). */
export function shotFor({ kind, stage, landed }: ShotInput): Shot {
  if (stage === 'between' || kind === null) return 'normal'
  const kick = KICKS.has(kind)
  if (stage === 'set') return kick ? 'wide' : 'normal'
  if (kick) return landed ? 'normal' : 'wide'
  if (PASSES.has(kind)) return landed ? 'normal' : 'wide'
  if (kind === 'run' || kind === 'kneel') return 'tight'
  return 'normal'
}

/** Whether the ball has come down by play time ``t``: a catch, a pick, an incompletion, a kick
 * landing or being caught. */
export function landedBy(anim: Anim | null, t: number): boolean {
  if (!anim) return false
  if (anim.kick && t >= anim.kick.land) return true
  return anim.events.some((e) => e.t <= t && DOWN.has(e.kind))
}

/** Where along the field the camera wants to be: before the snap, the line of scrimmage with more
 * of the field ahead of the offense (toward 110 in its frame); during the play, the ball and a little
 * ahead of it by its speed (``speed``: yards a second along the field). */
export function focusAlong(stage: ShotInput['stage'], los: number, ball: number, speed: number, visibleAlong: number): number {
  if (stage !== 'play') return los + visibleAlong * AHEAD
  return ball + Math.max(-MAX_LEAD, Math.min(MAX_LEAD, speed * LEAD))
}

/** Where the camera wants to be when it only follows once the ball leaves a window ``half`` yards
 * either side of where it is: it stays put inside, and moves just enough to keep the ball on the
 * window's edge outside it (so the snap doesn't jerk it back, and the field ahead stays in view). */
export function deadZone(at: number, want: number, half: number): number {
  if (Math.abs(want - at) <= half) return at
  return want > at ? want - half : want + half
}

/** ``from`` eased toward ``to`` over ``dt`` seconds at ``rate`` (frame-rate independent). */
export function ease(from: number, to: number, dt: number, rate: number): number {
  return from + (to - from) * (1 - Math.exp(-rate * Math.max(0, dt)))
}
