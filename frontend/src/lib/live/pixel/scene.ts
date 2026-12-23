import { drawOutlined, drawText, textWidth } from './font'
import { distance, lightness, mix, rgb, shade, WHITE, type Kit } from './palette'
import {
  DEPTH,
  FAR_SIDE,
  FIELD_H,
  FIELD_TOP,
  FIELD_WIDTH,
  FRONT_ROWS,
  NEAR_SIDE,
  NEAR_WALL,
  PPY,
  SCENE_H,
  SCENE_W,
  SKY,
  STANDS,
  WALL,
  sceneX,
  sceneY,
} from './sideCamera'
import { Bodies, SIZE } from '../bodies'
import { relaxed } from '../rig/pose'
import { portrait, type Look } from '../rig/sprites'

// The side view's stadium (docs/LIVE.md, "Side view"), painted once at native resolution: the sky
// and light towers, the far stands, the wall, both sidelines with their benches, the field (mowing
// stripes, yard lines, numbers, hashes, the end zones in the colours of the teams defending them, a
// logo at midfield), the near wall and the front rows below the camera. The crowd is painted
// separately in a few frames so it can bounce. Everything here is drawn with whole pixels.

export interface SceneTeam {
  abbr: string
  name: string // the nickname, for the end zone
  primary: string
  secondary: string
  kit: Kit
}

export const GRASS_A = '#4a9a3e'
export const GRASS_B = '#418c38'
const GRASS_OUT = '#3a7c35'
const PAINT = '#f1f2ea'
const SEATS = '#2b2f3b'
const CONCRETE = '#3a3f4c'

/** The players' pixels are finer than the stadium's: this many to a scene pixel, each way. */
export const FINE = 2
/** How the side view draws a player (rig/sprites.ts): from the sideline, a little above him. */
export const SIDE_LOOK: Look = { size: PPY * FINE * SIZE, cell: 76, footX: 38, footY: 64, pitch: 0.36, finish: 'pixel', every: 1 / 18, turns: 16 }

/** A repeatable hash of an integer, 0-1. */
export function noise(n: number): number {
  let h = Math.imul(n | 0, 0x27d4eb2d) ^ 0x165667b1
  h = Math.imul(h ^ (h >>> 15), 0x85ebca6b)
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35)
  h ^= h >>> 16
  return (h >>> 0) / 4294967296
}

function canvas(w: number, h: number): HTMLCanvasElement | null {
  if (typeof document === 'undefined') return null
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  return c
}

function rect(g: CanvasRenderingContext2D, color: string, x: number, y: number, w: number, h: number) {
  g.fillStyle = color
  g.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h))
}

/** Ink that reads on ``bg``: its other colour if far enough apart, else white or near-black. */
export function inkFor(bg: string, other: string): string {
  if (distance(bg, other) > 160) return other
  return lightness(bg) > 0.6 ? '#15171d' : WHITE
}

/** The whole stadium, without the crowd: SCENE_W × SCENE_H. ``left`` is the team whose end zone is
 * on the left; ``home`` gets the midfield logo, the stadium's colours and the far sideline. */
export function paintStadium(left: SceneTeam, right: SceneTeam, home: SceneTeam, away: SceneTeam): HTMLCanvasElement | null {
  const c = canvas(SCENE_W, SCENE_H)
  const g = c?.getContext('2d')
  if (!c || !g) return null
  g.imageSmoothingEnabled = false
  paintSky(g)
  paintStands(g, home)
  paintWall(g, SKY + STANDS, WALL, home, away)
  // the far sideline: the home bench
  rect(g, GRASS_OUT, 0, FIELD_TOP - FAR_SIDE, SCENE_W, FAR_SIDE)
  paintField(g, left, right, home)
  // the near sideline: the visitors' bench
  rect(g, GRASS_OUT, 0, FIELD_TOP + FIELD_H + 2, SCENE_W, NEAR_SIDE - 2)
  texture(g, 0, FIELD_TOP - FAR_SIDE, SCENE_W, FAR_SIDE, 0.05, 11)
  texture(g, 0, FIELD_TOP + FIELD_H + 2, SCENE_W, NEAR_SIDE - 2, 0.05, 12)
  paintBench(g, FIELD_TOP - 4)
  paintBench(g, FIELD_TOP + FIELD_H + NEAR_SIDE - 3)
  paintWall(g, FIELD_TOP + FIELD_H + NEAR_SIDE, NEAR_WALL, away, home)
  rect(g, '#1b1e26', 0, SCENE_H - FRONT_ROWS, SCENE_W, FRONT_ROWS)
  return c
}

