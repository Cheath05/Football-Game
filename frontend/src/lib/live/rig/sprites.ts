import type { Figure } from '../bodies'
import { skinOf, type Kit } from '../pixel/palette'
import { ramps } from './kit'
import { Raster, type Ramps } from './raster'
import { M, shapes, type Shape, type V3 } from './skeleton'

// The players as pictures (docs/LIVE.md, "Players"): each of the 22 has a cell in one small canvas,
// repainted from his body (bodies.ts, skeleton.ts, raster.ts) as he moves, then stamped onto the field
// by whichever camera is on.

export interface Look {
  size: number // pixels a yard, his size included
  cell: number // the cell's side, pixels
  footX: number // where his feet are in it
  footY: number
  pitch: number // the camera's height (radians)
  finish: 'pixel' | 'smooth'
  every: number // seconds between a man's pictures (0: every frame)
  turns: number // directions he's drawn in (0: any)
}

export interface Dress {
  kit: Kit
  skin: number
  number: number | null
}

const COLS = 6

/** A player's skin tone, from his team and number: the same every time. */
export function skinFor(jersey: number | null | undefined, i: number, home: boolean, homeKey: string): number {
  return skinOf((jersey ?? i + 100) * 7 + (home ? 1 : 2) + homeKey.length * 131)
}

export class PlayerSheet {
  private canvas: HTMLCanvasElement | null = null
  private g: CanvasRenderingContext2D | null = null
  private raster: Raster | null = null
  private look: Look | null = null
  private at = new Float64Array(22).fill(-1e9)
  private keys: string[] = new Array<string>(22).fill('')
  private dirs = new Float64Array(22).fill(NaN)
  private colors = new Map<string, Ramps>()

  /** Ready for ``look``: a new canvas when the size changes. */
  fit(look: Look): boolean {
    if (typeof document === 'undefined') return false
    if (this.look && this.look.cell === look.cell && this.look.size === look.size && this.look.finish === look.finish && this.g) {
      this.look = look
      return true
    }
    this.look = look
    this.canvas = document.createElement('canvas')
    this.canvas.width = COLS * look.cell
    this.canvas.height = Math.ceil(22 / COLS) * look.cell
    this.g = this.canvas.getContext('2d')
    this.raster = new Raster(look.cell, look.cell)
    this.at.fill(-1e9)
    return this.g !== null
  }

  private rampsOf(d: Dress): Ramps {
    const key = `${d.kit.jersey}|${d.kit.helmet}|${d.kit.pants}|${d.kit.trim}|${d.kit.stripe}|${d.skin}`
    let r = this.colors.get(key)
    if (!r) {
      if (this.colors.size > 40) this.colors.clear()
      r = ramps(d.kit, d.skin)
      this.colors.set(key, r)
    }
    return r
  }

  /** Paint player ``i`` as ``f`` has him, facing ``yaw`` on the screen's ground (0 right, π/2 toward
   * the camera), if his picture is due at ``clock`` (or ``now``, a jump in time). */
  paint(i: number, f: Figure, yaw: number, dress: Dress, clock: number, now = false) {
    const { look, raster, g } = this
    if (!look || !raster || !g) return
    const key = `${f.act}|${f.ball}|${dress.number}|${dress.skin}|${dress.kit.jersey}|${dress.kit.helmet}`
    const due = clock - this.at[i]
    if (!now && key === this.keys[i] && due >= 0 && due < look.every) return
    if (look.turns) {
      // one of a few directions, held till he's well into the next (so he doesn't flicker between)
      const step = (Math.PI * 2) / look.turns
      const from = this.dirs[i]
      let d = yaw - from
      d -= Math.round(d / (Math.PI * 2)) * Math.PI * 2
      if (!(Math.abs(d) < step * 0.62)) this.dirs[i] = Math.round(yaw / step) * step
      yaw = this.dirs[i]
    }
    raster.paint(shapes(f.pose, f.build, { yaw, pitch: look.pitch }, f.ball), look.size, look.footX, look.footY, this.rampsOf(dress), dress.number, look.finish)
    g.putImageData(raster.image(), (i % COLS) * look.cell, Math.floor(i / COLS) * look.cell)
    // a little apart, so they don't all change on the same frame
    this.at[i] = now || due > look.every * 3 ? clock - (look.every * (i % 4)) / 4 : clock
    this.keys[i] = key
  }

  /** Stamp player ``i`` with his feet at (x, y), ``scale`` target pixels per sheet pixel. */
  stamp(to: CanvasRenderingContext2D, i: number, x: number, y: number, scale = 1) {
    const { look, canvas } = this
    if (!look || !canvas) return
    const c = look.cell
    to.drawImage(canvas, (i % COLS) * c, Math.floor(i / COLS) * c, c, c, x - look.footX * scale, y - look.footY * scale, c * scale, c * scale)
  }
}

/** One figure painted once onto its own small canvas (the men by the bench). */
export function portrait(f: Figure, yaw: number, dress: Dress, look: Look): HTMLCanvasElement | null {
  if (typeof document === 'undefined') return null
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = look.cell
  const g = canvas.getContext('2d')
  if (!g) return null
  const raster = new Raster(look.cell, look.cell)
  raster.paint(shapes(f.pose, f.build, { yaw, pitch: look.pitch }, f.ball), look.size, look.footX, look.footY, ramps(dress.kit, dress.skin), dress.number, look.finish)
  g.putImageData(raster.image(), 0, 0)
  return canvas
}

/** The ball in the air or on the ground: pointing along ``d`` (screen x, y down, z toward the
 * camera; unit), its laces ``roll`` (radians) round. ``long``: half its length in yards. */
export function ballShapes(d: V3, roll: number, long: number): Shape[] {
  const fat = long * 0.62
  const at = (k: number): V3 => [d[0] * k * long, d[1] * k * long, d[2] * k * long]
  const cap = (a: number, b: number, ra: number, rb: number, mat: number): Shape => ({ kind: 0, a: at(a), b: at(b), ra, rb, mat, end: 0, cut: 1, part: 1 })
  // the laces' side, square to its length
  const n = Math.hypot(d[0], d[1]) || 1
  const side: V3 = [-d[1] / n, d[0] / n, 0]
  const c = Math.cos(roll)
  const s = Math.sin(roll)
  const lace: V3 = [side[0] * s * fat * 0.7, side[1] * s * fat * 0.7, c * fat * 0.7]
  const la = at(-0.26)
  const lb = at(0.26)
  const out = [cap(-0.82, -0.05, fat * 0.24, fat, M.ball), cap(-0.05, 0.05, fat, fat, M.ball), cap(0.05, 0.82, fat, fat * 0.24, M.ball), cap(-0.6, -0.5, fat * 0.62, fat * 0.72, M.lace), cap(0.5, 0.6, fat * 0.72, fat * 0.62, M.lace)]
  if (c > -0.2) out.push({ kind: 0, a: [la[0] + lace[0], la[1] + lace[1], la[2] + lace[2]], b: [lb[0] + lace[0], lb[1] + lace[1], lb[2] + lace[2]], ra: fat * 0.36, rb: fat * 0.36, mat: M.lace, end: 0, cut: 1, part: 1 })
  return out
}
