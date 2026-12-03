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
export function camera(width: number, height: number, center: number): Camera {
  const vertical = width <= height * 1.15
  const scale = vertical ? width / (FIELD_WIDTH + 2 * MARGIN) : height / (FIELD_WIDTH + 2 * MARGIN)
  const half = (vertical ? height : width) / scale / 2
  // Keep the view on the field (its end lines at -10 and 110, with a little room).
  const lo = -12 + half
  const hi = 112 - half
  return { vertical, center: lo > hi ? 50 : Math.min(hi, Math.max(lo, center)), scale, width, height }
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

/** The players at ``positions`` (x0, y0 … x21, y21): dots in their team's colours, with numbers. */
export function drawPlayers(ctx: CanvasRenderingContext2D, cam: Camera, positions: ArrayLike<number>, dots: Dots, carrier: number) {
  const r = Math.max(8, cam.scale * 0.95) // big enough on a phone for the jersey number
  const offense = dotColors(dots.offense)
  const defense = dotColors(dots.defense, offense.fill)
  ctx.font = `700 ${Math.round(r * 1.1)}px "Barlow Condensed", "Arial Narrow", sans-serif`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  for (let i = 0; i < 22; i++) {
    const [sx, sy] = at(cam, positions[2 * i], positions[2 * i + 1])
    const look = i < 11 ? offense : defense
    ctx.beginPath()
    ctx.arc(sx, sy, r, 0, Math.PI * 2)
    ctx.fillStyle = look.fill
    ctx.fill()
    ctx.lineWidth = i === carrier ? Math.max(2.5, r * 0.32) : Math.max(1.5, r * 0.18)
    ctx.strokeStyle = i === carrier ? '#ffc107' : look.ring
    ctx.stroke()
    const number = dots.jerseys[i]
    if (number !== null && number !== undefined && r >= 7) {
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

/** The ball at field (x, y), ``height`` yards up: its shadow on the grass, the ball above it (higher
 * looks bigger and further from its shadow). */
export function drawBall(ctx: CanvasRenderingContext2D, cam: Camera, x: number, y: number, height: number) {
  const [sx, sy] = at(cam, x, y)
  const size = Math.max(3.5, cam.scale * 0.5)
  const lift = Math.max(0, height) * cam.scale * 0.55
  ctx.fillStyle = 'rgba(0, 0, 0, 0.35)'
  ctx.beginPath()
  ctx.ellipse(sx, sy, size * 1.1, size * 0.6, 0, 0, Math.PI * 2)
  ctx.fill()
  const grow = 1 + Math.min(0.6, height * 0.04)
  ctx.fillStyle = '#8b4a24'
  ctx.strokeStyle = '#f5f5f5'
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.ellipse(sx, sy - lift, size * 1.3 * grow, size * 0.8 * grow, cam.vertical ? -Math.PI / 2 : 0, 0, Math.PI * 2)
  ctx.fill()
  ctx.stroke()
}