function paintSky(g: CanvasRenderingContext2D) {
  // dusk: deep blue at the top to a lit haze over the stadium
  for (let y = 0; y < SKY; y++) {
    const k = y / SKY
    rect(g, mix('#0b1230', '#3b4f86', k * k), 0, y, SCENE_W, 1)
  }
  for (let i = 0; i < 70; i++) {
    const x = Math.floor(noise(i * 7 + 1) * SCENE_W)
    const y = Math.floor(noise(i * 7 + 2) * SKY * 0.6)
    rect(g, noise(i) > 0.7 ? '#e8ecff' : '#8f9cc8', x, y, 1, 1)
  }
  // light towers over the stands
  for (const u of [-6, 30, 70, 106]) {
    const x = Math.round(sceneX(u))
    rect(g, '#5d6474', x + 6, 8, 2, SKY)
    rect(g, '#2d313c', x - 1, 3, 16, 7)
    for (let k = 0; k < 7; k++) rect(g, k % 2 ? '#fff6c8' : '#ffffff', x + 2 * k, 4, 1, 2)
    for (let k = 0; k < 7; k++) rect(g, k % 2 ? '#ffffff' : '#fff6c8', x + 2 * k, 7, 1, 2)
    // their glow
    g.fillStyle = 'rgba(255, 246, 200, 0.10)'
    g.fillRect(x - 6, 0, 28, 14)
  }
}

const UPPER = 26 // rows of the upper deck
const FASCIA = 9 // the band between the decks

function paintStands(g: CanvasRenderingContext2D, home: SceneTeam) {
  const top = SKY
  rect(g, SEATS, 0, top, SCENE_W, STANDS)
  // seat rows: a slightly lighter line every 5 rows
  for (let y = top + 2; y < top + STANDS; y += 5) rect(g, '#333846', 0, y + 3, SCENE_W, 1)
  // the fascia between the decks, in the home colours, with the school's name along it
  const fy = top + UPPER
  rect(g, home.primary, 0, fy, SCENE_W, FASCIA)
  rect(g, shade(home.primary, 0.35), 0, fy + FASCIA - 1, SCENE_W, 1)
  rect(g, mix(home.primary, '#ffffff', 0.25), 0, fy, SCENE_W, 1)
  const ink = inkFor(home.primary, home.secondary)
  const word = home.abbr.toUpperCase()
  const step = textWidth(word) + 34
  g.fillStyle = ink
  for (let x = 12; x < SCENE_W; x += step) drawText(g, word, x, fy + 1)
  // aisles: stairs down through both decks
  for (let x = 40; x < SCENE_W; x += 136) {
    rect(g, CONCRETE, x, top, 3, UPPER)
    rect(g, CONCRETE, x + 60, fy + FASCIA, 3, STANDS - UPPER - FASCIA)
    for (let y = top + 1; y < top + STANDS; y += 2) {
      if (y >= fy && y < fy + FASCIA) continue
      rect(g, '#4a5060', y < fy ? x : x + 60, y, 3, 1)
    }
  }
}

/** Is scene column ``x`` an aisle in the deck containing row ``y``? (No crowd there.) */
function aisle(x: number, y: number): boolean {
  const fy = SKY + UPPER
  const base = y < fy ? 40 : 100
  const k = (((x - base) % 136) + 136) % 136
  return k < 3
}

function paintWall(g: CanvasRenderingContext2D, y: number, h: number, a: SceneTeam, b: SceneTeam) {
  rect(g, '#14171e', 0, y, SCENE_W, h)
  // padded panels, alternating the two teams' colours, with their names
  const panel = 76
  for (let x = 0, i = 0; x < SCENE_W; x += panel, i++) {
    const team = i % 3 === 2 ? b : a
    const bg = i % 2 ? team.primary : shade(team.primary, 0.18)
    rect(g, bg, x + 1, y + 1, panel - 2, h - 2)
    rect(g, mix(bg, '#ffffff', 0.18), x + 1, y + 1, panel - 2, 1)
    g.fillStyle = inkFor(bg, team.secondary)
    const word = team.abbr.toUpperCase()
    drawText(g, word, x + Math.round((panel - textWidth(word)) / 2), y + Math.round((h - 7) / 2))
  }
}

