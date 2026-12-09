import { contrast, inkOn, markColor } from '../teamColors'

// Drawing a snap on the canvas (docs/LIVE.md, "Field coordinates"): yards in the snap's offense
// frame, y along the field from the offense's goal line (-10 to 110, end zones beyond 0 and 100), x
// across from its left sideline (0 to 53.3). Vertical (a phone) the offense attacks up; sideways (a
// wide screen) it attacks right. Nothing here keeps state: the director calls it every frame.

export const FIELD_WIDTH = 53.3
const HASHES = [23.58, 29.75]
const MARGIN = 2.2 // yards of grass past each sideline

export interface Camera {
  vertical: boolean
  center: number // the field y the view is centred on
  scale: number // pixels per yard
  width: number // CSS pixels
  height: number
}

/** The camera for a canvas of ``width``×``height`` CSS pixels, centred on field y ``center``. */
export function camera(width: number, height: number, center: number, inset: { bottom: number; right: number } = { bottom: 0, right: 0 }): Camera {
  const vertical = width <= height * 1.15
  const scale = vertical ? width / (FIELD_WIDTH + 2 * MARGIN) : height / (FIELD_WIDTH + 2 * MARGIN)
  // A panel over the field (Field view's call) hides its bottom (upright) or right (sideways)
  // edge: ``center`` goes in the middle of what's left showing.
  const hidden = Math.max(0, vertical ? inset.bottom : inset.right) / scale
  const half = ((vertical ? height : width) / scale - hidden) / 2
  // Keep the view on the field (its end lines at -10 and 110, with a little room).
  const lo = -12 + half
  const hi = 112 - half
  const middle = lo > hi ? 50 : Math.min(hi, Math.max(lo, center))
  // the hidden edge is the low end of the field upright, the high end sideways
  return { vertical, center: middle + (vertical ? -hidden / 2 : hidden / 2), scale, width, height }
}

/** A field point on the screen. */
function at(cam: Camera, x: number, y: number): [number, number] {
  if (cam.vertical) return [(x + MARGIN) * cam.scale, cam.height / 2 - (y - cam.center) * cam.scale]
  return [cam.width / 2 + (y - cam.center) * cam.scale, (x + MARGIN) * cam.scale]
}

export interface FieldLook {
  offense: [string, string] // the offense's colours: its own end zone (the one it defends)
  defense: [string, string]
  offenseAbbr: string
  defenseAbbr: string
  los: number | null // the line of scrimmage (field y)
  firstDown: number | null
}

const GRASS = '#1d4a2c'
const GRASS_LIGHT = '#21532f'
const LINE = 'rgba(255, 255, 255, 0.78)'

/** The field: grass in five-yard bands, end zones in the teams' colours with their names, yard
 * lines and numbers, hashes, the line of scrimmage (blue) and the first-down line (amber). */
