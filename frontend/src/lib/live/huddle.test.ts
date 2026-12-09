import { describe, expect, it } from 'vitest'

import { BREAK, breakPlan, Huddles, huddleSpots, JOG, moveToward, toFrame } from './huddle'

describe('between snaps', () => {
  const line = (los: number) => {
    const out = new Float64Array(44)
    for (let i = 0; i < 22; i++) {
      out[2 * i] = 5 + i * 2
      out[2 * i + 1] = i < 11 ? los - 1 : los + 1
    }
    return out
  }

  it('nobody jogs faster than a jog, and they get there', () => {
    const from = line(40)
    const to = huddleSpots(26.65, 40)
    const out = new Float64Array(44)
    moveToward(from, to, 1, JOG, out)
    for (let i = 0; i < 22; i++) expect(Math.hypot(out[2 * i] - from[2 * i], out[2 * i + 1] - from[2 * i + 1])).toBeLessThanOrEqual(JOG + 1e-9)
    expect(moveToward(from, to, 100, JOG, out)).toBe(true)
    expect([...out]).toEqual([...to])
  })

  it('the huddles form on either side of the ball, and the same whistle gives the same picture', () => {
    const spots = huddleSpots(26.65, 40)
    for (let i = 0; i < 11; i++) expect(spots[2 * i + 1]).toBeLessThan(40)
    for (let i = 11; i < 22; i++) expect(spots[2 * i + 1]).toBeGreaterThan(40)
    const a = new Huddles()
    const b = new Huddles()
    a.whistle(line(60), [], true, 30, 40, false)
    b.whistle(line(60), [], true, 30, 40, false)
    a.advance(0.8)
    b.advance(0.8)
    expect([...a.now(false)!]).toEqual([...b.now(false)!])
    expect([...a.now(true)!]).toEqual([...huddleSpots(a.ballX, 40)])
  })

  it('a change of possession is seen from the other end', () => {
    const back = toFrame(toFrame(line(30), true), true)
    expect([...back]).toEqual([...line(30)])
  })

  it('breaks the huddle at a run, and too far is no tween', () => {
    const plan = breakPlan(huddleSpots(26.65, 40), line(40), 1)!
    expect(plan.speed).toBeGreaterThanOrEqual(BREAK)
    expect(plan.length).toBeGreaterThanOrEqual(1)
    expect(breakPlan(line(10), line(60), 1)).toBeNull()
  })
})
