import type { Anim, Play } from '../../api/types'

// Instant replay (docs/LIVE.md, "Replay"): the viewer keeps the last few animated snaps it has
// shown, as they came from the server, and can play one again at full speed or in slow motion, or
// scrub through it. Presentation only: nothing goes to the server, and the game waits where it was.

export interface Replay {
  play: Play
  anim: Anim
  short: boolean // a short-yardage run: the pile (bodies.ts)
}

export const REPLAY_KEEP = 10 // snaps kept (about 4-8 KB of frames each)
export const REPLAY_RATES = [1, 0.5, 0.25] as const
export type ReplayRate = (typeof REPLAY_RATES)[number]

/** ``list`` with ``replay`` added last (a snap already kept is replaced), the oldest dropped past
 * ``keep``. */
export function keepReplay(list: readonly Replay[], replay: Replay, keep = REPLAY_KEEP): Replay[] {
  const out = list.filter((r) => r.play.n !== replay.play.n)
  out.push(replay)
  return out.length > keep ? out.slice(out.length - keep) : out
}

/** How long a snap runs: its last frame's time. */
export function animLength(anim: Anim | null): number {
  if (!anim || anim.frames.length === 0) return 0.5
  return anim.frames[anim.frames.length - 1][0]
}

/** A scrub position kept inside the snap. */
export function clampTime(t: number, length: number): number {
  return Number.isFinite(t) ? Math.min(length, Math.max(0, t)) : 0
}

/** The replay's play head after ``dt`` wall seconds at ``rate`` (``slow``: a big moment's own
 * slow-motion share, only at full speed): where it is, and whether it has reached the end. */
export function stepReplay(t: number, dt: number, rate: number, slow: number, length: number): { t: number; ended: boolean } {
  const next = t + dt * rate * (rate === 1 ? slow : 1)
  return next >= length ? { t: length, ended: true } : { t: next, ended: false }
}

/** The label a rate shows: 1×, ½×, ¼×. */
export function rateLabel(rate: number): string {
  return rate === 0.5 ? '½×' : rate === 0.25 ? '¼×' : `${rate}×`
}
