import { HIP, P, SHOULDER, TRUNK, type Pose } from './pose'

// From a pose to a body: the joints (knees and elbows by two-bone reach), then the shapes a player
// is made of (padded shoulders, a chest, a helmet with its stripe and mask, limbs with their sleeves,
// gloves, socks and shoes), turned the way he faces and seen from the camera. The shapes are what
// raster.ts paints; both views use them.

export const THIGH = 0.47
export const SHIN = 0.45
const UPPER_ARM = 0.3
const FOREARM = 0.29
const ANKLE = 0.07

export type V3 = [number, number, number]

/** A limb's middle joint and where its end really gets to: from ``a`` toward ``b`` with bones
 * ``l1`` and ``l2``, bending toward ``pole``. */
export function limb(a: V3, b: V3, l1: number, l2: number, pole: V3): { mid: V3; end: V3 } {
  let dx = b[0] - a[0]
  let dy = b[1] - a[1]
  let dz = b[2] - a[2]
  let d = Math.hypot(dx, dy, dz)
  if (d < 1e-4) {
    dx = 0
    dy = 0
    dz = -1
    d = 1e-4
  } else {
    dx /= d
    dy /= d
    dz /= d
  }
  const far = (l1 + l2) * 0.998
  const near = Math.abs(l1 - l2) + 0.03
  const r = Math.max(near, Math.min(far, d))
  const end: V3 = r === d ? b : [a[0] + dx * r, a[1] + dy * r, a[2] + dz * r]
  const along = (l1 * l1 - l2 * l2 + r * r) / (2 * r)
  const off = Math.sqrt(Math.max(0, l1 * l1 - along * along))
  // the pole, square to the limb
  const k = pole[0] * dx + pole[1] * dy + pole[2] * dz
  let px = pole[0] - k * dx
  let py = pole[1] - k * dy
  let pz = pole[2] - k * dz
  const n = Math.hypot(px, py, pz) || 1
  px /= n
  py /= n
  pz /= n
  return { mid: [a[0] + dx * along + px * off, a[1] + dy * along + py * off, a[2] + dz * along + pz * off], end }
}

/** What each surface is made of: the colours come from the kit (kit.ts's ramps). */
export const M = {
  none: 0,
  jersey: 1,
  number: 2,
  trim: 3, // the sleeve's band
  pants: 4,
  seam: 5, // the pants' stripe
  skin: 6,
  glove: 7,
  sock: 8,
  shoe: 9,
  helmet: 10,
  stripe: 11,
  mask: 12,
  ball: 13,
  lace: 14,
  visor: 15, // the dark inside the face mask
} as const
export const MATERIALS = 16

/** A shape on the screen: x right, y down, z toward the camera, in yards from the feet. */
export interface Capsule {
  kind: 0
  a: V3
  b: V3
  ra: number
  rb: number
  mat: number
  end: number // the material past ``cut`` of its length (a sleeve ending, a sock), or 0
  cut: number
  part: number
}
export interface Ellipsoid {
  kind: 1
  c: V3
  // its axes on the screen (unit), forward, right and up in its own frame, and how long each is
  f: V3
  r: V3
  u: V3
  rf: number
  rr: number
  ru: number
  mat: number
  skin: 'plain' | 'helmet' | 'chest' | 'hips' // how its surface is painted (raster.ts)
  part: number
}
export type Shape = Capsule | Ellipsoid

export interface Build {
  wide: number // how broad he is (a lineman over a receiver)
  tall: number
}

export interface Eye {
  yaw: number // which way he faces on the screen's ground: 0 right, π/2 toward the camera
  pitch: number // the camera's height: 0 level with him, π/2 straight above
}

const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
const unit = (a: V3): V3 => {
  const n = Math.hypot(a[0], a[1], a[2]) || 1
  return [a[0] / n, a[1] / n, a[2] / n]
}
const cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
const along = (a: V3, b: V3, k: number): V3 => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k]

