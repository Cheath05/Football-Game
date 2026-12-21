import type { Anim } from '../../../api/types'
import { FRAME } from './sprites'

// Which sprite frame a player shows (docs/LIVE.md, "Side view"), from his figure (bodies.ts: his
// stride, swing, whether he's down, diving, kicking, holding) and what the snap has him doing (the
// ball in his hands, a throw, a catch, a touchdown). Pure, so the existing choreography drives the
// pixel players unchanged.

export interface PoseInput {
  lie: number // 0 standing … 1 flat (bodies.ts)
  lieFront: boolean // face down (he went down the way he was going)
  dive: boolean
  kick: number // -1 leg back … 1 swung through
  hands: number // arms out in front (a punter with the ball)
  kneel: boolean // a holder on one knee
  swing: number // 0 standing … 1 running
  stride: number // the stride's phase (radians)
  engaged: boolean // squared up to an opponent, blocking or being blocked
  carrying: boolean // the ball in his hands
  stance: boolean // a lineman down in his stance before the snap
  throwing: -1 | 0 | 1 // winding up, not throwing, letting it go
  catching: boolean // reaching for the ball as it arrives
  celebrating: boolean
  backpedal: boolean // a defensive back giving ground, facing the play
  tick: number // a slow beat for idle shuffles and celebrations (whole numbers, a few a second)
}

const RUN = [FRAME.run0, FRAME.run1, FRAME.run2, FRAME.run3]
const CARRY = [FRAME.carry0, FRAME.carry1, FRAME.carry2, FRAME.carry3]

/** The stride's phase as one of ``n`` steps. */
export function step(stride: number, n: number): number {
  const turn = stride / (Math.PI * 2)
  return ((Math.floor((turn - Math.floor(turn)) * n) % n) + n) % n
}

export function pickFrame(p: PoseInput): number {
  if (p.lie >= 0.6) return p.lieFront ? FRAME.lieFront : FRAME.lieBack
  if (p.lie > 0.05) return FRAME.fall // going down, or getting up
  if (p.dive) return FRAME.dive
  if (p.kneel) return FRAME.kneel
  if (p.kick <= -0.3) return FRAME.kickBack
  if (p.kick >= 0.3) return FRAME.kickThrough
  if (p.hands > 0.5) return FRAME.handsOut
  if (p.throwing < 0) return FRAME.throwBack
  if (p.throwing > 0) return FRAME.throwRelease
  if (p.catching) return FRAME.catch
  if (p.celebrating) return p.tick % 2 ? FRAME.cheer0 : FRAME.cheer1
  if (p.stance) return FRAME.stance
  const running = p.swing > 0.15
  if (p.engaged && !p.carrying) return p.tick % 2 ? FRAME.block0 : FRAME.block1
  if (running) {
    if (p.backpedal && !p.carrying) return step(p.stride, 2) ? FRAME.back1 : FRAME.back0
    return (p.carrying ? CARRY : RUN)[step(p.stride, 4)]
  }
  if (p.carrying) return FRAME.carryStand
  return p.tick % 7 === 3 ? FRAME.stand2 : FRAME.stand
}

/** The snap's moments the sprites need: who throws and when, who catches and when, who scores. */
export interface Marks {
  throwAt: number
  thrower: number
  catchAt: number
  catcher: number
  tdAt: number
  scorer: number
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

const cache = new WeakMap<Anim, Marks>()

export function marks(anim: Anim): Marks {
  const hit = cache.get(anim)
  if (hit) return hit
  const m: Marks = { throwAt: -1, thrower: -1, catchAt: -1, catcher: -1, tdAt: -1, scorer: -1 }
  for (const e of anim.events) {
    if (e.kind === 'throw' && m.throwAt < 0) {
      m.throwAt = e.t
      m.thrower = carrierAt(anim, e.t - 0.05)
    } else if ((e.kind === 'catch' || e.kind === 'interception') && m.catchAt < 0) {
      m.catchAt = e.t
      m.catcher = carrierAt(anim, e.t + 0.15)
    } else if (e.kind === 'td' && m.tdAt < 0) {
      m.tdAt = e.t
      m.scorer = e.who !== undefined && e.who >= 0 ? e.who : carrierAt(anim, e.t)
    }
  }
  cache.set(anim, m)
  return m
}

/** Whether player ``i`` is throwing at ``t``: winding up just before the release (-1), following
 * through after it (1), or not (0). */
export function throwing(m: Marks, i: number, t: number): -1 | 0 | 1 {
  if (i !== m.thrower || m.throwAt < 0) return 0
  if (t >= m.throwAt - 0.32 && t < m.throwAt) return -1
  if (t >= m.throwAt && t < m.throwAt + 0.28) return 1
  return 0
}

/** Whether player ``i`` is reaching for the ball as it arrives. */
export function catching(m: Marks, i: number, t: number): boolean {
  return i === m.catcher && m.catchAt >= 0 && t >= m.catchAt - 0.3 && t < m.catchAt + 0.12
}

/** Whether player ``i`` (at ``x``, ``y``) is celebrating a touchdown at ``t``: the scorer from the
 * moment he scores, his teammates near him a beat later. */
export function celebrating(m: Marks, positions: ArrayLike<number>, i: number, t: number): boolean {
  if (m.tdAt < 0 || t < m.tdAt || m.scorer < 0) return false
  if (i === m.scorer) return true
  if ((i < 11) !== (m.scorer < 11) || t < m.tdAt + 0.5) return false
  const dx = positions[2 * i] - positions[2 * m.scorer]
  const dy = positions[2 * i + 1] - positions[2 * m.scorer + 1]
  return dx * dx + dy * dy < 100
}

const LINE = new Set(['LT', 'LG', 'C', 'RG', 'RT', 'DE', 'DT', 'NT'])

/** Whether a player with ``role`` gets down in a stance before a scrimmage snap. */
export function linemen(role: string | undefined): boolean {
  return role !== undefined && LINE.has(role)
}