/** A team's bench along a sideline, its feet at ``y`` (the men by it are drawn over it: benchMen). */
function paintBench(g: CanvasRenderingContext2D, y: number) {
  const x0 = sceneX(32)
  const x1 = sceneX(68)
  rect(g, '#6a7180', x0, y - 6, x1 - x0, 2)
  rect(g, '#474d5a', x0, y - 4, x1 - x0, 1)
  for (let x = x0 + 4; x < x1; x += 22) rect(g, '#474d5a', x, y - 4, 1, 4)
}

/** The men standing by a team's bench, painted once at the players' finer pixels (``FINE`` to a scene
 * pixel): where each stands (scene x and y, his feet) and his picture. */
export function benchMen(team: SceneTeam, y: number, near: boolean, seed: number): { x: number; y: number; image: HTMLCanvasElement | null }[] {
  const x0 = sceneX(32)
  const x1 = sceneX(68)
  const out: { x: number; y: number; image: HTMLCanvasElement | null }[] = []
  for (let k = 0; k < 18; k++) {
    const r = (n: number) => noise(seed * 100 * n + k)
    const f = new Bodies().figures[0]
    f.pose = relaxed({ phase: 0, speed: 0, mf: 1, ms: 0, leanF: 0, leanS: 0, beat: r(7) * 9 }, Math.floor(r(2) * 15))
    f.build = { wide: 0.95 + 0.3 * r(8), tall: 0.97 + 0.07 * r(9) }
    // watching the game: the far bench faces us, the near one away
    const yaw = (near ? -1 : 1) * (Math.PI / 2 + (r(4) - 0.5) * 1.8)
    const image = portrait(f, yaw, { kit: team.kit, skin: Math.floor(r(3) * 5), number: 1 + Math.floor(r(5) * 98) }, SIDE_LOOK)
    out.push({ x: x0 + 6 + r(1) * (x1 - x0 - 12), y: y + (k % 3), image })
  }
  return out.sort((a, b) => a.y - b.y)
}

/** Speckle: a share of the pixels in a rectangle a touch lighter or darker. */
function texture(g: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, amount: number, seed: number) {
  const image = g.getImageData(x, y, w, h)
  const d = image.data
  for (let i = 0; i < w * h; i++) {
    const n = noise(i * 31 + seed * 7919)
    if (n > amount * 2) continue
    const f = n < amount ? 0.92 : 1.07
    d[4 * i] = Math.min(255, d[4 * i] * f)
    d[4 * i + 1] = Math.min(255, d[4 * i + 1] * f)
    d[4 * i + 2] = Math.min(255, d[4 * i + 2] * f)
  }
  g.putImageData(image, x, y)
}

const HASHES = [23.58, 29.75]

