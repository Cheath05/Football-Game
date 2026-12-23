import { describe, expect, it } from 'vitest'

import type { Anim } from '../../api/types'
import { angleBetween, Bodies, turnToward, type Scene } from './bodies'
import { buildOf, celebrating, lineUp, marks } from './rig/acts'
import { P } from './rig/pose'

const UP = Math.PI / 2

const lineup = (dy = 0) => {
  const out = new Float64Array(44)
  for (let i = 0; i < 22; i++) {
    out[2 * i] = 4 + (i % 11) * 4
    out[2 * i + 1] = (i < 11 ? 27 : 33) + dy
  }
  return out
}

const anim = (extra: Partial<Anim> = {}): Anim => {
  const pre = [...lineup()]
  return { hz: 10, ids: pre.slice(0, 22).map((_, i) => i), roles: [], pre, frames: [[0, 26.65, 30, 0, 0, ...pre], [3, 26.65, 31, 0, 5, ...pre]], events: [], ...extra }
}

const scene = (t: number | null, extra: Partial<Scene> = {}): Scene => ({ t, dt: 0.02, after: null, still: false, stage: 'play', ball: [26.65, 30, 1], carrier: -1, ...extra })

/** Run ``b`` for ``seconds``, everyone moving at ``v(i)`` yards a second. */
function run(b: Bodies, seconds: number, v: (i: number) => [number, number], from = 0.2, extra: Partial<Scene> = {}, pos: Float64Array = lineup()): Float64Array {
  for (let t = from; t < from + seconds; t += 0.02) {
    for (let i = 0; i < 22; i++) {
      pos[2 * i] += v(i)[0] * 0.02
      pos[2 * i + 1] += v(i)[1] * 0.02
    }
    b.update(pos, scene(t, extra))
  }
  return pos
}

const faces = (heading: number, way: number) => Math.abs(angleBetween(heading, way)) < 0.35

describe('which way they face', () => {
  it('turn the short way round', () => {
    const full = turnToward(3, -3, 1)
    expect(Math.cos(full)).toBeCloseTo(Math.cos(-3))
    expect(Math.sin(full)).toBeCloseTo(Math.sin(-3))
    expect(turnToward(3, -3, 0.5)).toBeGreaterThan(3) // through pi, not back through 0
  })

  it('a runner faces the way he runs, and strides', () => {
    const b = new Bodies()
    b.snap(anim(), false)
    run(b, 0.6, (i) => (i === 7 ? [6, 0] : [0, 0]))
    expect(faces(b.figures[7].heading, 0)).toBe(true)
    expect(b.figures[7].act).toBe('run')
    expect(b.figures[7].swing).toBeGreaterThan(0.8)
  })

  it('a blocker faces his man even while he’s driven back', () => {
    const b = new Bodies()
    b.snap(anim({ roles: Array.from({ length: 22 }, (_, i) => (i === 3 ? 'LG' : i === 14 ? 'DT' : 'X')), blocks: [[3, 14, 0.1, 3]] }), false)
    const pos = lineup()
    pos[2 * 14 + 1] = 28.2 // up against each other
    run(b, 1, (i) => (i === 3 || i === 14 ? [0, -2.5] : [0, 0]), 0.2, {}, pos)
    expect(b.figures[3].foe).toBe(14)
    expect(b.figures[3].act).toBe('block')
    expect(faces(b.figures[3].heading, UP)).toBe(true)
    expect(faces(b.figures[14].heading, -UP)).toBe(true)
    // once he's off chasing the ball he looks where he's going
    run(b, 0.6, (i) => (i === 14 ? [0, 7] : [0, 0]), 1.2, {}, pos)
    expect(faces(b.figures[14].heading, UP)).toBe(true)
  })

  it('the quarterback drops back with his eyes downfield, and throws where he’s looking', () => {
    const f = (t: number, carrier: number, x = 26, y = 30) => [t, x, y, 1, carrier, ...lineup()]
    const b = new Bodies()
    b.snap(anim({ frames: [f(0, 0), f(1.9, 0), f(2.1, -1), f(3, 7, 10, 45), f(3.5, 7, 10, 47)], events: [{ t: 2, kind: 'throw' }, { t: 3, kind: 'catch' }] }), false)
    const pos = run(b, 1.2, (i) => (i === 0 ? [0, -4.5] : [0, 0]), 0.2, { carrier: 0 })
    expect(Math.sin(b.figures[0].heading)).toBeGreaterThan(0.5)
    expect(b.figures[0].act).toBe('hold')
    expect(b.figures[0].ball).toBe('hands')
    run(b, 0.55, () => [0, 0], 1.4, { carrier: 0 }, pos)
    expect(b.figures[0].act).toBe('throw')
    expect(b.figures[0].ball).toBe('right')
    expect(faces(b.figures[0].heading, Math.atan2(45 - pos[1], 10 - pos[0]))).toBe(true)
  })

  it('a defender gives ground facing the ball, then turns and runs', () => {
    const b = new Bodies()
    b.snap(anim(), false)
    const pos = run(b, 0.6, (i) => (i === 16 ? [0, 3.5] : [0, 0]))
    expect(faces(b.figures[16].heading, Math.atan2(30 - pos[33], 26.65 - pos[32]))).toBe(true)
    run(b, 0.6, (i) => (i === 16 ? [0, 8] : [0, 0]), 0.8, {}, pos)
    expect(faces(b.figures[16].heading, UP)).toBe(true)
  })

  it('shuffling on the spot doesn’t turn him from side to side', () => {
    const b = new Bodies()
    b.snap(anim(), false)
    const pos = run(b, 0.5, () => [0, 0])
    const before = b.figures[18].heading
    run(b, 0.4, (i) => (i === 18 ? [1.4, 0] : [0, 0]), 0.7, {}, pos)
    expect(Math.abs(angleBetween(b.figures[18].heading, before))).toBeLessThan(0.2)
  })

  it('at the set they face each other, linemen down in their stance', () => {
    const b = new Bodies()
    b.snap(anim({ roles: Array.from({ length: 22 }, (_, i) => (i === 3 ? 'LG' : i === 1 ? 'RB' : 'X')) }), false)
    run(b, 0.6, () => [0, 0], 0, { stage: 'set', t: null })
    expect(faces(b.figures[3].heading, UP)).toBe(true)
    expect(faces(b.figures[15].heading, -UP)).toBe(true)
    expect(b.figures[3].act).toBe('set')
    expect(b.figures[3].pose[P.lean]).toBeGreaterThan(b.figures[1].pose[P.lean] + 0.3)
  })

  it('stay with their men when the ball changes hands', () => {
    const b = new Bodies()
    b.snap(anim(), false)
    run(b, 0.6, (i) => (i === 7 ? [6, 0] : [0, 0]))
    const was = b.figures[7]
    const heading = was.heading
    b.flip()
    expect(b.figures[18]).toBe(was)
    expect(faces(b.figures[18].heading, heading + Math.PI)).toBe(true)
  })
})

