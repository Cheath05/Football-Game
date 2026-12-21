import { recolor, slotColors, type Kit } from './palette'

// The side view's players (docs/LIVE.md, "Side view"): hand-drawn pixel sprites, written here as
// letters (palette.ts's slots: o outline, H helmet, J jersey, P pants, K skin…), facing right. A
// frame is built from parts (a helmet, a torso, arms and legs in a few poses) laid over each other,
// or drawn whole (the stance, lying on the ground, the dive). The far arm and leg are drawn in the
// shade colours. Each team's frames are recoloured into its kit once, per skin tone and facing,
// and cached as small canvases, so drawing 22 players is 22 image draws.

/** A frame's cell: every frame is drawn into one of these, its feet at the anchor. */
export const CELL_W = 32
export const CELL_H = 28
export const ANCHOR_X = 16 // the column between the feet
export const ANCHOR_Y = 27 // the row the feet stand on (the lowest drawn row)

type Rows = readonly string[]

// --- Parts (facing right; fills only: the silhouette's outline is added after) ------------------

const HEAD: Rows = [
  '.ssss..',
  'HHHHHH.',
  'HHHHHmm',
  'HhHHKmK',
  'HHHHmmm',
  '.HHHHm.',
]

const TORSO: Rows = [
  '.JJJJJ.',
  'JJJJJJJ',
  'jJtJJJJ',
  'jJJJJJ.',
  'jJJJJJ.',
  '.PPPPP.',
]

// leaning forward (running, blocking)
const TORSO_LEAN: Rows = [
  '..JJJJJ.',
  '.JJJJJJJ',
  'jJtJJJJJ',
  'jJJJJJJ.',
  'jJJJJJ..',
  '.PPPPP..',
]

const ARM_HANG: Rows = ['oJJ', 'oJJ', 'oKK', 'oKK', '.KK']
const ARM_FWD: Rows = ['oJJ..', 'oJJK.', '.oKKK', '...KK']
const ARM_BACK: Rows = ['.JJo', 'JJo.', 'KKo.', 'KK..']
const ARM_OUT: Rows = ['JJKKKK', 'JJKKKK']
const ARM_UP: Rows = ['KK', 'KK', 'KK', 'KK', 'JJ', 'JJ', 'JJ']
const ARM_REACH: Rows = ['....KK', '...KKK', '..KK..', '.JJ...', 'JJ....']
const ARM_CARRY: Rows = ['oJJ...', 'oJJKK.', 'LLlLK.', '.LLL..']
const ARM_THROW_BACK: Rows = ['LLl..', 'KK...', '.KK..', '..KJJ', '...JJ']
const ARM_THROW_FWD: Rows = ['....KK', '...KK.', '..KK..', '.JJ...', 'JJ....']
const ARM_BENT: Rows = ['oJJ..', 'oJJKK', '...KK']

const LEG_STAND: Rows = ['PPP.', 'PPP.', 'PPP.', '.ww.', '.ww.', '.ww.', '.bbb']
const LEG_FWD: Rows = ['PPP....', '.PPP...', '..PPP..', '...ww..', '...ww..', '...ww..', '...bbbb']
const LEG_BACK: Rows = ['..PPP', '.PPP.', 'PPw..', 'ww...', 'ww...', 'w....', 'bbb..']
const LEG_UP: Rows = ['PPPPP', 'PPPPP', '...ww', '...ww', '..bbb']
const LEG_UNDER: Rows = ['PPP.', 'PPP.', '.PPP', '.ww.', '.ww.', '.ww.', '.bbb']
const LEG_KICK_BACK: Rows = ['...PPP', '..PPP.', 'wwPP..', 'bww...', 'bb....']
const LEG_KICK_THRU: Rows = ['PPP.....', 'PPPPPww.', '...PPwwb', '......bb']

// --- Whole frames (facing right; fills only; the last row stands on the ground) ------------------