export function drawField(ctx: CanvasRenderingContext2D, cam: Camera, look: FieldLook) {
  const { width, height, scale } = cam
  ctx.fillStyle = '#163b24'
  ctx.fillRect(0, 0, width, height)
  // The grass, banded every five yards.
  for (let y = 0; y < 100; y += 5) band(ctx, cam, y, y + 5, (y / 5) % 2 ? GRASS_LIGHT : GRASS)
  // End zones: the offense's own (behind it) and the one it attacks.
  band(ctx, cam, -10, 0, look.offense[0])
  band(ctx, cam, 100, 110, look.defense[0])
  endZoneName(ctx, cam, -5, look.offenseAbbr, inkOn(look.offense[0]))
  endZoneName(ctx, cam, 105, look.defenseAbbr, inkOn(look.defense[0]))

  ctx.strokeStyle = LINE
  ctx.lineWidth = Math.max(1, scale * 0.12)
  ctx.beginPath()
  for (let y = 0; y <= 100; y += 5) segment(ctx, cam, 0, y, FIELD_WIDTH, y)
  // Sidelines and end lines.
  segment(ctx, cam, 0, -10, 0, 110)
  segment(ctx, cam, FIELD_WIDTH, -10, FIELD_WIDTH, 110)
  segment(ctx, cam, 0, -10, FIELD_WIDTH, -10)
  segment(ctx, cam, 0, 110, FIELD_WIDTH, 110)
  ctx.stroke()
  // Hash marks every yard, on the hashes and at the sidelines.
  ctx.lineWidth = Math.max(1, scale * 0.08)
  ctx.beginPath()
  for (let y = 1; y < 100; y++) {
    if (y % 5 === 0) continue
    for (const x of HASHES) segment(ctx, cam, x - 0.35, y, x + 0.35, y)
    segment(ctx, cam, 0.3, y, 1.1, y)
    segment(ctx, cam, FIELD_WIDTH - 1.1, y, FIELD_WIDTH - 0.3, y)
  }
  ctx.stroke()
  // Yard numbers: 10 … 50 … 10, along both sides, facing the near sideline.
  ctx.fillStyle = 'rgba(255, 255, 255, 0.7)'
  ctx.font = `700 ${Math.max(9, scale * 1.9)}px "Barlow Condensed", "Arial Narrow", sans-serif`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  for (let y = 10; y < 100; y += 10) {
    const label = String(y <= 50 ? y : 100 - y)
    for (const [x, turn] of [[8, -1], [FIELD_WIDTH - 8, 1]] as const) {
      const [sx, sy] = at(cam, x, y)
      ctx.save()
      ctx.translate(sx, sy)
      ctx.rotate((cam.vertical ? (Math.PI / 2) * turn : turn > 0 ? Math.PI : 0))
      ctx.fillText(label, 0, 0)
      ctx.restore()
    }
  }
  if (look.los !== null) fullLine(ctx, cam, look.los, '#4dabf7', Math.max(2, scale * 0.22))
  if (look.firstDown !== null && look.firstDown < 100) fullLine(ctx, cam, look.firstDown, '#ffc107', Math.max(2, scale * 0.22))
  goalposts(ctx, cam, -10, -1)
  goalposts(ctx, cam, 110, 1)
}

const POST_HALF = 18.5 / 3 / 2 // the uprights are 18 ft 6 in apart (yards, either side of the middle)
const POST_YELLOW = '#f5d000'

/** A goalpost on the end line at field y ``y`` (``out``: +1 for the far end, -1 for the near): the
 * crossbar across the field, the uprights leaning away from the field so they read from above, the
 * gooseneck behind, and their shadow on the grass. */
function goalposts(ctx: CanvasRenderingContext2D, cam: Camera, y: number, out: 1 | -1) {
  const mid = FIELD_WIDTH / 2
  const w = Math.max(2, cam.scale * 0.28)
  const lean = 2.6 * out // how far the uprights seem to rise, drawn away from the field
  const draw = (dx: number, dy: number, color: string, width: number) => {
    ctx.strokeStyle = color
    ctx.lineWidth = width
    ctx.lineCap = 'round'
    ctx.beginPath()
    segment(ctx, cam, mid + dx, y + 1.6 * out + dy, mid + dx, y + dy) // the gooseneck
    segment(ctx, cam, mid - POST_HALF + dx, y + dy, mid + POST_HALF + dx, y + dy) // the crossbar
    for (const x of [mid - POST_HALF, mid + POST_HALF]) segment(ctx, cam, x + dx, y + dy, x + dx * 2.2, y + lean + dy * 2.2)
    ctx.stroke()
  }
  draw(1.0, 0.9 * out, 'rgba(0, 0, 0, 0.32)', w * 1.1) // the shadow, cast to one side
  draw(0, 0, POST_YELLOW, w)
  ctx.fillStyle = POST_YELLOW
  for (const x of [mid - POST_HALF, mid + POST_HALF]) {
    const [sx, sy] = at(cam, x, y + lean)
    ctx.beginPath()
    ctx.arc(sx, sy, w * 0.9, 0, Math.PI * 2)
    ctx.fill()
  }
}

function band(ctx: CanvasRenderingContext2D, cam: Camera, y0: number, y1: number, fill: string) {
  const [ax, ay] = at(cam, 0, y0)
  const [bx, by] = at(cam, FIELD_WIDTH, y1)
  ctx.fillStyle = fill
  ctx.fillRect(Math.min(ax, bx), Math.min(ay, by), Math.abs(bx - ax), Math.abs(by - ay))
}