describe('what they’re doing', () => {
  it('lie down while the picture says so, the way they were hit, and get up after the whistle', () => {
    const b = new Bodies()
    b.snap(anim({ down: [[5, 1, 3]], events: [{ t: 1, kind: 'tackle', who: 14, on: 5, dir: [1, 0], force: 0.8 }] }), false)
    b.update(lineup(), scene(0.5))
    expect(b.figures[5].lie).toBe(0)
    b.update(lineup(), scene(2))
    expect(b.figures[5].lie).toBe(1)
    expect(b.figures[5].lieAngle).toBeCloseTo(0)
    b.update(lineup(), scene(3, { after: 0.2 }))
    expect(b.figures[5].lie).toBe(1)
    expect(b.stillDown(3).get(5)).toBeGreaterThan(0.5)
    b.update(lineup(), scene(3, { after: 2 }))
    expect(b.figures[5].lie).toBe(0)
  })

  it('pile up on a short tackle', () => {
    const b = new Bodies()
    const pos = lineup()
    for (const i of [5, 6, 16, 17]) pos[2 * i + 1] = 31
    b.snap(anim({ frames: [[0, 26, 30, 0, 0, ...pos], [3, 26, 31, 0, 5, ...pos]], events: [{ t: 1, kind: 'tackle', who: 16 }] }), true)
    b.update(pos, scene(3))
    expect(b.figures.filter((f) => f.lie > 0).length).toBeGreaterThanOrEqual(2)
  })

  it('swing the kicker\'s leg through the ball, and put the holder on a knee', () => {
    const kick = { kind: 'fg' as const, snap: 0, caught: 0.4, hold: 0.55, plant: 1.18, contact: 1.3, land: 3.1, from: [29.75, 78, 0.3] as [number, number, number], to: [25.1, 110, 7.3] as [number, number, number], apex: [2.56, 8.8] as [number, number], gravity: 10.7 }
    const b = new Bodies()
    b.snap(anim({ kick, events: [{ t: 0.55, kind: 'hold', who: 1 }, { t: 1.3, kind: 'kick', who: 0 }] }), false)
    b.update(lineup(), scene(0.3))
    expect(b.figures[0].kick).toBe(0)
    b.update(lineup(), scene(1.1))
    expect(b.figures[0].kick).toBeLessThan(0) // drawn back
    expect(b.figures[1].act).toBe('kneel')
    b.update(lineup(), scene(1.4))
    expect(b.figures[0].kick).toBeGreaterThan(0.9) // through the ball
    expect(b.figures[0].act).toBe('kick')
    expect(Math.sin(b.figures[0].heading)).toBeGreaterThan(0.9) // toward the posts
    b.update(lineup(), scene(2.5))
    expect(b.figures[0].kick).toBe(0)
    expect(b.figures[1].kneel).toBe(false)
  })

  it('finds the thrower, the catcher and the scorer, and who celebrates', () => {
    const frame = (t: number, carrier: number) => [t, 26, 30, 1, carrier, ...new Array<number>(44).fill(20)]
    const m = marks(anim({
      frames: [frame(0, 3), frame(1, 0), frame(2, -1), frame(2.5, 7), frame(3, 7)],
      events: [{ t: 1.95, kind: 'throw' }, { t: 2.45, kind: 'catch' }, { t: 2.9, kind: 'td', who: 7 }],
    }))
    expect([m.thrower, m.catcher, m.scorer]).toEqual([0, 7, 7])
    expect(m.reaches.map((r) => r.who)).toEqual([7])
    const pos = new Array<number>(44).fill(20)
    pos[2 * 5] = 60 // a teammate far away
    expect(celebrating(m, pos, 7, 2.95)).toBe(true)
    expect(celebrating(m, pos, 6, 2.95)).toBe(false) // a beat later
    expect(celebrating(m, pos, 6, 3.5)).toBe(true)
    expect(celebrating(m, pos, 5, 3.5)).toBe(false) // too far
    expect(celebrating(m, pos, 15, 3.5)).toBe(false) // the other team
  })

  it('line up and are built by position', () => {
    expect(['DT', 'LT', 'WILL', 'X', 'QB', 'K'].map(lineUp)).toEqual(['two', 'one', 'knees', 'line', 'snap', 'ready'])
    expect(buildOf('DT').wide).toBeGreaterThan(buildOf('CB1').wide)
  })
})
