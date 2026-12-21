// The side view's lettering (docs/LIVE.md, "Side view"): a small bold pixel font of our own, 5×7,
// for the yard numbers, the end zones, the stadium and the big-moment pops. Glyphs are rows of '#'.

const GLYPHS: Record<string, string[]> = {
  A: ['.###.', '##.##', '##.##', '#####', '##.##', '##.##', '##.##'],
  B: ['####.', '##.##', '##.##', '####.', '##.##', '##.##', '####.'],
  C: ['.###.', '##.##', '##...', '##...', '##...', '##.##', '.###.'],
  D: ['####.', '##.##', '##.##', '##.##', '##.##', '##.##', '####.'],
  E: ['#####', '##...', '##...', '####.', '##...', '##...', '#####'],
  F: ['#####', '##...', '##...', '####.', '##...', '##...', '##...'],
  G: ['.###.', '##.##', '##...', '##.##', '##.##', '##.##', '.####'],
  H: ['##.##', '##.##', '##.##', '#####', '##.##', '##.##', '##.##'],
  I: ['####', '.##.', '.##.', '.##.', '.##.', '.##.', '####'],
  J: ['..###', '...##', '...##', '...##', '##.##', '##.##', '.###.'],
  K: ['##.##', '##.##', '####.', '###..', '####.', '##.##', '##.##'],
  L: ['##...', '##...', '##...', '##...', '##...', '##...', '#####'],
  M: ['##...##', '###.###', '#######', '##.#.##', '##...##', '##...##', '##...##'],
  N: ['##..##', '###.##', '######', '##.###', '##..##', '##..##', '##..##'],
  O: ['.####.', '##..##', '##..##', '##..##', '##..##', '##..##', '.####.'],
  P: ['####.', '##.##', '##.##', '####.', '##...', '##...', '##...'],
  Q: ['.###.', '##.##', '##.##', '##.##', '##.##', '####.', '.##.#'],
  R: ['####.', '##.##', '##.##', '####.', '####.', '##.##', '##.##'],
  S: ['.####', '##...', '##...', '.###.', '...##', '...##', '####.'],
  T: ['######', '..##..', '..##..', '..##..', '..##..', '..##..', '..##..'],
  U: ['##.##', '##.##', '##.##', '##.##', '##.##', '##.##', '.###.'],
  V: ['##.##', '##.##', '##.##', '##.##', '##.##', '.###.', '..#..'],
  W: ['##...##', '##...##', '##...##', '##.#.##', '#######', '###.###', '##...##'],
  X: ['##.##', '##.##', '.###.', '..#..', '.###.', '##.##', '##.##'],
  Y: ['##..##', '##..##', '.####.', '..##..', '..##..', '..##..', '..##..'],
  Z: ['#####', '...##', '..##.', '.##..', '##...', '##...', '#####'],
  '0': ['.###.', '##.##', '##.##', '##.##', '##.##', '##.##', '.###.'],
  '1': ['.##', '###', '.##', '.##', '.##', '.##', '.##'],
  '2': ['.###.', '##.##', '...##', '..##.', '.##..', '##...', '#####'],
  '3': ['####.', '...##', '...##', '.###.', '...##', '...##', '####.'],
  '4': ['##.##', '##.##', '##.##', '#####', '...##', '...##', '...##'],
  '5': ['#####', '##...', '####.', '...##', '...##', '##.##', '.###.'],
  '6': ['.###.', '##...', '####.', '##.##', '##.##', '##.##', '.###.'],
  '7': ['#####', '...##', '..##.', '..##.', '.##..', '.##..', '.##..'],
  '8': ['.###.', '##.##', '##.##', '.###.', '##.##', '##.##', '.###.'],
  '9': ['.###.', '##.##', '##.##', '.####', '...##', '...##', '.###.'],
  ' ': ['...', '...', '...', '...', '...', '...', '...'],
  '!': ['##', '##', '##', '##', '##', '..', '##'],
  '?': ['.###.', '##.##', '...##', '..##.', '.##..', '.....', '.##..'],
  '.': ['..', '..', '..', '..', '..', '..', '##'],
  ',': ['..', '..', '..', '..', '..', '##', '.#'],
  '’': ['##', '##', '.#', '..', '..', '..', '..'],
  "'": ['##', '##', '.#', '..', '..', '..', '..'],
  '-': ['....', '....', '....', '####', '....', '....', '....'],
  ':': ['..', '##', '##', '..', '##', '##', '..'],
  '&': ['.##..', '##.#.', '.##..', '###.#', '##.##', '##.#.', '.##.#'],
  '#': ['.#.#.', '#####', '.#.#.', '.#.#.', '#####', '.#.#.', '.....'],
  '/': ['...##', '...##', '..##.', '.##..', '##...', '##...', '##...'],
}

