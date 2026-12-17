import { describe, expect, it } from 'vitest'

import type { Anim, Play } from '../../api/types'
import { benefit, crowdBed, playCues, replayCues } from './cues'

function play(over: Partial<Play>): Play {
  return { n: 1, drive: 1, period: 1, clock: '10:00', offense: 'home', down: 1, distance: 10, ball_on: 'X 30', yardline: 30, kind: 'run', text: '', yards: 4, home: 0, away: 0, tags: [], call: null, ids: [], ...over }
}
function anim(events: Anim['events']): Anim {
  return { hz: 10, ids: [], roles: [], pre: [], frames: [[0], [3]], events }
}
const nil = { home: 0, away: 0 }

describe('who a snap went for', () => {
  it('goes by the score first', () => {
    expect(benefit(play({ home: 7 }), nil)).toMatchObject({ side: 'home', size: 1, why: 'score' })
    // a pick-six: the defense's points
    expect(benefit(play({ away: 6, tags: ['turnover', 'td'] }), nil)).toMatchObject({ side: 'away', why: 'score' })
    expect(benefit(play({ kind: 'fg', home: 3 }), nil)).toMatchObject({ side: 'home', size: 0.7 })
    expect(benefit(play({ kind: 'xp', home: 7 }), { home: 6, away: 0 })).toMatchObject({ size: 0.3 })
  })

  it('then turnovers, kicks gone wrong, sacks, big gains and third downs', () => {
    expect(benefit(play({ tags: ['turnover'] }), nil)).toMatchObject({ side: 'away', why: 'turnover' })
    expect(benefit(play({ kind: 'fg', tags: ['missed'] }), nil)).toMatchObject({ side: 'away', why: 'kick' })
    expect(benefit(play({ kind: 'sack', yards: -7 }), nil)).toMatchObject({ side: 'away', why: 'sack' })
    expect(benefit(play({ kind: 'pass', yards: 34 }), nil)).toMatchObject({ side: 'home', size: 0.85 })
    expect(benefit(play({ down: 3, yards: 6, distance: 4, tags: ['first_down'] }), nil)).toMatchObject({ side: 'home', size: 0.5 })
    expect(benefit(play({ down: 3, yards: 2, distance: 4 }), nil)).toMatchObject({ side: 'away', why: 'stop' })
    expect(benefit(play({ yards: 4 }), nil)).toBeNull()
    expect(benefit(play({ kind: 'punt', yards: 40 }), nil)).toBeNull()
  })
})

describe('what a snap sounds like', () => {
  const sack = anim([
    { t: 0, kind: 'snap' },
    { t: 2.1, kind: 'sack', who: 14, on: 0, force: 0.9 },
    { t: 2.4, kind: 'whistle' },
  ])

  it('thuds on the hits, whistles at the end, and the crowd takes the fan’s side', () => {
    const cues = playCues(play({ kind: 'sack', yards: -8 }), sack, nil, 'away', true)
    expect(cues.map((c) => c.sound)).toEqual(['thud', 'cheer', 'whistle'])
    expect(cues[1]).toMatchObject({ t: 2.1, haptic: null }) // a sack isn't big enough for a tap
    // the other side's fan groans
    expect(playCues(play({ kind: 'sack', yards: -8 }), sack, nil, 'home', true).map((c) => c.sound)).toContain('groan')
  })

  it('taps the phone for the user’s own scores and turnovers only', () => {
    const td = anim([
      { t: 0, kind: 'snap' },
      { t: 3.5, kind: 'td', who: 3 },
      { t: 3.8, kind: 'whistle' },
    ])
    const mine = playCues(play({ home: 6, tags: ['td'] }), td, nil, 'home', true)
    expect(mine.find((c) => c.sound === 'cheer')).toMatchObject({ t: 3.5, haptic: 'success' })
    expect(playCues(play({ home: 6, tags: ['td'] }), td, nil, 'away', true).find((c) => c.sound === 'groan')?.haptic).toBe('warning')
    // just watching: no taps
    expect(playCues(play({ home: 6, tags: ['td'] }), td, nil, 'home', false).every((c) => !c.haptic)).toBe(true)
  })

  it('leaves out a carrier going down untouched, and the crowd in a replay', () => {
    const quiet = anim([{ t: 1, kind: 'tackle', who: 10 }])
    expect(playCues(play({}), quiet, nil, 'home', false).map((c) => c.sound)).toEqual(['whistle'])
    const cues = playCues(play({ kind: 'sack', yards: -8 }), sack, nil, 'away', true)
    expect(replayCues(cues).map((c) => c.sound)).toEqual(['thud', 'whistle'])
  })

  it('murmurs louder on third down and late in a close game', () => {
    expect(crowdBed(1, 1, 600, 0)).toBeCloseTo(0.3)
    expect(crowdBed(3, 1, 600, 0)).toBeCloseTo(0.5)
    expect(crowdBed(3, 4, 120, 3)).toBeCloseTo(0.65)
    expect(crowdBed(1, 4, 120, 21)).toBeCloseTo(0.3)
  })
})