const STANCE: Rows = [
  '.......ssss..',
  '......HHHHHH.',
  '..JJJ.HHHHHmm',
  '.JJJJJHhHHKmK',
  'jJJtJJJHHHmmm',
  'jJJJJJJKKHHm.',
  'PPPPPJJ.KK...',
  'PPPPPp..KK...',
  'PPP.PPP.KK...',
  'ww...ww.KK...',
  'ww...ww.KKK..',
  'ww...ww......',
  'bbb..bbbb....',
]

const LIE_FRONT: Rows = [
  '........JJJJJJ..ssss..',
  'bwwwPPPPJJJtJJJHHHHHH.',
  'bwwwPPPPJJJJJJJHhHHmmm',
  '.bb..PPP.KKKK..HHHHmm.',
]

const LIE_BACK: Rows = [
  '..............KKK.....',
  'bb...PPPPJJJJJJJ.HHHm.',
  'bwwwwPPPPJJJtJJJHHHHmm',
  '.wwwwPPPPJJJJJJJHhHHH.',
]

const DIVE: Rows = [
  '..........JJJJ..ssss....',
  'bwwPPPPJJJJJtJJHHHHHH...',
  'bwwPPPPJJJJJJJJHhHHKmm..',
  '.w..PPP.JJJJJJ.KKKKKKKKK',
]

const FALL: Rows = [
  '.......ssss.',
  '......HHHHHH',
  '......HHHHHm',
  '......HhHHKm',
  '..JJJJJHHHmm',
  '.JJJJJJJHHm.',
  'jJJtJJJJKK..',
  'jJJJJJJ.KKK.',
  '.PPPPPPP.KK.',
  'PPPPPPPP....',
  'PPPp..www...',
  'PPP...www...',
  'wwwbb.bbbb..',
]

const KNEEL: Rows = [
  '..ssss.......',
  '.HHHHHH......',
  '.HHHHHmm.....',
  '.HhHHKmK.....',
  '.HHHHmmm.....',
  '..HHHHm......',
  '.JJJJJJ......',
  'JJJJJJJ......',
  'jJtJJJJKKKKK.',
  'jJJJJJJKKKKK.',
  '.PPPPPP......',
  'PPPPPPPPP....',
  'PPPp.PPPP....',
  'PPP..wwPP....',
  'wwwbbbww.....',
]

// --- Frames -----------------------------------------------------------------------------------

/** A layer: a part placed with its top-left at (x, y) from the anchor; ``far`` in the shade colours. */
type Layer = readonly [Rows, number, number, boolean?]

/** Frames by name, in the order of their ids. */
export const FRAME_NAMES = [
  'stand',
  'stand2',
  'stance',
  'run0',
  'run1',
  'run2',
  'run3',
  'carry0',
  'carry1',
  'carry2',
  'carry3',
  'carryStand',
  'back0',
  'back1',
  'block0',
  'block1',
  'throwBack',
  'throwRelease',
  'catch',
  'dive',
  'fall',
  'lieFront',
  'lieBack',
  'kickBack',
  'kickThrough',
  'handsOut',
  'kneel',
  'cheer0',
  'cheer1',
] as const
export type FrameName = (typeof FRAME_NAMES)[number]
export const FRAME: Record<FrameName, number> = Object.fromEntries(FRAME_NAMES.map((n, i) => [n, i])) as Record<FrameName, number>

/** A standing body over the given legs and arms. ``lift``: how many rows the body rises (a stride
 * in the air), ``lean``: the torso tipped forward. */
function body(legs: [Rows, number, Rows, number], arms: [Rows, number, number, Rows, number, number], lift = 0, lean = false): Layer[] {
  const [farLeg, farX, nearLeg, nearX] = legs
  const [farArm, fax, fay, nearArm, nax, nay] = arms
  const ground = -1 // the shoes' row
  const hip = ground - 6 - lift // the top of a standing leg
  const torsoY = hip - 5 // its pants row sits on the hip
  const headX = lean ? -2 : -3
  const legY = (leg: Rows) => hip + (7 - leg.length) - (leg === LEG_UP ? 2 : 0)
  return [
    [farArm, fax, torsoY + fay, true],
    [farLeg, farX, legY(farLeg), true],
    [lean ? TORSO_LEAN : TORSO, -4, torsoY],
    [nearLeg, nearX, legY(nearLeg)],
    [HEAD, headX, torsoY - 6],
    [nearArm, nax, torsoY + nay],
  ]
}