function segment(ctx: CanvasRenderingContext2D, cam: Camera, x0: number, y0: number, x1: number, y1: number) {
  const [ax, ay] = at(cam, x0, y0)
  const [bx, by] = at(cam, x1, y1)
  ctx.moveTo(ax, ay)
  ctx.lineTo(bx, by)
}

function fullLine(ctx: CanvasRenderingContext2D, cam: Camera, y: number, color: string, width: number) {
  ctx.strokeStyle = color
  ctx.lineWidth = width
  ctx.beginPath()
  segment(ctx, cam, 0, y, FIELD_WIDTH, y)
  ctx.stroke()
}

function endZoneName(ctx: CanvasRenderingContext2D, cam: Camera, y: number, name: string, ink: string) {
  const [sx, sy] = at(cam, FIELD_WIDTH / 2, y)
  ctx.save()
  ctx.translate(sx, sy)
  if (!cam.vertical) ctx.rotate(y < 50 ? -Math.PI / 2 : Math.PI / 2)
  else if (y > 50) ctx.rotate(Math.PI)
  ctx.fillStyle = ink
  ctx.globalAlpha = 0.85
  ctx.font = `700 ${Math.max(12, cam.scale * 5)}px "Barlow Condensed", "Arial Narrow", sans-serif`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(name, 0, 0)
  ctx.restore()
}

export interface Dots {
  offense: [string, string]
  defense: [string, string]
  jerseys: (number | null)[] // 22, offense first
}

export interface Extras {
  poses?: Map<number, 'down' | 'dive'> // knocked down, or diving toward the ball carrier
  burst?: number // the carrier's speed lines (0-1), bursting away from a missed tackle
  prev?: ArrayLike<number> | null // positions a moment ago (which way everyone is going)
}

/** The players at ``positions`` (x0, y0 … x21, y21): dots in their team's colours, with numbers. A
 * player knocked down is drawn flat and dimmed, a diving tackler stretched toward the carrier, and
 * a carrier bursting away trails speed lines. */
export function drawPlayers(ctx: CanvasRenderingContext2D, cam: Camera, positions: ArrayLike<number>, dots: Dots, carrier: number, extras: Extras = {}) {
  const r = Math.max(8, cam.scale * 0.95) // big enough on a phone for the jersey number
  const offense = dotColors(dots.offense)
  const defense = dotColors(dots.defense, offense.fill)
  const { poses, burst = 0, prev } = extras
  if (burst > 0 && carrier >= 0 && prev) speedLines(ctx, cam, positions, prev, carrier, r, burst)
  ctx.font = `700 ${Math.round(r * 1.1)}px "Barlow Condensed", "Arial Narrow", sans-serif`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  for (let i = 0; i < 22; i++) {
    const [sx, sy] = at(cam, positions[2 * i], positions[2 * i + 1])
    const look = i < 11 ? offense : defense
    const pose = poses?.get(i)
    ctx.beginPath()
    if (pose === 'down') {
      ctx.ellipse(sx, sy, r * 1.35, r * 0.6, 0.6, 0, Math.PI * 2)
    } else if (pose === 'dive' && carrier >= 0) {
      const [cx, cy] = at(cam, positions[2 * carrier], positions[2 * carrier + 1])
      ctx.ellipse(sx, sy, r * 1.45, r * 0.75, Math.atan2(cy - sy, cx - sx), 0, Math.PI * 2)
    } else {
      ctx.arc(sx, sy, r, 0, Math.PI * 2)
    }
    ctx.globalAlpha = pose === 'down' ? 0.7 : 1
    ctx.fillStyle = look.fill
    ctx.fill()
    ctx.globalAlpha = 1
    ctx.lineWidth = i === carrier ? Math.max(2.5, r * 0.32) : Math.max(1.5, r * 0.18)
    ctx.strokeStyle = i === carrier ? '#ffc107' : look.ring
    ctx.stroke()
    const number = dots.jerseys[i]
    if (number !== null && number !== undefined && r >= 7 && pose !== 'down') {
      ctx.fillStyle = look.ink
      ctx.fillText(String(number), sx, sy + 0.5)
    }
  }
}