function paintField(g: CanvasRenderingContext2D, left: SceneTeam, right: SceneTeam, home: SceneTeam) {
  const top = FIELD_TOP
  const vy = (v: number) => Math.round(sceneY(v))
  const ux = (u: number) => Math.round(sceneX(u))
  // the grass, mown in five-yard stripes, and the end zones
  rect(g, GRASS_OUT, 0, top - 2, SCENE_W, FIELD_H + 4)
  for (let u = 0; u < 100; u += 5) rect(g, (u / 5) % 2 ? GRASS_B : GRASS_A, ux(u), top, ux(u + 5) - ux(u), FIELD_H)
  texture(g, ux(-12), top, ux(112) - ux(-12), FIELD_H, 0.06, 3)
  endZone(g, left, ux(-10), ux(0), top, -1)
  endZone(g, right, ux(100), ux(110), top, 1)
  // midfield: the home side's logo, a disc seen at an angle
  logo(g, home, ux(50), vy(FIELD_WIDTH / 2))
  // the white paint: sidelines, end lines, goal lines, every five yards
  rect(g, PAINT, ux(-10), top - 2, ux(110) - ux(-10) + 1, 2)
  rect(g, PAINT, ux(-10), top + FIELD_H, ux(110) - ux(-10) + 1, 2)
  for (let u = -10; u <= 110; u += 5) {
    if (u === -5 || u === 105) continue
    const goal = u === 0 || u === 100
    rect(g, PAINT, ux(u) - (goal ? 1 : 0), top, goal ? 2 : 1, FIELD_H)
  }
  // hash marks every yard: on both hashes and by the sidelines
  for (let u = 1; u < 100; u++) {
    if (u % 5 === 0) continue
    for (const v of [...HASHES, 1.2, FIELD_WIDTH - 1.6]) rect(g, PAINT, ux(u), vy(v), 1, 2)
  }
  // yard numbers every ten, near and far (the far ones read upside down, as on TV)
  g.fillStyle = PAINT
  for (let u = 10; u < 100; u += 10) {
    const label = String(Math.min(u, 100 - u))
    const w = textWidth(label, 2) * 2
    const x = ux(u) - Math.round(w / 2)
    drawText(g, label, x, vy(FIELD_WIDTH - 11.2), { sx: 2, sy: 1, spacing: 2 })
    drawText(g, label, x, vy(9.4), { sx: 2, sy: 1, spacing: 2 })
    if (u !== 50) {
      // the arrow beside each number, pointing to the nearer goal
      const toward = u < 50 ? -1 : 1
      for (const v of [FIELD_WIDTH - 11.2, 9.4]) {
        const ax = toward < 0 ? x - 5 : x + w + 3
        const ay = vy(v) + 2
        rect(g, PAINT, toward < 0 ? ax : ax + 1, ay + 1, 1, 1)
        rect(g, PAINT, toward < 0 ? ax + 1 : ax, ay, 1, 3)
      }
    }
  }
}

function endZone(g: CanvasRenderingContext2D, team: SceneTeam, x0: number, x1: number, top: number, side: -1 | 1) {
  const fill = team.primary
  rect(g, fill, x0, top, x1 - x0, FIELD_H)
  // diagonal pinstripes in a darker shade
  const dark = shade(fill, 0.18)
  for (let y = 0; y < FIELD_H; y++) {
    for (let x = x0; x < x1; x++) if ((x + y * 2) % 10 < 3) rect(g, dark, x, top + y, 1, 1)
  }
  // the name, painted across the end zone and read from the field
  let name = team.name.toUpperCase()
  if (textWidth(name, 2) * 2 > FIELD_H - 24) name = team.abbr.toUpperCase()
  const along = textWidth(name, 2) * 2
  const ink = inkFor(fill, team.secondary)
  const edge = lightness(ink) > 0.5 ? shade(fill, 0.45) : mix(fill, '#ffffff', 0.5)
  const x = Math.round((x0 + x1) / 2 - (7 * 6) / 2)
  const y = Math.round(top + (FIELD_H - along) / 2)
  drawOutlined(g, name, x, y, ink, edge, { sx: 6, sy: 2, spacing: 2, turn: side < 0 ? 3 : 1 })
}

function logo(g: CanvasRenderingContext2D, home: SceneTeam, cx: number, cy: number) {
  const rx = 5 * PPY
  const ry = 5 * PPY * DEPTH
  const rim = inkFor(home.primary, home.secondary)
  for (let y = -Math.ceil(ry) - 1; y <= ry + 1; y++) {
    for (let x = -rx - 2; x <= rx + 2; x++) {
      if ((x / (rx + 1.5)) ** 2 + (y / (ry + 1)) ** 2 > 1) continue
      rect(g, (x / rx) ** 2 + (y / ry) ** 2 <= 1 ? home.primary : rim, cx + x, cy + y, 1, 1)
    }
  }
  const word = home.abbr.toUpperCase()
  const w = textWidth(word) * 2
  g.fillStyle = rim
  drawText(g, word, Math.round(cx - w / 2), Math.round(cy - 3), { sx: 2, sy: 1 })
}

// --- The crowd -----------------------------------------------------------------------------

export type CrowdFrame = 0 | 1 | 2 | 3 // still, still (shuffled), home fans up, away fans up