function whole(rows: Rows, dx = 0, dy = 0): Layer[] {
  return [[rows, -Math.floor(rows[0].length / 2) + dx, -rows.length + dy]]
}

const LAYERS: Record<FrameName, Layer[]> = {
  stand: body([LEG_STAND, -2, LEG_STAND, -1], [ARM_HANG, 1, 1, ARM_HANG, -1, 1]),
  stand2: body([LEG_STAND, -2, LEG_STAND, -1], [ARM_HANG, 1, 1, ARM_BENT, -1, 1]),
  stance: whole(STANCE),
  run0: body([LEG_BACK, -5, LEG_FWD, -1], [ARM_FWD, 0, 1, ARM_BACK, -3, 1], 0, true),
  run1: body([LEG_UP, -1, LEG_UNDER, -2], [ARM_HANG, 0, 1, ARM_HANG, -1, 1], 1, true),
  run2: body([LEG_FWD, -1, LEG_BACK, -5], [ARM_BACK, -3, 1, ARM_FWD, 0, 1], 0, true),
  run3: body([LEG_UNDER, -2, LEG_UP, -1], [ARM_HANG, 0, 1, ARM_HANG, -1, 1], 1, true),
  carry0: body([LEG_BACK, -5, LEG_FWD, -1], [ARM_FWD, 0, 1, ARM_CARRY, -1, 1], 0, true),
  carry1: body([LEG_UP, -1, LEG_UNDER, -2], [ARM_HANG, 0, 1, ARM_CARRY, -1, 1], 1, true),
  carry2: body([LEG_FWD, -1, LEG_BACK, -5], [ARM_BACK, -3, 1, ARM_CARRY, -1, 1], 0, true),
  carry3: body([LEG_UNDER, -2, LEG_UP, -1], [ARM_HANG, 0, 1, ARM_CARRY, -1, 1], 1, true),
  carryStand: body([LEG_STAND, -2, LEG_STAND, -1], [ARM_HANG, 1, 1, ARM_CARRY, -1, 1]),
  back0: body([LEG_BACK, -4, LEG_UNDER, -1], [ARM_BENT, 0, 1, ARM_BENT, -1, 2]),
  back1: body([LEG_UNDER, -1, LEG_BACK, -4], [ARM_BENT, 0, 2, ARM_BENT, -1, 1]),
  block0: body([LEG_BACK, -5, LEG_FWD, 0], [ARM_OUT, 1, 1, ARM_OUT, 0, 2], 0, true),
  block1: body([LEG_BACK, -4, LEG_FWD, 1], [ARM_OUT, 1, 2, ARM_OUT, 0, 1], 0, true),
  throwBack: body([LEG_BACK, -4, LEG_FWD, 0], [ARM_FWD, 1, 1, ARM_THROW_BACK, -5, -4]),
  throwRelease: body([LEG_BACK, -5, LEG_FWD, 0], [ARM_BACK, -3, 1, ARM_THROW_FWD, -1, -4], 0, true),
  catch: body([LEG_STAND, -3, LEG_FWD, -1], [ARM_REACH, 0, -5, ARM_REACH, -1, -4]),
  dive: whole(DIVE, 0, -3),
  fall: whole(FALL),
  lieFront: whole(LIE_FRONT),
  lieBack: whole(LIE_BACK),
  kickBack: body([LEG_STAND, -1, LEG_KICK_BACK, -6], [ARM_FWD, 1, 1, ARM_BACK, -3, 1]),
  kickThrough: body([LEG_STAND, -3, LEG_KICK_THRU, -2], [ARM_BACK, -4, 1, ARM_FWD, 0, 1], 0, true),
  handsOut: body([LEG_STAND, -2, LEG_STAND, -1], [ARM_OUT, 1, 1, ARM_OUT, 0, 2]),
  kneel: whole(KNEEL, 2),
  cheer0: body([LEG_STAND, -3, LEG_STAND, 0], [ARM_UP, -3, -7, ARM_UP, 2, -7], 2),
  cheer1: body([LEG_STAND, -2, LEG_STAND, -1], [ARM_UP, -3, -6, ARM_UP, 2, -6]),
}