export const GLYPH_H = 7

/** A character's glyph (unknown characters are blank). */
export function glyph(ch: string): string[] {
  return GLYPHS[ch.toUpperCase()] ?? GLYPHS[' ']
}

/** How wide ``text`` is at scale 1 (glyphs one pixel apart). */
export function textWidth(text: string, spacing = 1): number {
  let w = 0
  for (const ch of text) w += glyph(ch)[0].length + spacing
  return Math.max(0, w - spacing)
}

export interface TextStyle {
  sx?: number // pixels per glyph pixel across
  sy?: number // and down
  spacing?: number // glyph pixels between letters
  turn?: 0 | 1 | 2 | 3 // quarter turns clockwise
}

/** ``text`` drawn pixel by pixel with its top-left (before turning) at (x, y), in the current fill
 * style. Turned, it runs down (1), upside down (2) or up (3) from (x, y). */
export function drawText(g: CanvasRenderingContext2D, text: string, x: number, y: number, style: TextStyle = {}) {
  const { sx = 1, sy = 1, spacing = 1, turn = 0 } = style
  const width = textWidth(text, spacing)
  let cx = 0
  for (const ch of text) {
    const rows = glyph(ch)
    for (let r = 0; r < rows.length; r++) {
      const row = rows[r]
      for (let c = 0; c < row.length; c++) {
        if (row[c] !== '#') continue
        const px = cx + c // along the text
        const py = r // down the text
        let dx: number
        let dy: number
        let w: number
        let h: number
        if (turn === 0) [dx, dy, w, h] = [px * sx, py * sy, sx, sy]
        else if (turn === 2) [dx, dy, w, h] = [(width - 1 - px) * sx, (GLYPH_H - 1 - py) * sy, sx, sy]
        else if (turn === 1) [dx, dy, w, h] = [(GLYPH_H - 1 - py) * sx, px * sy, sx, sy]
        else [dx, dy, w, h] = [py * sx, (width - 1 - px) * sy, sx, sy]
        g.fillRect(x + dx, y + dy, w, h)
      }
    }
    cx += row0(rows) + spacing
  }
}

function row0(rows: string[]): number {
  return rows[0].length
}

/** ``text`` with a one-pixel outline: the outline colour drawn offset all round, the fill on top. */
export function drawOutlined(g: CanvasRenderingContext2D, text: string, x: number, y: number, fill: string, edge: string, style: TextStyle = {}) {
  const sx = style.sx ?? 1
  const sy = style.sy ?? 1
  g.fillStyle = edge
  for (const [ox, oy] of [[-1, 0], [1, 0], [0, -1], [0, 1], [-1, -1], [1, -1], [-1, 1], [1, 1], [0, 2], [1, 2], [-1, 2]] as const) {
    drawText(g, text, x + ox * Math.max(1, Math.round(sx / 2)), y + oy * Math.max(1, Math.round(sy / 2)), style)
  }
  g.fillStyle = fill
  drawText(g, text, x, y, style)
}