/** The crowd for the far stands and the front rows below the camera, in four frames: two still
 * ones (a few people shift between them) and one each with the home or the away fans on their
 * feet, arms up. Each frame is SCENE_W wide: the far stands (STANDS rows) above the front rows. */
export function paintCrowd(home: SceneTeam, away: SceneTeam): (HTMLCanvasElement | null)[] {
  const h = STANDS + FRONT_ROWS
  const frames: (HTMLCanvasElement | null)[] = []
  const skins = ['#f0c8a0', '#d9a37a', '#b27549', '#8a5434', '#5f3720']
  const hair = ['#2a1d14', '#4a3221', '#1a1a1a', '#7a5a33', '#c9a25a']
  const homeShirts = [home.primary, home.primary, home.primary, home.secondary, WHITE]
  const awayShirts = [away.primary, away.primary, away.secondary, WHITE]
  const neutral = ['#8b93a3', '#c8ccd4', '#5d6573']
  for (let f = 0; f < 4; f++) {
    const c = canvas(SCENE_W, h)
    const g = c?.getContext('2d')
    if (!c || !g) {
      frames.push(null)
      continue
    }
    const image = g.createImageData(SCENE_W, h)
    const d = image.data
    const put = (x: number, y: number, color: string) => {
      if (x < 0 || y < 0 || x >= SCENE_W || y >= h) return
      const [r, gg, b] = rgb(color)
      const o = (y * SCENE_W + x) * 4
      d[o] = r
      d[o + 1] = gg
      d[o + 2] = b
      d[o + 3] = 255
    }
    // the far stands: rows of small fans (a head, a shirt), every 5 rows, three columns apart
    let n = 0
    for (let row = 0; row * 5 + 2 < STANDS; row++) {
      const y = row * 5 + 2
      if (y + 4 > UPPER && y < UPPER + FASCIA) continue
      for (let x = (row % 2) + 1; x < SCENE_W - 2; x += 3) {
        n++
        if (aisle(x, SKY + y) || aisle(x + 1, SKY + y)) continue
        const r = noise(n * 13 + 5)
        if (r < 0.06) continue // an empty seat
        const u = x / PPY - 18
        const awaySection = (u > 64 && u < 88 && y > UPPER) || (u > 12 && u < 30 && y < UPPER)
        const fan = awaySection ? (noise(n * 3) < 0.85 ? 'away' : 'home') : noise(n * 3) < 0.94 ? 'home' : 'away'
        const shirts = fan === 'home' ? homeShirts : awayShirts
        const shirt = noise(n * 17) < 0.08 ? neutral[Math.floor(noise(n * 19) * 3)] : shirts[Math.floor(noise(n * 23) * shirts.length)]
        const skin = skins[Math.floor(noise(n * 29) * skins.length)]
        const up = (f === 2 && fan === 'home') || (f === 3 && fan === 'away')
        // a few shift between the two still frames
        const shift = f === 1 && noise(n * 37) < 0.18 ? -1 : 0
        const lift = up ? -1 : shift
        put(x, y + 1 + lift, skin)
        put(x + 1, y + 1 + lift, skin)
        put(x, y + 2 + lift, shirt)
        put(x + 1, y + 2 + lift, shirt)
        put(x, y + 3 + lift, shade(shirt, 0.25))
        put(x + 1, y + 3 + lift, shade(shirt, 0.25))
        if (up) {
          put(x - 1, y + lift, skin)
          put(x + 2, y + lift, skin)
          put(x - 1, y + 1 + lift, shirt)
          put(x + 2, y + 1 + lift, shirt)
        } else if (f === 1 && noise(n * 41) < 0.05) {
          put(x + 2, y + 1, skin) // a wave, a point
        }
      }
    }
    // the front rows, just below the camera: bigger, seen from behind (hair and shoulders)
    for (let row = 0; row < 3; row++) {
      const y = STANDS + 6 + row * 12
      for (let x = (row % 2) * 4 - 2; x < SCENE_W; x += 8) {
        n++
        const r = noise(n * 43)
        if (r < 0.04) continue
        const fan = noise(n * 47) < 0.8 ? 'home' : 'away'
        const shirts = fan === 'home' ? homeShirts : awayShirts
        const shirt = shirts[Math.floor(noise(n * 53) * shirts.length)]
        const top = noise(n * 59) < 0.25 ? shirts[0] : hair[Math.floor(noise(n * 61) * hair.length)]
        const skin = skins[Math.floor(noise(n * 67) * skins.length)]
        const up = (f === 2 && fan === 'home') || (f === 3 && fan === 'away')
        const lift = up ? -2 : f === 1 && noise(n * 71) < 0.2 ? -1 : 0
        const yy = y + lift
        for (let k = 0; k < 4; k++) for (let j = 0; j < 4; j++) put(x + 2 + k, yy + j, j === 3 ? skin : top)
        for (let k = 0; k < 8; k++) for (let j = 4; j < 11; j++) put(x + k, yy + j, k === 0 || k === 7 ? shade(shirt, 0.3) : shirt)
        if (up) {
          for (let j = -4; j < 4; j++) {
            put(x, yy + j, skin)
            put(x + 7, yy + j, skin)
          }
        }
      }
    }
    g.putImageData(image, 0, 0)
    frames.push(c)
  }
  return frames
}

