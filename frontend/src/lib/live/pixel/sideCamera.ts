import type { Side } from '../../../api/types'
import { deadZone, ease, focusAlong, type Shot, type ShotInput } from '../broadcast'

// The side view's geometry and camera (docs/LIVE.md, "Side view"). The field is fixed like a TV
// broadcast: end zones at the left and right, seen across from one sideline, raised. Which end a
// team attacks depends on the quarter, never on who has the ball, so a drive visibly goes left or
// right. Pure maths: presentation only, nothing here changes a result.
//
// Three coordinate spaces:
// - the snap's offense frame (docs/LIVE.md, "Field coordinates"): x across from the offense's left
//   sideline (0-53.3), y along from its own goal line toward 110 (-10 to 110);
// - the fixed field ("world"): u along from left to right (-10 is the left end line, 110 the right),
//   v across from the far sideline (0) to the near one (53.3, nearest the camera);
// - the scene: native pixels of the low-resolution picture (pixel art), x to the right, y down.

export const FIELD_WIDTH = 53.3
export const PPY = 8 // native pixels per yard along the field
export const DEPTH = 0.35 // the field's width is foreshortened: a yard across is this share of a yard along
export const LIFT = 0.85 // height: a yard up is this share of a yard along
export const U0 = -18 // the scene starts this far left of the left goal line...
export const U1 = 118 // ...and ends here
export const SCENE_W = (U1 - U0) * PPY
/** The scene's rows, top down: sky, the far stands, their wall, the far sideline, the field, the
 * near sideline, the near wall and the front rows of the stands below the camera. */
export const SKY = 60
export const STANDS = 92
export const WALL = 12
export const FAR_SIDE = 20
export const FIELD_TOP = SKY + STANDS + WALL + FAR_SIDE // the far sideline (v = 0)
export const FIELD_H = Math.round(FIELD_WIDTH * PPY * DEPTH)
export const NEAR_SIDE = 22
export const NEAR_WALL = 12
export const FRONT_ROWS = 50
export const SCENE_H = FIELD_TOP + FIELD_H + NEAR_SIDE + NEAR_WALL + FRONT_ROWS

/** Whether ``offense`` attacks the right-hand end in ``period``: the home team attacks right in the
 * 1st and 3rd quarters (and overtime), left in the 2nd and 4th; the away team the other way. */
export function attacksRight(offense: Side, period: number): boolean {
  const homeRight = period > 4 || period % 2 === 1
  return (offense === 'home') === homeRight
}

/** The team whose end zone is on the left in ``period`` (it attacks right). */
export function leftEnd(period: number): Side {
  return attacksRight('home', period) ? 'home' : 'away'
}

/** An offense-frame point (``x`` across, ``y`` along) on the fixed field: the same when the offense
 * attacks right, turned end for end (both axes, so its left stays its left) when it attacks left. */
export function worldU(y: number, right: boolean): number {
  return right ? y : 100 - y
}

export function worldV(x: number, right: boolean): number {
  return right ? x : FIELD_WIDTH - x
}

/** Scene pixels for fixed-field (u, v) at ``h`` yards up. */
export function sceneX(u: number): number {
  return (u - U0) * PPY
}

export function sceneY(v: number, h = 0): number {
  return FIELD_TOP + v * PPY * DEPTH - h * PPY * LIFT
}

/** Which way a field direction (an offense-frame angle, atan2 of dy along, dx across) points on
 * the screen: +1 right, -1 left, 0 straight across (toward or away from the camera). */
export function screenFacing(heading: number, right: boolean, deadband = 0.25): -1 | 0 | 1 {
  const along = Math.sin(heading) * (right ? 1 : -1)
  return along > deadband ? 1 : along < -deadband ? -1 : 0
}

/** Yards along the field each shot shows across the width of the view: fewer when the screen is
 * tall (a phone upright), so the players stay big enough to read. */
export const SIDE_SHOTS: Record<Shot, { wide: number; tall: number; depth: number }> = {
  tight: { wide: 42, tall: 22, depth: 170 },
  normal: { wide: 50, tall: 27, depth: 196 },
  wide: { wide: 64, tall: 36, depth: 236 },
}

/** CSS pixels per native pixel for a shot on a ``width``×``height`` view: the yards along it
 * shows across the width, unless the view is so wide and short that too little of the field's
 * depth would show (then the depth decides). Rounded so a native pixel is a whole number of device
 * pixels (``ratio``), which keeps the pixels square and even. */
export function pixelScale(width: number, height: number, shot: Shot, ratio = 1): number {
  const s = SIDE_SHOTS[shot]
  const aspect = width / Math.max(1, height)
  // upright (0.5) to sideways (1.6): the yards across the width go from the tall to the wide shot
  const k = Math.min(1, Math.max(0, (aspect - 0.5) / 1.1))
  const along = s.tall + (s.wide - s.tall) * k
  const scale = Math.min(width / (along * PPY), height / s.depth)
  return snapScale(Math.max(scale, 0.5), ratio)
}

