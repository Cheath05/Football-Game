import type { Anim } from '../../api/types'

// Game feel for a snap's big moments (docs/LIVE.md, "Viewer"): which choreographer events get a
// hit burst, a camera shake, a slow-motion beat and a text pop, and in whose colours. Nothing here
// keeps state or draws: the director asks, then draws with draw.ts. Presentation only.

export type AnimEvent = Anim['events'][number]

export interface Impact {
  text: string // the pop: "SACK!", "BROKE A TACKLE" …
  side: 'offense' | 'defense' // whose colours (the snap's offense or defense)
  shake: number // the camera shake's size, in yards (0: none)
  slow: boolean // a slow-motion beat around it
  burst: boolean // a hit burst at the spot
  haptic: 'light' | 'medium' | 'heavy' | null
}

const SLOW_BEFORE = 0.25 // play seconds before the moment the slow-motion beat starts…
const SLOW_AFTER = 0.3 // …and after it, when it ends
export const SLOW_RATE = 0.35 // the share of the speed the picture runs at during the beat

/** The carrier (a player index, or -1) in the frame at ``t``. */
function carrierAt(anim: Anim, t: number): number {
  let carrier = -1
  for (const f of anim.frames) {
    if (f[0] > t + 1e-6) break
    carrier = f[4]
  }
  return carrier
}

function sideOf(index: number): 'offense' | 'defense' {
  return index >= 11 ? 'defense' : 'offense'
}

/** The impact of an event, or null for one that's not a big moment. */
export function impactOf(event: AnimEvent, anim: Anim): Impact | null {
  const who = event.who ?? -1
  switch (event.kind) {
    case 'sack':
      return { text: 'SACK!', side: 'defense', shake: 0.6, slow: true, burst: true, haptic: 'heavy' }
    case 'big_hit':
      return { text: 'BIG HIT', side: who >= 0 ? sideOf(who) : 'defense', shake: 0.5, slow: true, burst: true, haptic: 'medium' }
    case 'broken_tackle': {
      // the carrier's side: on a kick return the returner is the snap's defense
      const carrier = carrierAt(anim, event.t)
      return { text: 'BROKE A TACKLE', side: carrier >= 0 ? sideOf(carrier) : 'offense', shake: 0.3, slow: true, burst: true, haptic: 'light' }
    }
    case 'interception':
      return { text: 'PICKED OFF', side: 'defense', shake: 0.35, slow: true, burst: true, haptic: 'heavy' }
    case 'td': {
      const scorer = who >= 0 ? who : carrierAt(anim, event.t)
      return { text: 'TOUCHDOWN', side: scorer >= 0 ? sideOf(scorer) : 'offense', shake: 0, slow: false, burst: true, haptic: 'heavy' }
    }
    case 'good':
      return { text: 'IT’S GOOD', side: 'offense', shake: 0, slow: false, burst: false, haptic: 'light' }
    case 'blocked':
      return { text: 'BLOCKED!', side: 'defense', shake: 0.4, slow: true, burst: true, haptic: 'medium' }
    default:
      return null
  }
}

/** The big moments of a snap, in time order. */
export function impacts(anim: Anim): { event: AnimEvent; impact: Impact }[] {
  const out: { event: AnimEvent; impact: Impact }[] = []
  for (const event of anim.events) {
    const impact = impactOf(event, anim)
    if (impact) out.push({ event, impact })
  }
  return out
}

/** How fast the picture runs at play time ``t``: 1, or ``SLOW_RATE`` in a slow-motion beat. */
export function slowFactor(moments: { event: AnimEvent; impact: Impact }[], t: number): number {
  for (const { event, impact } of moments) {
    if (impact.slow && t >= event.t - SLOW_BEFORE && t <= event.t + SLOW_AFTER) return SLOW_RATE
  }
  return 1
}

/** What the ball is doing at ``t``: carried (or dead), a spiral (thrown) or tumbling (kicked). */
export function flight(anim: Anim, t: number): 'carried' | 'spiral' | 'tumble' {
  let mode: 'carried' | 'spiral' | 'tumble' = 'carried'
  for (const e of anim.events) {
    if (e.t > t + 1e-6) break
    if (e.kind === 'throw') mode = 'spiral'
    else if (e.kind === 'kick' || e.kind === 'punt' || e.kind === 'blocked') mode = 'tumble'
    else if (['catch', 'interception', 'incomplete', 'breakup', 'recovery', 'touchback', 'fair_catch', 'good', 'no_good'].includes(e.kind)) mode = 'carried'
  }
  return mode
}

/** A player knocked off his feet (the man who missed on a broken tackle) or diving (the man who
 * made the sack or the big hit) at ``t``, by index. */
export function poses(anim: Anim, t: number): Map<number, 'down' | 'dive'> {
  const out = new Map<number, 'down' | 'dive'>()
  for (const e of anim.events) {
    if (e.who === undefined || e.who < 0) continue
    if (e.kind === 'broken_tackle' && t >= e.t && t <= e.t + 1.4) out.set(e.who, 'down')
    else if ((e.kind === 'sack' || e.kind === 'big_hit') && t >= e.t - 0.2 && t <= e.t + 0.9) out.set(e.who, 'dive')
  }
  return out
}

/** The carrier bursting away after a broken tackle: how strong his speed lines are at ``t`` (0-1). */
export function burstAway(anim: Anim, t: number): number {
  let best = 0
  for (const e of anim.events) {
    if (e.kind !== 'broken_tackle' || t < e.t) continue
    const k = 1 - (t - e.t) / 0.8
    if (k > best) best = k
  }
  return best
}
