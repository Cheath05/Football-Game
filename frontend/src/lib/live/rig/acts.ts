import type { Anim } from '../../../api/types'

// What each player is doing in a snap, read once from its picture (docs/LIVE.md, "Players"): who
// throws, hands off, reaches for the ball or scores, and when; who is locked up with whom; how each man
// lines up and how big he is. bodies.ts asks as the snap plays. Pure.

export interface Marks {
  throwAt: number // the release (-1: no throw)
  thrower: number
  aim: [number, number] // where the throw is going
  dropUntil: number // the quarterback stays facing downfield till then (a throw, a sack, his run)
  handoffAt: number
  catchAt: number // caught (or picked) then
  catcher: number
  reaches: { who: number; at: number; high: number }[] // who goes up for it, caught or not
  tdAt: number
  scorer: number
  whistleAt: number
}

/** The carrier (a player index, or -1) in the frame at ``t``. */
export function carrierAt(anim: Anim, t: number): number {
  let carrier = -1
  for (const f of anim.frames) {
    if (f[0] > t + 1e-6) break
    carrier = f[4]
  }
  return carrier
}

function frameAt(anim: Anim, t: number): number[] {
  let k = 0
  while (k < anim.frames.length - 1 && anim.frames[k + 1][0] <= t + 1e-6) k++
  return anim.frames[k]
}

const cache = new WeakMap<Anim, Marks>()

export function marks(anim: Anim): Marks {
  const hit = cache.get(anim)
  if (hit) return hit
  const m: Marks = { throwAt: -1, thrower: -1, aim: [0, 0], dropUntil: -1, handoffAt: -1, catchAt: -1, catcher: -1, reaches: [], tdAt: -1, scorer: -1, whistleAt: Infinity }
  /** The nearest of ``from``..``from + 10`` to the ball at ``t``, if he's within ``most`` yards. */
  const near = (from: number, t: number, most: number): number => {
    const f = frameAt(anim, t)
    if (!f) return -1
    let best = -1
    let far = most
    for (let i = from; i < from + 11; i++) {
      const d = Math.hypot(f[5 + 2 * i] - f[1], f[6 + 2 * i] - f[2])
      if (d < far) {
        best = i
        far = d
      }
    }
    return best
  }
  for (const e of anim.events) {
    if (e.kind === 'throw' && m.throwAt < 0) {
      m.throwAt = e.t
      m.thrower = carrierAt(anim, e.t - 0.05)
      m.dropUntil = e.t + 0.35
    } else if ((e.kind === 'sack' || e.kind === 'scramble') && m.dropUntil < 0) m.dropUntil = e.t
    else if (e.kind === 'handoff' && m.handoffAt < 0) m.handoffAt = e.t
    else if ((e.kind === 'catch' || e.kind === 'interception') && m.catchAt < 0) {
      m.catchAt = e.t
      m.catcher = carrierAt(anim, e.t + 0.15)
      if (m.catcher >= 0) m.reaches.push({ who: m.catcher, at: e.t, high: e.kind === 'interception' ? 0.75 : ((m.catcher * 7 + Math.round(e.t * 10)) % 10) / 11 })
      if (e.kind === 'interception') {
        const o = near(0, e.t, 2.5)
        if (o > 0) m.reaches.push({ who: o, at: e.t, high: 0.6 })
      }
    } else if ((e.kind === 'incomplete' || e.kind === 'breakup') && m.throwAt >= 0 && !m.reaches.length && e.text !== 'thrown away') {
      const o = near(0, e.t, 4)
      if (o > 0) m.reaches.push({ who: o, at: e.t, high: 0.8 })
      if (e.kind === 'breakup') {
        const d = near(11, e.t, 3)
        if (d > 0) m.reaches.push({ who: d, at: e.t, high: 1 })
      }
    } else if (e.kind === 'td' && m.tdAt < 0) {
      m.tdAt = e.t
      m.scorer = e.who !== undefined && e.who >= 0 ? e.who : carrierAt(anim, e.t)
    } else if (e.kind === 'whistle') m.whistleAt = e.t
  }
  if (m.throwAt >= 0) {
    const land = anim.events.find((e) => e.t > m.throwAt && (e.kind === 'catch' || e.kind === 'interception' || e.kind === 'incomplete' || e.kind === 'breakup'))
    const f = frameAt(anim, land?.t ?? m.throwAt + 1)
    if (f) m.aim = [f[1], f[2]]
  }
  cache.set(anim, m)
  return m
}

/** Whether player ``i`` (at ``x``, ``y``) is celebrating a touchdown at ``t``: the scorer from the
 * moment he scores, his teammates near him a beat later. */
export function celebrating(m: Marks, positions: ArrayLike<number>, i: number, t: number): boolean {
  if (m.tdAt < 0 || t < m.tdAt || m.scorer < 0) return false
  if (i === m.scorer) return true
  if (i < 11 !== m.scorer < 11 || t < m.tdAt + 0.5) return false
  return Math.hypot(positions[2 * i] - positions[2 * m.scorer], positions[2 * i + 1] - positions[2 * m.scorer + 1]) < 10
}

const LINE = new Set(['LT', 'LG', 'C', 'RG', 'RT', 'T', 'G', 'LS', 'DE', 'DT', 'NT', 'DL'])
const DOWN_TWO = new Set(['DT', 'NT', 'DL', 'C', 'LS'])
const RECEIVERS = new Set(['X', 'Z', 'SLOT', 'Y', 'TE', 'GUN', 'W', 'WR'])
const CORNERS = new Set(['CB', 'CB1', 'CB2', 'NB', 'DIME'])

export type LineUp = 'one' | 'two' | 'line' | 'knees' | 'snap' | 'ready'

/** How a man in ``role`` waits for the snap: a hand on the ground (or two), split out with a foot
 * back, hands on his knees, hands out for the ball, or on his toes. */
export function lineUp(role: string | undefined): LineUp {
  if (role === undefined) return 'ready'
  if (DOWN_TWO.has(role)) return 'two'
  if (LINE.has(role)) return 'one'
  if (role === 'QB' || role === 'P' || role === 'H') return 'snap'
  if (RECEIVERS.has(role) || CORNERS.has(role)) return 'line'
  if (role === 'K' || role === 'KC' || role === 'KR' || role === 'PR') return 'ready'
  return 'knees'
}

/** A lineman, either side (he plays a man in front of him, not the space). */
export function lineman(role: string | undefined): boolean {
  return role !== undefined && LINE.has(role)
}

/** How a man in ``role`` is built: broad linemen, lean corners. */
export function buildOf(role: string | undefined): { wide: number; tall: number } {
  switch (role) {
    case 'DT':
    case 'NT':
    case 'DL':
      return { wide: 1.26, tall: 1.04 }
    case 'LT':
    case 'LG':
    case 'C':
    case 'RG':
    case 'RT':
    case 'T':
    case 'G':
    case 'LS':
      return { wide: 1.22, tall: 1.05 }
    case 'DE':
    case 'OLB':
    case 'TE':
    case 'FB':
      return { wide: 1.12, tall: 1.03 }
    case 'MIKE':
    case 'SAM':
    case 'WILL':
      return { wide: 1.08, tall: 1.01 }
    case 'RB':
      return { wide: 1.05, tall: 0.96 }
    case 'CB1':
    case 'CB2':
    case 'CB':
    case 'NB':
    case 'K':
    case 'P':
      return { wide: 0.95, tall: 0.97 }
    default:
      return { wide: 1, tall: 1 }
  }
}
