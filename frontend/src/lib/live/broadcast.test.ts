import { describe, expect, it } from 'vitest'

import type { Anim } from '../../api/types'
import { deadZone, ease, focusAlong, landedBy, shotFor } from './broadcast'

function anim(events: Anim['events'], kick?: Anim['kick']): Anim {
  const frame = (t: number) => [t, 26, 30, 1, 10, ...new Array(44).fill(20)]
  return { hz: 10, ids: [], roles: [], pre: new Array(44).fill(20), frames: [0, 1, 2, 3].map(frame), events, ...(kick ? { kick } : {}) }
}


describe('the camera’s shots and easing', () => {
  it('goes wider for passes and kicks, tighter on runs, without giving the call away', () => {
    expect(shotFor({ kind: null, stage: 'between', landed: false })).toBe('normal')
    // before the snap a run and a pass look the same; a kick formation goes wide
    expect(shotFor({ kind: 'run', stage: 'set', landed: false })).toBe('normal')
    expect(shotFor({ kind: 'pass', stage: 'set', landed: false })).toBe('normal')
    expect(shotFor({ kind: 'punt', stage: 'set', landed: false })).toBe('wide')
    expect(shotFor({ kind: 'run', stage: 'play', landed: false })).toBe('tight')
    expect(shotFor({ kind: 'pass', stage: 'play', landed: false })).toBe('wide')
    // after the catch, the run after it
    expect(shotFor({ kind: 'pass', stage: 'play', landed: true })).toBe('normal')
    expect(shotFor({ kind: 'kickoff', stage: 'play', landed: false })).toBe('wide')
    expect(shotFor({ kind: 'kickoff', stage: 'play', landed: true })).toBe('normal')
  })

  it('knows when the ball has come down', () => {
    const pass = anim([
      { t: 0, kind: 'snap' },
      { t: 1.4, kind: 'throw' },
      { t: 2.1, kind: 'catch' },
    ])
    expect(landedBy(pass, 1.8)).toBe(false)
    expect(landedBy(pass, 2.2)).toBe(true)
    const punt = anim([{ t: 1, kind: 'punt' }], { kind: 'punt', plant: 0.9, contact: 1, land: 5, from: [26, 10, 1], to: [26, 50, 1], apex: [3, 20], gravity: 10 })
    expect(landedBy(punt, 4)).toBe(false)
    expect(landedBy(punt, 5.1)).toBe(true)
    expect(landedBy(null, 3)).toBe(false)
  })

  it('frames the line with the field ahead before the snap, and leads the ball during the play', () => {
    expect(focusAlong('set', 30, 30, 0, 50)).toBeCloseTo(36)
    expect(focusAlong('play', 30, 40, 8, 50)).toBeCloseTo(43.6)
    // a ball in the air doesn't drag the camera too far ahead
    expect(focusAlong('play', 30, 40, 60, 50)).toBeCloseTo(49)
    expect(focusAlong('play', 30, 40, -60, 50)).toBeCloseTo(31)
  })

  it('holds still while the ball moves about the middle, then keeps it at the window’s edge', () => {
    expect(deadZone(40, 43, 5)).toBe(40)
    expect(deadZone(40, 37, 5)).toBe(40)
    expect(deadZone(40, 52, 5)).toBe(47)
    expect(deadZone(40, 30, 5)).toBe(35)
  })

  it('eases toward where it wants to be, the same at any frame rate, and cuts when told', () => {
    expect(ease(0, 10, 0, 3)).toBe(0)
    // two half-steps land where one whole step does
    expect(ease(ease(0, 10, 0.05, 3), 10, 0.05, 3)).toBeCloseTo(ease(0, 10, 0.1, 3))
  })
})
