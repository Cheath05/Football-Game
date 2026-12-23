import { M, MATERIALS, type Capsule, type Ellipsoid, type Shape } from './skeleton'

// The painter: a player's shapes (skeleton.ts) into a small square of pixels, lit from up and to the
// left, with depth, so an arm passes in front of the chest and the far leg behind the near one. Two
// finishes: 'pixel' (the side view's art: four flat tones a colour, a dark outline, whole pixels) and
// 'smooth' (the coach's view: soft light and a thin dark edge). No canvas here: it writes RGBA.

export type Ramp = readonly [number, number, number, number] // dark, shade, base, light (0xRRGGBB)
export type Ramps = readonly Ramp[] // by material

const LIGHT = [-0.42, -0.66, 0.62] // up and to the left, toward the camera
const EDGE = 0x12141a

/** 3×5 numbers for the side view; the coach's view uses the same shapes, bigger. */
const DIGITS = ['111101101101111', '010110010010111', '111001111100111', '111001111001111', '101101111001001', '111100111001111', '111100111101111', '111001001010010', '111101111101111', '111101111001111']

export function digit(n: number, col: number, row: number): boolean {
  return DIGITS[n]?.[row * 3 + col] === '1'
}

export class Raster {
  readonly w: number
  readonly h: number
  readonly rgba: Uint8ClampedArray<ArrayBuffer>
  private depth: Float32Array
  private mat: Uint8Array
  private part: Uint8Array
  private light: Float32Array
  private data: ImageData | null = null

  constructor(w: number, h: number) {
    this.w = w
    this.h = h
    this.rgba = new Uint8ClampedArray(w * h * 4)
    this.depth = new Float32Array(w * h)
    this.mat = new Uint8Array(w * h)
    this.part = new Uint8Array(w * h)
    this.light = new Float32Array(w * h)
  }

  /** The picture painted, for a canvas. */
  image(): ImageData {
    this.data ??= new ImageData(this.rgba, this.w, this.h)
    return this.data
  }

  /** Paint ``shapes``: ``ppy`` pixels a yard, the feet at (ox, oy). ``number``: the jersey's, on the
   * chest and the back. */
  paint(shapes: readonly Shape[], ppy: number, ox: number, oy: number, ramps: Ramps, number: number | null, finish: 'pixel' | 'smooth') {
    this.depth.fill(-1e9)
    this.mat.fill(0)
    for (const s of shapes) {
      if (s.kind === 0) this.capsule(s, ppy, ox, oy, finish === 'pixel' ? 0.62 : 0.5)
      else this.ellipsoid(s, ppy, ox, oy, number, finish)
    }
    if (finish === 'pixel') {
      if (number !== null) this.stamp(shapes, ppy, ox, oy, number)
      this.flat(ramps)
    } else this.soft(ramps)
  }