/** ``scale`` rounded to a whole number of device pixels per native pixel. */
export function snapScale(scale: number, ratio: number): number {
  return Math.max(1, Math.round(scale * ratio)) / ratio
}

export interface View {
  left: number // the scene x at the view's left edge (fractional: the picture scrolls smoothly)
  top: number // the scene y at its top edge
  scale: number // CSS pixels per native pixel
  width: number // the view in native pixels (whole, covering the canvas)
  height: number
}

export interface SideTarget {
  stage: ShotInput['stage']
  shot: Shot
  right: boolean // the offense on screen attacks right
  los: number // the line of scrimmage (offense-frame y)
  ball: [number, number, number] // the ball (offense-frame x, y, height)
  speed: number // the ball's speed along the field (offense frame, yd/s)
}

const ALONG_RATE = 3 // easing per second (1 - e^(-rate·dt) of the way each frame)
const DEPTH_RATE = 2.2
const ZOOM_RATE = 1.6
const WINDOW = 0.15 // during the play the ball moves this share of the view either side first
const DEPTH_WINDOW = 0.14

/** Where the view sits for a camera looking at scene point (cx, cy) at ``scale``: kept inside the
 * scene (a view bigger than it is centred), with the point in the middle of what a panel leaves
 * showing (``inset`` in CSS px: the right edge in landscape, the bottom upright). */
export function place(cssW: number, cssH: number, cx: number, cy: number, scale: number, inset: { bottom: number; right: number }): View {
  const width = Math.ceil(cssW / scale) + 1
  const height = Math.ceil(cssH / scale) + 1
  const hiddenX = Math.max(0, inset.right) / scale
  const hiddenY = Math.max(0, inset.bottom) / scale
  const showW = cssW / scale - hiddenX
  const showH = cssH / scale - hiddenY
  let left = cx - showW / 2
  let top = cy - showH / 2
  // keep the camera on the scene: a little past the end lines, and inside the stands
  const leftMost = sceneX(-14)
  const rightMost = sceneX(114)
  if (rightMost - leftMost < cssW / scale) left = (leftMost + rightMost) / 2 - cssW / scale / 2
  else left = Math.min(rightMost - cssW / scale, Math.max(leftMost, left))
  if (SCENE_H < cssH / scale) top = SCENE_H / 2 - cssH / scale / 2
  else top = Math.min(SCENE_H - cssH / scale, Math.max(0, top))
  return { left, top, scale, width, height }
}

/** The camera operator for the side view: where it looks (a scene point) and how close, eased
 * toward what the picture wants each frame (``dt``: wall-clock seconds). Before the snap it frames
 * the line with more of the field ahead of the offense; during the play it follows the ball once
 * it leaves the middle of the view, looking a little ahead of it; it goes wider for passes and
 * kicks and tighter on runs. ``cut`` jumps straight there (a replay, a new quarter's ends). */
export class SideRig {
  cx = sceneX(50)
  cy = sceneY(FIELD_WIDTH / 2)
  scale = 0

  update(dt: number, cssW: number, cssH: number, ratio: number, target: SideTarget, inset: { bottom: number; right: number }, cut = false): View {
    const want = pixelScale(cssW, cssH, target.shot, ratio)
    const fresh = cut || this.scale <= 0
    let scale = fresh ? want : Math.exp(ease(Math.log(this.scale), Math.log(want), dt, ZOOM_RATE))
    if (Math.abs(scale - want) / want < 0.004) scale = want // settle on whole device pixels
    const visible = (cssW - Math.max(0, inset.right)) / scale / PPY // yards along that show
    // along: in the offense's frame (ahead is toward 110), then on the fixed field
    const focus = focusAlong(target.stage, target.los, target.ball[1], target.speed, visible)
    let cx = sceneX(worldU(focus, target.right))
    if (target.stage === 'play' && !fresh) cx = deadZone(this.cx, cx, visible * PPY * WINDOW)
    // across: the ball on the ground, a high kick pulling the view up a little
    const v = worldV(target.ball[0], target.right)
    const lift = Math.min(12, Math.max(0, target.ball[2])) * 0.45
    let cy = sceneY(v, lift) - 6
    const showH = (cssH - Math.max(0, inset.bottom)) / scale
    if (!fresh) cy = deadZone(this.cy, cy, showH * DEPTH_WINDOW)
    if (fresh) {
      this.cx = cx
      this.cy = cy
    } else {
      this.cx = ease(this.cx, cx, dt, ALONG_RATE)
      this.cy = ease(this.cy, cy, dt, DEPTH_RATE)
    }
    this.scale = scale
    const view = place(cssW, cssH, this.cx, this.cy, scale, inset)
    // the camera can't go past the scene's edges: remember where it really is, so it eases back
    // from there and not from beyond them
    this.cx = view.left + ((cssW - Math.max(0, inset.right)) / scale) / 2
    this.cy = view.top + ((cssH - Math.max(0, inset.bottom)) / scale) / 2
    return view
  }
}