// --- Goalposts, the ball, shadows -----------------------------------------------------------

export const POST_W = 20
export const POST_H = 92
/** The goalpost on the end line, as seen from the side: the gooseneck rising behind the end line,
 * the crossbar running across the field (up and away from the camera), the uprights. ``out``: +1
 * at the right end (the post leans that way), -1 at the left. Its anchor is the gooseneck's foot:
 * (POST_W / 2, POST_H - 1). */
export function paintPost(out: 1 | -1): HTMLCanvasElement | null {
  const c = canvas(POST_W, POST_H)
  const g = c?.getContext('2d')
  if (!c || !g) return null
  const yellow = '#f6d02c'
  const dark = '#b38f10'
  const ax = POST_W / 2
  const ay = POST_H - 1
  const across = (FIELD_WIDTH / 2 - 23.58) * PPY * DEPTH // half the crossbar's span on screen
  const barUp = Math.round(3.33 * PPY * 0.85) // ten feet
  const rise = 42 // the uprights above the crossbar (shortened)
  const lean = 3 * -out // the far upright sits a little toward the field (a hint of perspective)
  const px = (x: number, y: number, col: string, w = 1, h = 1) => {
    g.fillStyle = col
    g.fillRect(Math.round(x), Math.round(y), w, h)
  }
  // the gooseneck: a pole from behind the end line, curving forward to the crossbar
  for (let y = 0; y < barUp - 3; y++) px(ax + 2 * out, ay - y, y % 2 ? yellow : dark, 2, 1)
  px(ax + out, ay - barUp + 3, yellow, 2, 1)
  px(ax, ay - barUp + 2, yellow, 2, 1)
  // the crossbar: from the near upright (lower on screen) to the far one (higher)
  const nearY = ay - barUp + Math.round(across)
  const farY = ay - barUp - Math.round(across)
  for (let y = farY; y <= nearY; y++) {
    const k = (y - farY) / Math.max(1, nearY - farY)
    px(ax + lean * (1 - k), y, yellow, 2, 1)
  }
  // the uprights
  for (let y = 0; y < rise; y++) {
    px(ax + lean, farY - y, y % 3 === 0 ? dark : yellow, 1, 1)
    px(ax, nearY - y, yellow, 2, 1)
  }
  // a little flag on top of the near upright
  px(ax + 2, nearY - rise, '#ff7b2e', 3, 2)
  px(ax + lean + 1, farY - rise, '#ff7b2e', 2, 2)
  return c
}

/** A soft shadow on the grass, ``w`` wide. */
export function paintShadow(w: number, h: number, alpha: number): HTMLCanvasElement | null {
  const c = canvas(w, h)
  const g = c?.getContext('2d')
  if (!c || !g) return null
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const d = ((x + 0.5 - w / 2) / (w / 2)) ** 2 + ((y + 0.5 - h / 2) / (h / 2)) ** 2
      if (d > 1) continue
      g.fillStyle = `rgba(10, 30, 12, ${d < 0.45 ? alpha : alpha * 0.6})`
      g.fillRect(x, y, 1, 1)
    }
  }
  return c
}