  private capsule(c: Capsule, ppy: number, ox: number, oy: number, least: number) {
    const ax = c.a[0] * ppy + ox
    const ay = c.a[1] * ppy + oy
    const az = c.a[2] * ppy
    const bx = c.b[0] * ppy + ox
    const by = c.b[1] * ppy + oy
    const bz = c.b[2] * ppy
    const ra = Math.max(least, c.ra * ppy)
    const rb = Math.max(least, c.rb * ppy)
    const r = Math.max(ra, rb)
    const x0 = Math.max(0, Math.floor(Math.min(ax, bx) - r))
    const x1 = Math.min(this.w - 1, Math.ceil(Math.max(ax, bx) + r))
    const y0 = Math.max(0, Math.floor(Math.min(ay, by) - r))
    const y1 = Math.min(this.h - 1, Math.ceil(Math.max(ay, by) + r))
    const dx = bx - ax
    const dy = by - ay
    const dz = bz - az
    const len2 = dx * dx + dy * dy
    // looking nearly down its length, the near end is what shows
    const full = len2 + dz * dz
    const tilt = full > 1e-6 ? Math.sqrt(len2 / full) : 0
    for (let y = y0; y <= y1; y++) {
      for (let x = x0; x <= x1; x++) {
        const px = x + 0.5 - ax
        const py = y + 0.5 - ay
        let t = len2 > 1e-6 ? (px * dx + py * dy) / len2 : dz > 0 ? 1 : 0
        t = t < 0 ? 0 : t > 1 ? 1 : t
        const qx = px - dx * t
        const qy = py - dy * t
        const rad = ra + (rb - ra) * t
        const d2 = qx * qx + qy * qy
        if (d2 > rad * rad) continue
        const up = Math.sqrt(rad * rad - d2)
        const z = az + dz * t + up
        const i = y * this.w + x
        if (z <= this.depth[i]) continue
        this.depth[i] = z
        // the surface leans with the limb
        let nx = qx / rad
        let ny = qy / rad
        let nz = up / rad
        if (tilt > 0.05 && len2 > 1e-6 && t > 0 && t < 1) {
          const l = Math.sqrt(len2)
          const k = (nz * dz) / Math.sqrt(full)
          nx -= (dx / l) * k
          ny -= (dy / l) * k
          nz *= tilt
          const n = Math.hypot(nx, ny, nz) || 1
          nx /= n
          ny /= n
          nz /= n
        }
        this.light[i] = nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2]
        this.mat[i] = c.end && t >= c.cut ? c.end : c.mat
        this.part[i] = c.part
      }
    }
  }

  private ellipsoid(e: Ellipsoid, ppy: number, ox: number, oy: number, number: number | null, finish: 'pixel' | 'smooth') {
    const cx = e.c[0] * ppy + ox
    const cy = e.c[1] * ppy + oy
    const cz = e.c[2] * ppy
    const a = [e.rf * ppy, e.rr * ppy, e.ru * ppy]
    const ax = [e.f, e.r, e.u]
    // how far it reaches either way on the screen
    const wx = Math.hypot(ax[0][0] * a[0], ax[1][0] * a[1], ax[2][0] * a[2])
    const wy = Math.hypot(ax[0][1] * a[0], ax[1][1] * a[1], ax[2][1] * a[2])
    const x0 = Math.max(0, Math.floor(cx - wx))
    const x1 = Math.min(this.w - 1, Math.ceil(cx + wx))
    const y0 = Math.max(0, Math.floor(cy - wy))
    const y1 = Math.min(this.h - 1, Math.ceil(cy + wy))
    const d = [ax[0][2] / a[0], ax[1][2] / a[1], ax[2][2] / a[2]]
    const A = d[0] * d[0] + d[1] * d[1] + d[2] * d[2]
    for (let y = y0; y <= y1; y++) {
      for (let x = x0; x <= x1; x++) {
        const px = x + 0.5 - cx
        const py = y + 0.5 - cy
        const q0 = (px * ax[0][0] + py * ax[0][1]) / a[0]
        const q1 = (px * ax[1][0] + py * ax[1][1]) / a[1]
        const q2 = (px * ax[2][0] + py * ax[2][1]) / a[2]
        const B = q0 * d[0] + q1 * d[1] + q2 * d[2]
        const C = q0 * q0 + q1 * q1 + q2 * q2 - 1
        const D = B * B - A * C
        if (D < 0) continue
        const z = (-B + Math.sqrt(D)) / A
        const i = y * this.w + x
        if (cz + z <= this.depth[i]) continue
        // where on it: forward, right and up, each -1 to 1
        const sf = q0 + z * d[0]
        const sr = q1 + z * d[1]
        const su = q2 + z * d[2]
        let mat = e.mat
        if (e.skin === 'helmet') {
          if (sf > 0.5 && su < 0.28 && su > -0.92 && Math.abs(sr) < 0.78) mat = su > -0.02 && sf > 0.6 ? M.visor : M.skin
          else if (Math.abs(sr) < 0.2 && su > -0.35) mat = M.stripe
        } else if (e.skin === 'hips') {
          if (Math.abs(sr) > 0.9) mat = M.seam
        } else if (e.skin === 'chest' && number !== null && finish === 'smooth' && Math.abs(sf) > 0.25) {
          if (onNumber(number, sf > 0 ? -sr : sr, su)) mat = M.number
        }
        this.depth[i] = cz + z
        this.mat[i] = mat
        this.part[i] = e.part
        const nx = (sf / a[0]) * ax[0][0] + (sr / a[1]) * ax[1][0] + (su / a[2]) * ax[2][0]
        const ny = (sf / a[0]) * ax[0][1] + (sr / a[1]) * ax[1][1] + (su / a[2]) * ax[2][1]
        const nz = (sf / a[0]) * ax[0][2] + (sr / a[1]) * ax[1][2] + (su / a[2]) * ax[2][2]
        const n = Math.hypot(nx, ny, nz) || 1
        this.light[i] = (nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2]) / n
      }
    }
  }

  /** The side view's number: crisp 3×5 digits over the jersey where it faces us (an arm in front
   * still covers them). */
  private stamp(shapes: readonly Shape[], ppy: number, ox: number, oy: number, number: number) {
    const chest = shapes.find((s): s is Ellipsoid => s.kind === 1 && s.skin === 'chest')
    if (!chest || Math.abs(chest.f[2]) < 0.5 || chest.u[1] > -0.6) return
    const text = String(Math.abs(number) % 100)
    const w = text.length * 4 - 1
    // the front or the back, whichever we see
    const k = (chest.f[2] > 0 ? 0.6 : -0.6) * chest.rf
    const x = Math.round((chest.c[0] + chest.f[0] * k) * ppy + ox - w / 2)
    const y = Math.round((chest.c[1] + chest.f[1] * k) * ppy + oy - 2.5)
    for (let n = 0; n < text.length; n++) {
      for (let r = 0; r < 5; r++) {
        for (let c = 0; c < 3; c++) {
          if (!digit(text.charCodeAt(n) - 48, c, r)) continue
          const i = (y + r) * this.w + x + n * 4 + c
          if (this.mat[i] === M.jersey) {
            this.mat[i] = M.number
            this.light[i] = Math.max(this.light[i], 0.3)
          }
        }
      }
    }
  }

  /** Four flat tones, an outline round the figure, and a darker line where one part passes in front
   * of another. */
  private flat(ramps: Ramps) {
    const { w, h, mat, depth, part, light, rgba } = this
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = y * w + x
        const o = i * 4
        const m = mat[i]
        if (m === 0) {
          const near = (x > 0 && mat[i - 1]) || (x < w - 1 && mat[i + 1]) || (y > 0 && mat[i - w]) || (y < h - 1 && mat[i + w])
          if (near) {
            put(rgba, o, EDGE, 255)
          } else rgba[o + 3] = 0
          continue
        }
        const l = light[i]
        let tone = l > 0.74 ? 3 : l > 0.2 ? 2 : l > -0.3 ? 1 : 0
        // behind a nearer part: its edge falls in shadow
        const z = depth[i] + 2.2
        const behind = (n: number) => mat[n] !== 0 && part[n] !== part[i] && depth[n] > z
        if (m !== M.number && ((x > 0 && behind(i - 1)) || (x < w - 1 && behind(i + 1)) || (y > 0 && behind(i - w)) || (y < h - 1 && behind(i + w)))) tone = 0
        put(rgba, o, ramps[m][tone], 255)
      }
    }
  }

  /** Soft light between the tones, a rim of light on top, and a thin dark edge. */
  private soft(ramps: Ramps) {
    const { w, h, mat, depth, part, light, rgba } = this
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = y * w + x
        const o = i * 4
        const m = mat[i]
        if (m === 0) {
          let n = 0
          if (x > 0 && mat[i - 1]) n++
          if (x < w - 1 && mat[i + 1]) n++
          if (y > 0 && mat[i - w]) n++
          if (y < h - 1 && mat[i + w]) n++
          let far = 0
          if (!n) {
            if ((x > 1 && mat[i - 2]) || (x < w - 2 && mat[i + 2]) || (y > 1 && mat[i - 2 * w]) || (y < h - 2 && mat[i + 2 * w])) far = 1
            if ((x > 0 && y > 0 && mat[i - w - 1]) || (x < w - 1 && y > 0 && mat[i - w + 1]) || (x > 0 && y < h - 1 && mat[i + w - 1]) || (x < w - 1 && y < h - 1 && mat[i + w + 1])) far = 2
          }
          const a = n ? 235 : far === 2 ? 190 : far === 1 ? 90 : 0
          if (a) put(rgba, o, EDGE, a)
          else rgba[o + 3] = 0
          continue
        }
        const ramp = ramps[m]
        // the four tones, joined up
        const l = Math.max(0, Math.min(2.999, (light[i] + 0.55) * 1.95))
        const k = Math.floor(l)
        const f = l - k
        let c = blendColor(ramp[k], ramp[k + 1], f)
        const z = depth[i] + 3
        const behind = (n: number) => mat[n] !== 0 && part[n] !== part[i] && depth[n] > z
        if ((x > 0 && behind(i - 1)) || (x < w - 1 && behind(i + 1)) || (y > 0 && behind(i - w)) || (y < h - 1 && behind(i + w))) c = blendColor(c, EDGE, 0.55)
        put(rgba, o, c, 255)
      }
    }
  }
}

