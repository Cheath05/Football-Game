// The uniforms (docs/LIVE.md, "Players"): each team's kit, worked out from its two school colours, and
// the skin tones. Both views dress their players from here (rig/kit.ts). Pure: no canvas.

export type Rgb = [number, number, number]

export function rgb(hex: string): Rgb {
  const h = /^#?([0-9a-f]{6})$/i.exec(hex.trim())?.[1] ?? '808080'
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]
}

export function hex([r, g, b]: Rgb): string {
  return `#${[r, g, b].map((c) => Math.max(0, Math.min(255, Math.round(c))).toString(16).padStart(2, '0')).join('')}`
}

/** ``c`` mixed toward ``to`` by ``k`` (0-1). */
export function mix(c: string, to: string, k: number): string {
  const a = rgb(c)
  const b = rgb(to)
  return hex([a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k])
}

/** How far apart two colours look (a weighted RGB distance, 0-~765). */
export function distance(a: string, b: string): number {
  const [r1, g1, b1] = rgb(a)
  const [r2, g2, b2] = rgb(b)
  const rm = (r1 + r2) / 2
  const dr = r1 - r2
  const dg = g1 - g2
  const db = b1 - b2
  return Math.sqrt((2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db)
}

/** Perceived lightness, 0-1. */
export function lightness(c: string): number {
  const [r, g, b] = rgb(c)
  return (0.299 * r + 0.587 * g + 0.114 * b) / 255
}

/** A darker shade for the side away from the light: toward black, or for a colour that's already
 * very dark, a touch lighter so the shape still reads. */
export function shade(c: string, k = 0.3): string {
  return lightness(c) < 0.12 ? mix(c, '#4a5060', 0.25) : mix(c, '#06080c', k)
}

export const WHITE = '#f3f2ee'
export const OUTLINE = '#15171d'
const MASK = '#a9adb5'

/** A team's uniform. The home team wears its primary colour; the visitors wear white with their
 * colours as trim (as college teams do), unless that would look like the home side. */
export interface Kit {
  helmet: string
  stripe: string
  mask: string
  jersey: string
  trim: string
  pants: string
  socks: string
}

function apart(a: string, b: string, at = 110): boolean {
  return distance(a, b) >= at
}

/** The kit for a team in ``primary``/``secondary``: home (dark jerseys) or away (white), and for the
 * visitors, told apart from the home team's ``against`` jersey. */
export function kit(primary: string, secondary: string, home: boolean, against?: Kit): Kit {
  let jersey = home ? primary : WHITE
  if (!home && against && !apart(jersey, against.jersey, 160)) {
    // the home side's in white (or near it): the visitors wear their colours
    jersey = apart(primary, against.jersey, 160) ? primary : apart(secondary, against.jersey, 160) ? secondary : '#2b3140'
  }
  const onJersey = (c: string) => apart(c, jersey, 90)
  // the numbers: the team's colour on white, else white (or ink on a light jersey)
  const trim = jersey === WHITE ? (onJersey(primary) ? primary : secondary) : lightness(jersey) < 0.62 ? WHITE : OUTLINE
  // the helmet in the primary (the secondary when the primary is near white)
  const helmet = lightness(primary) > 0.86 && apart(secondary, WHITE) ? secondary : primary
  const stripe = apart(secondary, helmet, 70) ? secondary : apart(WHITE, helmet, 70) ? WHITE : OUTLINE
  // pants: the secondary when it stands apart from the jersey, else white, else the primary
  const pants = apart(secondary, jersey, 70) ? secondary : apart(WHITE, jersey, 70) ? WHITE : primary
  const socks = jersey === WHITE ? trim : jersey
  return {
    helmet,
    stripe,
    mask: MASK,
    jersey,
    trim,
    pants,
    socks,
  }
}

/** Skin tones, light to dark: [skin, its shade]. */
export const SKINS: [string, string][] = [
  ['#f2c8a0', '#d6a47c'],
  ['#dca47a', '#b98258'],
  ['#b9784d', '#935a36'],
  ['#8e5636', '#6c3f26'],
  ['#64391f', '#4a2915'],
]

/** A player's skin tone, the same every time for the same player (from his id). */
export function skinOf(id: number): number {
  let h = (id | 0) ^ 0x5bd1e995
  h = Math.imul(h ^ (h >>> 15), 0x2c1b3c6d)
  h = Math.imul(h ^ (h >>> 12), 0x297a2d39)
  h ^= h >>> 15
  // weighted toward the middle of the range, as rosters are
  const k = (h >>> 0) % 100
  return k < 14 ? 0 : k < 34 ? 1 : k < 58 ? 2 : k < 84 ? 3 : 4
}
