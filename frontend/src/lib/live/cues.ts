import type { Anim, Play, PlayKind, Side } from '../../api/types'
import type { HapticKind } from './haptics'
import { animLength } from './replay'

// What a snap sounds like (docs/LIVE.md, "Sound and vibration"): a thud on each hard hit, the
// crowd rising with a long throw or a broken tackle, the whistle when it's over, and a cheer or a
// groan for whoever it went for, heard as the user's fan (the home crowd when he's just watching).
// Pure: the director plays the cues as the picture reaches them (sound.ts, haptics.ts).

export type Sound = 'thud' | 'whistle' | 'swell' | 'cheer' | 'groan'

export interface Cue {
  t: number // snap seconds
  sound: Sound
  level: number // 0-1
  haptic?: HapticKind | null
}

const HITS = new Set(['tackle', 'broken_tackle', 'sack', 'big_hit', 'qb_hit'])
const SCRIMMAGE = new Set<PlayKind>(['run', 'pass', 'sack', 'scramble'])

export interface Benefit {
  side: Side
  size: number // 0-1: how big a moment it is for the crowd
  why: 'score' | 'turnover' | 'kick' | 'sack' | 'gain' | 'stop'
}

/** Who a snap went for, and how much: a score (whoever's points went up), a turnover, a blocked or
 * missed kick, a sack, a big gain, a 3rd or 4th down made, or a 3rd down stopped. Null for the
 * everyday snap. ``before``: the score before it. */
export function benefit(play: Play, before: { home: number; away: number } | null): Benefit | null {
  const other: Side = play.offense === 'home' ? 'away' : 'home'
  if (before) {
    const home = play.home - before.home
    const away = play.away - before.away
    if (home > 0 || away > 0) {
      const points = Math.max(home, away)
      return { side: home >= away ? 'home' : 'away', size: points >= 6 ? 1 : points === 2 ? 0.75 : points >= 3 ? 0.7 : 0.3, why: 'score' }
    }
  }
  const tags = play.tags
  if (tags.includes('turnover')) return { side: other, size: 0.9, why: 'turnover' }
  if (tags.includes('blocked')) return { side: other, size: 0.85, why: 'kick' }
  if (tags.includes('missed')) return { side: other, size: 0.6, why: 'kick' }
  if (play.kind === 'sack' || tags.includes('sack')) return { side: other, size: 0.6, why: 'sack' }
  if (!SCRIMMAGE.has(play.kind)) return null
  if (tags.includes('big') || play.yards >= 15) return { side: play.offense, size: play.yards >= 30 ? 0.85 : 0.65, why: 'gain' }
  if (play.down !== null && play.down >= 3 && tags.includes('first_down')) return { side: play.offense, size: 0.5, why: 'gain' }
  if (play.down === 3 && play.distance !== null && play.yards < play.distance) return { side: other, size: 0.35, why: 'stop' }
  return null
}

/** The moment the crowd reacts: the score, the pick or fumble, the sack, else the whistle. */
const REACT: Record<Benefit['why'], string[]> = {
  score: ['td', 'good'],
  turnover: ['interception', 'fumble', 'blocked'],
  kick: ['blocked', 'no_good'],
  sack: ['sack'],
  gain: [],
  stop: [],
}

/** A snap's cues in time order. ``fan``: whose side the crowd's reaction takes; ``mine``: the user
 * coaches that side (only then do scores and turnovers tap the phone). */
export function playCues(play: Play, anim: Anim, before: { home: number; away: number } | null, fan: Side, mine: boolean): Cue[] {
  const cues: Cue[] = []
  for (const e of anim.events) {
    if (HITS.has(e.kind)) {
      if (e.kind === 'tackle' && e.on === undefined) continue // down untouched
      const hard = e.kind === 'sack' || e.kind === 'big_hit'
      const force = e.force ?? (hard ? 0.8 : e.kind === 'tackle' ? 0.45 : 0.6)
      if (hard || force >= 0.35) cues.push({ t: e.t, sound: 'thud', level: hard ? Math.max(0.8, force) : Math.min(1, force) })
    } else if (e.kind === 'throw' && (play.yards >= 20 || play.tags.includes('big'))) {
      cues.push({ t: e.t, sound: 'swell', level: 0.5 })
    } else if (e.kind === 'kick' && play.kind === 'fg') {
      cues.push({ t: e.t, sound: 'swell', level: 0.35 })
    }
    if (e.kind === 'broken_tackle') cues.push({ t: e.t, sound: 'swell', level: 0.4 })
  }
  const end = anim.events.find((e) => e.kind === 'whistle')?.t ?? animLength(anim)
  cues.push({ t: end, sound: 'whistle', level: 1 })
  const b = benefit(play, before)
  if (b) {
    const at = anim.events.find((e) => REACT[b.why].includes(e.kind))?.t ?? Math.max(0, end - 0.1)
    const happy = b.side === fan
    cues.push({ t: at, sound: happy ? 'cheer' : 'groan', level: b.size, haptic: mine && b.size >= 0.7 ? (happy ? 'success' : 'warning') : null })
  }
  return cues.sort((a, b2) => a.t - b2.t)
}

/** A replay's cues: the hits and the whistle only (the crowd has had its say). */
export function replayCues(cues: Cue[]): Cue[] {
  return cues.filter((c) => c.sound === 'thud' || c.sound === 'whistle').map((c) => ({ ...c, haptic: null }))
}

/** How loud the crowd murmurs before a snap (0-1): louder on 3rd and 4th down, and in the last
 * minutes of a one-score game. */
export function crowdBed(down: number | null, period: number, seconds: number | null, margin: number): number {
  let level = 0.3
  if (down !== null && down >= 3) level += 0.2
  if (period >= 4 && Math.abs(margin) <= 8 && (seconds === null || seconds <= 180)) level += 0.15
  return Math.min(0.7, level)
}