function put(rgba: Uint8ClampedArray, o: number, c: number, a: number) {
  rgba[o] = c >> 16
  rgba[o + 1] = (c >> 8) & 255
  rgba[o + 2] = c & 255
  rgba[o + 3] = a
}

function blendColor(a: number, b: number, k: number): number {
  const r = (a >> 16) + ((b >> 16) - (a >> 16)) * k
  const g = ((a >> 8) & 255) + (((b >> 8) & 255) - ((a >> 8) & 255)) * k
  const l = (a & 255) + ((b & 255) - (a & 255)) * k
  return (Math.round(r) << 16) | (Math.round(g) << 8) | Math.round(l)
}

/** Whether (r to the reader's right, u up), each -1 to 1 on the chest, is on the number's ink. */
function onNumber(number: number, r: number, u: number): boolean {
  const text = String(Math.abs(number) % 100)
  const n = text.length
  // two digits fill the middle of the chest, one is narrower
  const half = n === 2 ? 0.66 : 0.34
  const top = 0.62
  const bottom = -0.5
  if (r <= -half || r >= half || u >= top || u <= bottom) return false
  const cells = n * 4 - 1
  const col = Math.floor(((r + half) / (2 * half)) * cells)
  const row = Math.floor(((top - u) / (top - bottom)) * 5)
  const k = Math.floor(col / 4)
  const c = col % 4
  return c < 3 && digit(text.charCodeAt(k) - 48, c, Math.min(4, row))
}

export { MATERIALS }
