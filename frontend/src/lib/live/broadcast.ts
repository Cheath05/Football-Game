import type { Anim, PlayKind } from '../../api/types'
import type { CameraChoice } from './settings'
import { FIELD_WIDTH, type Camera } from './draw'

// The broadcast camera (docs/LIVE.md, "Broadcast camera"): the field sideways, seen from the
// sideline like a TV game, the offense attacking right. Before the snap it frames the line of
// scrimmage with more of the field ahead; during the play it follows the ball, looking a little
// ahead of it, and eases rather than jerks. It goes wider for passes and kicks (to see the receivers
// and the ball in the air) and tighter on runs. Pure maths: the director feeds it the picture each
// frame and draws with the camera it returns (draw.ts's sideways view).

const MARGIN = 2.2 // yards of grass past each sideline (as draw.ts)
const KICKS = new Set<PlayKind>(['punt', 'kickoff', 'onside', 'fg', 'xp'])
const PASSES = new Set<PlayKind>(['pass', 'sack', 'scramble', 'spike'])
// the ball's come down: caught, picked off, on the ground, or the kick's over
const DOWN = new Set(['catch', 'interception', 'incomplete', 'breakup', 'fair_catch', 'touchback', 'recovery', 'good', 'no_good', 'blocked'])

export type Shot = 'tight' | 'normal' | 'wide'

/** Yards each shot shows: across the field on the screen's height, along it on the width (the
 * tighter of the two decides, so a tall screen still shows a sensible stretch of the field). */
export const SHOTS: Record<Shot, { across: number; along: number }> = {
  tight: { across: 26, along: 30 },
  normal: { across: 34, along: 40 },
  wide: { across: 46, along: 56 },
}

const AHEAD = 0.12 // before the snap: the line sits this share of the view left of centre
const LEAD = 0.45 // during the play: seconds of the ball's own speed it looks ahead
const MAX_LEAD = 9 // yards
const WINDOW = 0.15 // during the play the ball moves this share of the view either side before the camera follows
const ALONG_RATE = 3 // easing per second (1 - e^(-rate·dt) of the way each frame)
const ACROSS_RATE = 2
const ZOOM_RATE = 1.6

/** Whether the broadcast camera is on for a canvas ``width``×``height``: chosen outright, or
 * (automatic) when the field is sideways anyway (a phone on its side, a wide screen). */
export function broadcastOn(choice: CameraChoice, width: number, height: number): boolean {
  if (choice === 'broadcast') return true
  if (choice === 'overhead') return false
  return width > height * 1.15
}

/** Pixels per yard for a shot on a ``width``×``height`` canvas. */
export function shotScale(width: number, height: number, shot: Shot): number {
  const s = SHOTS[shot]
  return Math.min(height / s.across, width / s.along)
}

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
 * of the field ahead of the offense (it attacks right); during the play, the ball and a little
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

/** The camera for a sideways field centred on field y ``along`` and x ``across`` at ``scale``,
 * kept on the field (the end lines with a little room, the sidelines' grass), with the ball kept in
 * the part a panel leaves showing (``inset`` in CSS px: the right edge in landscape, the bottom in
 * portrait). A view wider than the field shows all of it, centred. */
export function frame(width: number, height: number, along: number, across: number, scale: number, inset: { bottom: number; right: number } = { bottom: 0, right: 0 }): Camera {
  const hiddenAlong = Math.max(0, inset.right) / scale
  const halfAlong = (width / scale - hiddenAlong) / 2
  const lo = -12 + halfAlong
  const hi = 112 - halfAlong
  const middle = lo > hi ? 50 : Math.min(hi, Math.max(lo, along))
  const hiddenAcross = Math.max(0, inset.bottom) / scale
  const halfAcross = (height / scale - hiddenAcross) / 2
  const aLo = -MARGIN + halfAcross
  const aHi = FIELD_WIDTH + MARGIN - halfAcross
  const mid = aLo > aHi ? FIELD_WIDTH / 2 : Math.min(aHi, Math.max(aLo, across))
  return { vertical: false, center: middle + hiddenAlong / 2, across: mid + hiddenAcross / 2, scale, width, height }
}

export interface RigTarget {
  stage: ShotInput['stage']
  shot: Shot
  los: number // the line of scrimmage (field y)
  ball: [number, number] // field x, y
  speed: number // the ball's speed along the field (yd/s)
}

/** The camera operator: holds where the camera is and eases it toward what the picture wants each
 * frame (``dt``: wall-clock seconds). ``cut`` jumps straight there (a replay starting, back to live). */
export class BroadcastRig {
  along = 50
  across = FIELD_WIDTH / 2
  scale = 0

  update(dt: number, width: number, height: number, target: RigTarget, inset: { bottom: number; right: number }, cut = false): Camera {
    const want = shotScale(width, height, target.shot)
    const scale = cut || this.scale <= 0 ? want : Math.exp(ease(Math.log(this.scale), Math.log(want), dt, ZOOM_RATE))
    const visible = (width - Math.max(0, inset.right)) / scale
    let along = focusAlong(target.stage, target.los, target.ball[1], target.speed, visible)
    if (target.stage === 'play' && !cut && this.scale > 0) along = deadZone(this.along, along, visible * WINDOW)
    if (cut || this.scale <= 0) {
      this.along = along
      this.across = target.ball[0]
    } else {
      this.along = ease(this.along, along, dt, ALONG_RATE)
      this.across = ease(this.across, target.ball[0], dt, ACROSS_RATE)
    }
    this.scale = scale
    const cam = frame(width, height, this.along, this.across, scale, inset)
    // the camera can't sit past the field's ends: remember where it really is, so it eases back
    // from there and not from beyond them
    this.along = cam.center - Math.max(0, inset.right) / scale / 2
    return cam
  }
}
