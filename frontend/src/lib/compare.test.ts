import { describe, expect, it } from 'vitest'

import type { CompareSide } from '../api/types'
import { better, eligibility, potentialRange, rangeText, statRows } from './compare'

const side = (change: Partial<CompareSide>): CompareSide => ({
  ref: 'p1',
  kind: 'player',
  id: 1,
  name: 'Pat Smith',
  position: 'QB',
  position_label: 'Quarterback',
  where: 'Your roster',
  team: null,
  class_label: 'Jr',
  seasons_left: 2,
  class_year: null,
  height_in: 74,
  weight_lb: 210,
  overall: [80, 80],
  knowledge: null,
  potential: { value: 85, low: 84, high: 86, trait: 'star', own: true, tier: 'elite' },
  stars: null,
  national_rank: null,
  fit: 70,
  attributes: {},
  stats: null,
  ...change,
})

describe('which side is better', () => {
  it('compares numbers, and ranges only when they do not overlap', () => {
    expect(better(80, 75)).toBe('a')
    expect(better(75, 80)).toBe('b')
    expect(better(80, 80)).toBeNull()
    expect(better(3, 1, false)).toBe('b')
    expect(better(80, null)).toBeNull()
    expect(better([80, 80], [70, 78])).toBe('a')
    expect(better([80, 80], [76, 84])).toBeNull()
    expect(better([60, 66], [70, 70])).toBe('b')
  })

  it('writes ranges and potential as the game shows them', () => {
    expect(rangeText([78, 78])).toBe('78')
    expect(rangeText([70, 78])).toBe('70-78')
    expect(potentialRange(side({}).potential)).toEqual([85, 85])
    expect(potentialRange({ value: 82, low: 78, high: 86, trait: null, own: false, tier: 'high' })).toEqual([78, 86])
    expect(potentialRange(null)).toBeNull()
  })

  it('says how long each can play', () => {
    expect(eligibility(side({ seasons_left: 1 }))).toBe('1 season left')
    expect(eligibility(side({ seasons_left: 0 }))).toBe('Out of eligibility')
    expect(eligibility(side({ kind: 'recruit', class_year: 2027, seasons_left: null }))).toBe('Class of 2027')
  })
})

describe('the season stats compared', () => {
  it('lists the first position’s lines, then the second’s', () => {
    const qb = statRows('QB').map((r) => r.key)
    expect(qb[0]).toBe('pass_yds')
    const both = statRows('QB', 'RB').map((r) => r.key)
    expect(both.slice(0, qb.length)).toEqual(qb)
    expect(both).toContain('rush_avg')
    expect(new Set(both).size).toBe(both.length)
    expect(statRows('OT')).toEqual([])
  })

  it('works out rates and knows fewer interceptions is better', () => {
    const rows = statRows('QB')
    const stats = { passing: { comp: 30, att: 40, yds: 300, td: 3, int: 1 } }
    expect(rows.find((r) => r.key === 'comp')?.value(stats, 2)).toBe(0.75)
    expect(rows.find((r) => r.key === 'comp')?.value({}, 0)).toBeNull()
    expect(rows.find((r) => r.key === 'pass_int')?.lower).toBe(true)
  })
})