const SHADE: Record<string, string> = { J: 'j', P: 'p', K: 'k', w: 'v', H: 'h', t: 'j' }

/** A frame as letters, facing right: CELL_H rows of CELL_W. The parts are laid over each other,
 * then the silhouette gets a one-pixel outline (with a lighter touch along the top, where the
 * light falls). */
export function compose(name: FrameName): string[] {
  const grid: string[][] = Array.from({ length: CELL_H }, () => new Array<string>(CELL_W).fill('.'))
  for (const [rows, x, y, far] of LAYERS[name]) {
    for (let r = 0; r < rows.length; r++) {
      for (let c = 0; c < rows[r].length; c++) {
        const ch = rows[r][c]
        if (ch === '.') continue
        const gx = ANCHOR_X + x + c
        const gy = ANCHOR_Y + y + r
        if (gx < 0 || gy < 0 || gx >= CELL_W || gy >= CELL_H) continue
        grid[gy][gx] = far ? (SHADE[ch] ?? ch) : ch
      }
    }
  }
  return outline(grid.map((row) => row.join('')))
}

/** A one-pixel outline round everything drawn: each clear pixel beside a drawn one. */
export function outline(rows: readonly string[]): string[] {
  const h = rows.length
  const w = h ? rows[0].length : 0
  const filled = (x: number, y: number) => x >= 0 && y >= 0 && x < w && y < h && rows[y][x] !== '.' && rows[y][x] !== 'o'
  return rows.map((row, y) =>
    row
      .split('')
      .map((ch, x) => (ch === '.' && (filled(x - 1, y) || filled(x + 1, y) || filled(x, y - 1) || filled(x, y + 1)) ? 'o' : ch))
      .join(''),
  )
}

/** Letters mirrored, to face left. */
export function mirror(rows: readonly string[]): string[] {
  return rows.map((r) => r.split('').reverse().join(''))
}

const composed: string[][] = FRAME_NAMES.map((n) => compose(n))
const mirrored: string[][] = composed.map(mirror)

/** The frames' letters, facing right (``flip``: left). */
export function letters(frame: number, flip: boolean): string[] {
  return (flip ? mirrored : composed)[frame]
}

/** A team's sprites: each frame recoloured into its kit, per skin tone and facing, drawn once
 * when first asked for and kept. */
export class SpriteBank {
  private cache: (HTMLCanvasElement | null)[] = []
  private colors: string[][]
  readonly kit: Kit

  constructor(kit: Kit) {
    this.kit = kit
    this.colors = [0, 1, 2, 3, 4].map((s) => slotColors(kit, s))
  }

  get(frame: number, skin: number, flip: boolean): HTMLCanvasElement | null {
    const key = (frame * 5 + skin) * 2 + (flip ? 1 : 0)
    const hit = this.cache[key]
    if (hit !== undefined) return hit
    const canvas = paint(letters(frame, flip), this.colors[skin])
    this.cache[key] = canvas
    return canvas
  }
}

/** Letters painted onto a small canvas in ``colors``. */
export function paint(rows: readonly string[], colors: readonly string[]): HTMLCanvasElement | null {
  if (typeof document === 'undefined') return null
  const h = rows.length
  const w = h ? rows[0].length : 0
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const g = canvas.getContext('2d')
  if (!g) return null
  const image = g.createImageData(w, h)
  image.data.set(recolor(rows, colors))
  g.putImageData(image, 0, 0)
  return canvas
}
