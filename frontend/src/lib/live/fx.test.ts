import { describe, expect, it } from 'vitest'

import type { Anim } from '../../api/types'
import { burstAway, flight, impacts, poses, SLOW_RATE, slowFactor } from './fx'

function anim(events: Anim['events'], carrier = 10): Anim {
  const frame = (t: number) => [t, 26, 30, 1, carrier, ...new Array(44).fill(20)]
  return { hz: 10, ids: Array.from({ length: 22 }, (_, i) => i), roles: [], pre: new Array(44).fill(20), frames: [0, 1, 2, 3].map(frame), events }
}

describe('game feel', () => {
  it('pops the big moments in the right colours', () => {
    const a = anim([
      { t: 0, kind: 'snap' },
      { t: 1.2, kind: 'sack', who: 14 },
      { t: 2, kind: 'whistle' },
    ])
    const moments = impacts(a)
    expect(moments.map((m) => m.impact.text)).toEqual(['SACK!'])
    expect(moments[0].impact.side).toBe('defense')
    // a kick returner (the snap's defense) breaking a tackle is the defense's moment
    expect(impacts(anim([{ t: 1, kind: 'broken_tackle', who: 3 }], 11))[0].impact.side).toBe('defense')
    expect(impacts(anim([{ t: 1, kind: 'td', who: 7 }]))[0].impact).toMatchObject({ text: 'TOUCHDOWN', side: 'offense' })
  })

  it('slows down around a hit, and only then', () => {
    const moments = impacts(anim([{ t: 1.5, kind: 'big_hit', who: 15 }]))
    expect(slowFactor(moments, 1.5)).toBe(SLOW_RATE)
    expect(slowFactor(moments, 0.5)).toBe(1)
    expect(slowFactor(moments, 2.5)).toBe(1)
  })

  it('spins a pass, tumbles a kick, and knocks down the man who missed', () => {
    const pass = anim([
      { t: 0, kind: 'snap' },
      { t: 1, kind: 'throw' },
      { t: 2, kind: 'catch' },
    ])
    expect(flight(pass, 0.5)).toBe('carried')
    expect(flight(pass, 1.5)).toBe('spiral')
    expect(flight(pass, 2.5)).toBe('carried')
    expect(flight(anim([{ t: 0.4, kind: 'punt' }]), 1)).toBe('tumble')
    const broken = anim([{ t: 1, kind: 'broken_tackle', who: 16 }])
    expect(poses(broken, 1.5).get(16)).toBe('down')
    expect(poses(broken, 3).size).toBe(0)
    expect(burstAway(broken, 1.2)).toBeGreaterThan(0)
    expect(burstAway(broken, 2.5)).toBe(0)
  })
})