function dotColors([primary, secondary]: [string, string], against?: string) {
  let fill = primary
  // Two teams in the same colour: the defense wears its other one.
  if (against && contrast(fill, against) < 1.6) fill = contrast(secondary, against) >= 1.6 ? secondary : '#e8edf3'
  const ring = contrast(secondary, fill) >= 1.5 ? secondary : contrast('#ffffff', fill) > 2 ? '#ffffff' : '#0b0f14'
  return { fill: contrast(fill, '#1d4a2c') < 1.3 ? markColor([primary, secondary]) : fill, ring, ink: inkOn(fill) }
}

function speedLines(ctx: CanvasRenderingContext2D, cam: Camera, positions: ArrayLike<number>, prev: ArrayLike<number>, i: number, r: number, k: number) {
  const [sx, sy] = at(cam, positions[2 * i], positions[2 * i + 1])
  const [px, py] = at(cam, prev[2 * i], prev[2 * i + 1])
  const dx = sx - px
  const dy = sy - py
  const n = Math.hypot(dx, dy)
  if (n < 0.5) return
  const ux = dx / n
  const uy = dy / n
  ctx.strokeStyle = `rgba(255, 255, 255, ${0.55 * k})`
  ctx.lineWidth = Math.max(1.5, r * 0.18)
  ctx.lineCap = 'round'
  ctx.beginPath()
  for (const off of [-0.7, 0, 0.7]) {
    const ox = -uy * off * r
    const oy = ux * off * r
    const len = r * (2.2 + (off === 0 ? 1 : 0)) * k
    ctx.moveTo(sx - ux * r * 1.2 + ox, sy - uy * r * 1.2 + oy)
    ctx.lineTo(sx - ux * (r * 1.2 + len) + ox, sy - uy * (r * 1.2 + len) + oy)
  }
  ctx.stroke()
}

export interface BallLook {
  mode: 'carried' | 'spiral' | 'tumble'
  heading: number | null // the direction it's going on the screen (radians), if it's moving
  spin: number // its rotation (radians): the spiral's roll, or the tumble's end over end
}

const LEATHER = '#7b3f1d'
const LEATHER_DARK = '#4f2611'

/** The ball at field (x, y), ``height`` yards up: its shadow on the grass, the ball above it (higher
 * looks bigger and further from its shadow). A college ball: brown, a white stripe near each end,
 * white laces. Thrown, it points along its flight and rolls in a spiral (the laces come round); kicked,
 * it tumbles end over end. */
