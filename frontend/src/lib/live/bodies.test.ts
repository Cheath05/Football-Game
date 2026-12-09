import { describe, expect, it } from 'vitest'

import type { Anim } from '../../api/types'
import { Bodies, turnToward } from './bodies'

const lineup = (dy = 0) => {
  const out = new Float64Array(44)
  for (let i = 0; i < 22; i++) {
    out[2 * i] = 4 + i * 2.2
    out[2 * i + 1] = (i < 11 ? 29 : 31) + dy
  }
  return out
}

const anim = (extra: Partial<Anim> = {}): Anim => {
  const pre = [...lineup()]
  return { hz: 10, ids: pre.slice(0, 22).map((_, i) => i), roles: [], pre, frames: [[0, 26.65, 30, 0, 0, ...pre], [3, 26.65, 31, 0, 5, ...pre]], events: [], ...extra }
}

describe('the figures', () => {
  it('turn the short way round', () => {
    const full = turnToward(3, -3, 1)
    expect(Math.cos(full)).toBeCloseTo(Math.cos(-3))
    expect(Math.sin(full)).toBeCloseTo(Math.sin(-3))
    expect(turnToward(3, -3, 0.5)).toBeGreaterThan(3) // through pi, not back through 0
  })

  it('face the way they run, and stride', () => {
    const b = new Bodies()
    b.update(lineup(), 0, 0.1, null, false)
    b.update(lineup(0.5), 0.1, 0.1, null, false) // everyone 5 yd/s up the field
    expect(b.figures[3].heading).toBeGreaterThan(0)
    expect(b.figures[3].swing).toBeGreaterThan(0.5)
  })

  it('lie down while the picture says so, the way they were hit, and get up after the whistle', () => {
    const b = new Bodies()
    b.snap(anim({ down: [[5, 1, 3]], events: [{ t: 1, kind: 'tackle', who: 14, on: 5, dir: [1, 0], force: 0.8 }] }), false)
    b.update(lineup(), 0.5, 0.1, null, false)
    expect(b.figures[5].lie).toBe(0)
    b.update(lineup(), 2, 0.1, null, false)
    expect(b.figures[5].lie).toBe(1)
    expect(b.figures[5].lieAngle).toBeCloseTo(0)
    b.update(lineup(), 3, 0.1, 0.2, false)
    expect(b.figures[5].lie).toBe(1)
    b.update(lineup(), 3, 0.1, 2, false)
    expect(b.figures[5].lie).toBe(0)
  })

  it('pile up on a short tackle', () => {
    const b = new Bodies()
    b.snap(anim({ events: [{ t: 1, kind: 'tackle', who: 16 }] }), true)
    b.update(lineup(), 3, 0.1, null, false)
    expect(b.figures.filter((f) => f.lie > 0).length).toBeGreaterThanOrEqual(2)
  })

  it('swing the kicker\'s leg through the ball, and put the holder on a knee', () => {
    const kick = { kind: 'fg' as const, snap: 0, caught: 0.4, hold: 0.55, plant: 1.18, contact: 1.3, land: 3.1, from: [29.75, 78, 0.3] as [number, number, number], to: [25.1, 110, 7.3] as [number, number, number], apex: [2.56, 8.8] as [number, number], gravity: 10.7 }
    const b = new Bodies()
    b.snap(anim({ kick, events: [{ t: 0.55, kind: 'hold', who: 1 }, { t: 1.3, kind: 'kick', who: 0 }] }), false)
    b.update(lineup(), 0.3, 0.1, null, false)
    expect(b.figures[0].kick).toBe(0)
    b.update(lineup(), 1.1, 0.1, null, false)
    expect(b.figures[0].kick).toBeLessThan(0) // drawn back
    expect(b.figures[1].kneel).toBe(true)
    expect(b.figures[1].hands).toBe(1)
    b.update(lineup(), 1.4, 0.1, null, false)
    expect(b.figures[0].kick).toBeGreaterThan(0.9) // through the ball
    expect(Math.sin(b.figures[0].heading)).toBeGreaterThan(0.9) // toward the posts
    expect(b.figures[1].hands).toBe(0)
    b.update(lineup(), 2.5, 0.1, null, false)
    expect(b.figures[0].kick).toBe(0)
    expect(b.figures[1].kneel).toBe(false)
  })
})