/** The shapes of a player in ``pose``, seen by ``eye``; ``ball`` puts one in his hands
 * (``'tuck'`` under his right arm, ``'hands'`` between them, ``'right'`` in his throwing hand). */
export function shapes(pose: Pose, build: Build, eye: Eye, ball: '' | 'tuck' | 'hands' | 'right' = ''): Shape[] {
  const w = build.wide
  // --- the joints, in his own frame
  const lean = pose[P.lean]
  const side = pose[P.side]
  const hip: V3 = [pose[P.hipF], pose[P.hipS], pose[P.hipH]]
  const up: V3 = unit([Math.sin(lean), Math.sin(side), Math.cos(lean) * Math.cos(side)])
  const tw = pose[P.twist]
  // the trunk's forward and right, turned by the twist
  const right0 = unit(cross([Math.cos(lean), 0, -Math.sin(lean)], up))
  const fwd0 = unit(cross(up, right0))
  const flip = right0[1] < 0 ? -1 : 1 // keep right to his right
  const r0: V3 = [right0[0] * flip, right0[1] * flip, right0[2] * flip]
  const f0: V3 = fwd0[0] * Math.cos(lean) - fwd0[2] * Math.sin(lean) < 0 ? [-fwd0[0], -fwd0[1], -fwd0[2]] : fwd0
  const ct = Math.cos(tw)
  const st = Math.sin(tw)
  const tf: V3 = [f0[0] * ct + r0[0] * st, f0[1] * ct + r0[1] * st, f0[2] * ct + r0[2] * st]
  const tr: V3 = [r0[0] * ct - f0[0] * st, r0[1] * ct - f0[1] * st, r0[2] * ct - f0[2] * st]
  const at = (o: V3, f: number, s: number, h: number): V3 => [o[0] + tf[0] * f + tr[0] * s + up[0] * h, o[1] + tf[1] * f + tr[1] * s + up[1] * h, o[2] + tf[2] * f + tr[2] * s + up[2] * h]
  const top = at(hip, 0, 0, TRUNK)
  const sh = SHOULDER * w
  const shL = at(top, 0, -sh, -0.02)
  const shR = at(top, 0, sh, -0.02)
  const get = (i: number): V3 => [pose[i], pose[i + 1], pose[i + 2]]
  const elbowPole = (s: number): V3 => [-0.55, s * 0.6, -0.55]
  const armL = limb(shL, get(P.handL), UPPER_ARM, FOREARM, elbowPole(-1))
  const armR = limb(shR, get(P.handR), UPPER_ARM, FOREARM, elbowPole(1))
  const hw = 0.115 * w
  const hipL: V3 = [hip[0], hip[1] - hw, hip[2] - 0.02]
  const hipR: V3 = [hip[0], hip[1] + hw, hip[2] - 0.02]
  const footL = get(P.footL)
  const footR = get(P.footR)
  footL[2] += ANKLE
  footR[2] += ANKLE
  const legL = limb(hipL, footL, THIGH, SHIN, [1, -0.18, 0.1])
  const legR = limb(hipR, footR, THIGH, SHIN, [1, 0.18, 0.1])
  const toe = (ankle: V3, knee: V3, down: number): V3 => {
    // the foot square to the shin when it's off the ground, flat when it's on it
    const flat: V3 = [Math.cos(down), 0, -Math.sin(down)]
    const shin = unit(sub(ankle, knee))
    const sq = unit([-shin[2], 0, shin[0]])
    const f = sq[0] < 0 ? ([-sq[0], 0, -sq[2]] as V3) : sq
    const k = Math.min(1, Math.max(0, (ankle[2] - ANKLE) / 0.2))
    const d = unit(along(flat, f, k))
    return [ankle[0] + d[0] * 0.17, ankle[1] + d[1] * 0.17, ankle[2] - 0.035 + d[2] * 0.17]
  }
  const neck = at(top, 0.02, 0, 0.05)
  // the head: level with the ground unless he nods, turned with his look
  const nod = lean * 0.75 + pose[P.nod] * 0.9
  const look = pose[P.look] + tw * 0.3
  const hf: V3 = [Math.cos(look) * Math.cos(nod), Math.sin(look) * Math.cos(nod), -Math.sin(nod)]
  const hr: V3 = [-Math.sin(look), Math.cos(look), 0]
  const hu: V3 = unit([hf[1] * hr[2] - hf[2] * hr[1], hf[2] * hr[0] - hf[0] * hr[2], hf[0] * hr[1] - hf[1] * hr[0]])
  const head: V3 = [neck[0] + hu[0] * 0.17 + hf[0] * 0.05, neck[1] + hu[1] * 0.17 + hf[1] * 0.05, neck[2] + hu[2] * 0.17 + hf[2] * 0.05]

  // --- turned onto the screen (falling over first)
  const fall = pose[P.fall] * (Math.PI / 2)
  const cf = Math.cos(fall)
  const sf = Math.sin(fall)
  const cy = Math.cos(eye.yaw)
  const sy = Math.sin(eye.yaw)
  const cp = Math.cos(eye.pitch)
  const sp = Math.sin(eye.pitch)
  const tall = build.tall
  const down = Math.abs(pose[P.fall])
  // tipped about his feet, then slid back so his middle is where he was; a little off the ground
  const slide = -0.95 * sf
  const raise = pose[P.lift] + 0.13 * down
  const turn = (v: V3): V3 => {
    const f = v[0] * cf + v[2] * sf
    const h = -v[0] * sf + v[2] * cf
    // his forward is (cos, sin) of the yaw on the ground (x right, g toward the camera), his right a
    // quarter turn on from it
    const x = f * cy - v[1] * sy
    const g = f * sy + v[1] * cy
    return [x, g * sp - h * cp, g * cp + h * sp]
  }
  const o = turn([0, 0, 0])
  const place = (v: V3): V3 => {
    const q = turn([v[0] * tall, v[1] * tall, v[2] * tall])
    // the slide along his fall and the raise, on the screen
    const x = slide * cy * tall
    const g = slide * sy * tall
    return [q[0] - o[0] + x, q[1] - o[1] + g * sp - raise * cp, q[2] - o[2] + g * cp + raise * sp]
  }
  const s = tall
  const out: Shape[] = []
  const cap = (a: V3, b: V3, ra: number, rb: number, mat: number, part: number, end = 0, cut = 1) => {
    out.push({ kind: 0, a: place(a), b: place(b), ra: ra * s, rb: rb * s, mat, end, cut, part })
  }
  const ell = (c: V3, f: V3, r: V3, u: V3, rf: number, rr: number, ru: number, mat: number, skin: Ellipsoid['skin'], part: number) => {
    out.push({ kind: 1, c: place(c), f: turn(f), r: turn(r), u: turn(u), rf: rf * s, rr: rr * s, ru: ru * s, mat, skin, part })
  }
  const thick = 0.5 + 0.5 * w
  // legs: pants to the knee, a band of skin, socks, shoes
  for (const [h, leg, d, n] of [[hipL, legL, pose[P.toeL], 1], [hipR, legR, pose[P.toeR], 2]] as const) {
    cap(h, leg.mid, 0.128 * w, 0.092 * thick, M.pants, n)
    cap(leg.mid, leg.end, 0.085 * thick, 0.058 * thick, M.skin, n + 2, M.sock, 0.3)
    cap([leg.end[0] - 0.03, leg.end[1], leg.end[2] - 0.02], toe(leg.end, leg.mid, d), 0.062, 0.05, M.shoe, n + 4)
  }
  // the hips and the chest, the pads over the shoulders
  ell(at(hip, 0, 0, 0.02), f0, r0, up, 0.14 * thick, 0.2 * w, 0.15, M.pants, 'hips', 7)
  ell(at(hip, 0.005, 0, 0.22), tf, tr, up, 0.145 * thick, 0.2 * w, 0.22, M.jersey, 'plain', 8)
  ell(at(hip, 0.01, 0, 0.36), tf, tr, up, 0.17 * thick, 0.27 * w, 0.2, M.jersey, 'chest', 8)
  ell(at(top, 0, -sh * 0.98, -0.015), tf, tr, up, 0.145, 0.165, 0.12, M.jersey, 'plain', 9)
  ell(at(top, 0, sh * 0.98, -0.015), tf, tr, up, 0.145, 0.165, 0.12, M.jersey, 'plain', 10)
  // arms: a short sleeve with a band, skin, a glove
  for (const [a, arm, n] of [[shL, armL, 11], [shR, armR, 12]] as const) {
    const m = along(a, arm.mid, 0.62)
    cap(a, m, 0.105 * thick, 0.095 * thick, M.jersey, n, M.trim, 0.72)
    cap(m, arm.mid, 0.072 * thick, 0.066 * thick, M.skin, n)
    cap(arm.mid, arm.end, 0.066 * thick, 0.05 * thick, M.skin, n + 2, M.glove, 0.74)
    cap(arm.end, along(arm.mid, arm.end, 1.16), 0.062, 0.055, M.glove, n + 2)
  }
  // the helmet and its mask
  cap(at(top, 0, 0, -0.02), head, 0.08, 0.08, M.skin, 15)
  ell(head, hf, hr, hu, 0.2, 0.175, 0.19, M.helmet, 'helmet', 16)
  const face = (f: number, r: number, u: number): V3 => [head[0] + hf[0] * f + hr[0] * r + hu[0] * u, head[1] + hf[1] * f + hr[1] * r + hu[1] * u, head[2] + hf[2] * f + hr[2] * r + hu[2] * u]
  for (const u of [-0.045, -0.115]) {
    cap(face(0.12, -0.15, u), face(0.235, 0, u - 0.005), 0.013, 0.013, M.mask, 17)
    cap(face(0.12, 0.15, u), face(0.235, 0, u - 0.005), 0.013, 0.013, M.mask, 17)
  }
  cap(face(0.225, 0, 0.03), face(0.235, 0, -0.13), 0.012, 0.012, M.mask, 17)
  // the ball
  if (ball) {
    let c: V3
    let d: V3
    if (ball === 'tuck') {
      c = along(armR.mid, armR.end, 0.78)
      c = [c[0] + 0.02, c[1] - 0.03, c[2] + 0.05]
      d = unit(sub(armR.end, armR.mid))
    } else if (ball === 'hands') {
      c = along(armL.end, armR.end, 0.5)
      c = [c[0] + 0.04, c[1], c[2] + 0.03]
      d = unit([0.35, 0.2, 0.9])
    } else {
      c = armR.end
      c = [c[0], c[1], c[2] + 0.07]
      d = unit([0.9, 0.1, 0.3])
    }
    const tip = (k: number): V3 => [c[0] + d[0] * k, c[1] + d[1] * k, c[2] + d[2] * k]
    cap(tip(-0.12), tip(0), 0.022, 0.082, M.ball, 18)
    cap(tip(0), tip(0.12), 0.082, 0.022, M.ball, 18)
    out.push({ kind: 0, a: place(tip(-0.075)), b: place(tip(-0.06)), ra: 0.064 * s, rb: 0.069 * s, mat: M.lace, end: 0, cut: 1, part: 18 })
    out.push({ kind: 0, a: place(tip(0.06)), b: place(tip(0.075)), ra: 0.069 * s, rb: 0.064 * s, mat: M.lace, end: 0, cut: 1, part: 18 })
  }
  return out
}

export { HIP }