export function drawBall(ctx: CanvasRenderingContext2D, cam: Camera, x: number, y: number, height: number, look: BallLook = { mode: 'carried', heading: null, spin: 0 }) {
  const [sx, sy] = at(cam, x, y)
  const size = Math.max(3.5, cam.scale * 0.5)
  const lift = Math.max(0, height) * cam.scale * 0.55
  const grow = 1 + Math.min(0.6, height * 0.04)
  const along = look.heading ?? (cam.vertical ? -Math.PI / 2 : 0)
  // end over end, the ball's length comes and goes as it turns toward and away from the camera
  const turn = look.mode === 'tumble' ? Math.abs(Math.cos(look.spin)) : 1
  const half = size * 1.35 * grow * (0.45 + 0.55 * turn)
  const thick = size * 0.82 * grow
  ctx.fillStyle = 'rgba(0, 0, 0, 0.35)'
  ctx.beginPath()
  ctx.ellipse(sx, sy, half * 0.85, thick * 0.6, along, 0, Math.PI * 2)
  ctx.fill()

  ctx.save()
  ctx.translate(sx, sy - lift)
  ctx.rotate(along)
  const shade = ctx.createLinearGradient(0, -thick, 0, thick)
  shade.addColorStop(0, '#9a5428')
  shade.addColorStop(0.55, LEATHER)
  shade.addColorStop(1, LEATHER_DARK)
  ctx.fillStyle = shade
  ctx.strokeStyle = LEATHER_DARK
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.ellipse(0, 0, half, thick, 0, 0, Math.PI * 2)
  ctx.fill()
  ctx.stroke()
  ctx.clip()
  // the stripes near each end, around the ball
  ctx.strokeStyle = '#f7f4ee'
  ctx.lineWidth = Math.max(1, half * 0.13)
  ctx.beginPath()
  for (const end of [-0.6, 0.6]) {
    ctx.moveTo(end * half, -thick)
    ctx.lineTo(end * half, thick)
  }
  ctx.stroke()
  // the laces: on top, they roll round with the spiral (and are hidden on the far side)
  const roll = look.mode === 'spiral' ? look.spin : 0
  const face = Math.cos(roll)
  if (face > -0.2) {
    const off = Math.sin(roll) * thick * 0.75
    ctx.globalAlpha = Math.min(1, 0.35 + face)
    ctx.lineWidth = Math.max(1, thick * 0.16)
    ctx.beginPath()
    ctx.moveTo(-half * 0.32, off)
    ctx.lineTo(half * 0.32, off)
    const tick = thick * 0.22 * Math.max(0.3, face)
    for (let k = -2; k <= 2; k++) {
      const lx = (k / 2) * half * 0.26
      ctx.moveTo(lx, off - tick)
      ctx.lineTo(lx, off + tick)
    }
    ctx.stroke()
    ctx.globalAlpha = 1
  }
  ctx.restore()
}

/** A hit burst at field (x, y): a ring and short spokes, ``k`` from 0 (the hit) to 1 (gone). */
export function drawBurst(ctx: CanvasRenderingContext2D, cam: Camera, x: number, y: number, k: number, color: string) {
  const [sx, sy] = at(cam, x, y)
  const r = Math.max(10, cam.scale * 1.2) * (1 + 1.6 * k)
  ctx.save()
  ctx.globalAlpha = Math.max(0, 1 - k)
  ctx.strokeStyle = color
  ctx.lineWidth = Math.max(2, cam.scale * 0.3) * (1 - k * 0.6)
  ctx.beginPath()
  ctx.arc(sx, sy, r, 0, Math.PI * 2)
  ctx.stroke()
  ctx.strokeStyle = '#ffffff'
  ctx.beginPath()
  for (let a = 0; a < 8; a++) {
    const ang = (a / 8) * Math.PI * 2 + 0.3
    ctx.moveTo(sx + Math.cos(ang) * r * 1.15, sy + Math.sin(ang) * r * 1.15)
    ctx.lineTo(sx + Math.cos(ang) * r * 1.55, sy + Math.sin(ang) * r * 1.55)
  }
  ctx.stroke()
  ctx.restore()
}

/** A bold text pop over the field in a team's colours, ``k`` from 0 (it lands) to 1 (gone). */
export function drawPop(ctx: CanvasRenderingContext2D, cam: Camera, text: string, fill: string, edge: string, k: number, still: boolean) {
  const size = Math.max(26, Math.min(64, cam.width / Math.max(6, text.length * 0.62)))
  const grow = still ? 1 : k < 0.12 ? 0.6 + (k / 0.12) * 0.5 : k < 0.2 ? 1.1 - ((k - 0.12) / 0.08) * 0.1 : 1
  ctx.save()
  ctx.globalAlpha = k > 0.75 ? Math.max(0, 1 - (k - 0.75) / 0.25) : 1
  ctx.translate(cam.width / 2, cam.height * 0.38)
  ctx.rotate(-0.06)
  ctx.scale(grow, grow)
  ctx.font = `800 italic ${Math.round(size)}px "Barlow Condensed", "Arial Narrow", sans-serif`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.lineJoin = 'round'
  ctx.lineWidth = Math.max(4, size * 0.14)
  ctx.strokeStyle = edge
  ctx.strokeText(text, 0, 0)
  ctx.fillStyle = fill
  ctx.fillText(text, 0, 0)
  ctx.restore()
}

/** A field point on the screen (for the director's effects). */
export function screenAt(cam: Camera, x: number, y: number): [number, number] {
  return at(cam, x, y)
}
