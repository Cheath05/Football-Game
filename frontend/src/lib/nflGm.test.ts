import { describe, expect, it } from 'vitest'

import type { GmRow } from '../api/nflGm'
import { capText, contractRows, fromForm, readyTrade, rowNote, termsText, toForm, toggled } from './nflGm'

const row = (id: number, over: Partial<GmRow & { expiring: boolean; option: boolean }> = {}) => ({
  player: { id, name: `P${id}`, position: 'QB' },
  overall: 70,
  age: 25,
  years_pro: 3,
  slot: 'active' as const,
  injury_weeks: 0,
  contract: { kind: 'veteran', label: '', start: 2026, end: 2028, years: 3, years_left: 3, average: 1, total: 3, guaranteed: 0, hit: id, dead: 0, signed: '' },
  expiring: false,
  option: false,
  ...over,
})

describe('offers', () => {
  it('never offers less than what was asked after a trip through the form', () => {
    for (const average of [1_234_567, 14_200_001, 915_000]) {
      const back = fromForm(toForm({ years: 3, average, bonus: 0.2, guaranteed: 0.45 }))
      expect(back.average).toBeGreaterThanOrEqual(average)
      expect(back.average - average).toBeLessThan(10_001)
      expect(back).toMatchObject({ years: 3, bonus: 0.2, guaranteed: 0.45 })
    }
  })
  it('guarantees at least the bonus and keeps shares within 0-100%', () => {
    expect(fromForm({ years: 2, millions: 5, bonus: 60, guaranteed: 10 })).toEqual({ years: 2, average: 5_000_000, bonus: 0.6, guaranteed: 0.6 })
    expect(fromForm({ years: 2, millions: 5, bonus: -4, guaranteed: 400 })).toMatchObject({ bonus: 0, guaranteed: 1 })
  })
  it('says it in words', () => {
    expect(termsText({ years: 1, average: 1_000_000, bonus: 0, guaranteed: 0 })).toBe('1 year, $1.0M a year')
    expect(capText(-4_000_000, 2_000_000)).toBe('frees $4.0M this year, costs $2.0M next year')
    expect(capText(0, 0)).toBe('no change to the cap this year or next')
  })
})

describe('contracts', () => {
  const rows = [row(1), row(2, { expiring: true, age: 31 }), row(3, { slot: 'reserve', injury_weeks: 5, overall: 90 })]
  it('filters and sorts', () => {
    expect(contractRows(rows, 'all', 'hit', ['QB']).map((r) => r.player.id)).toEqual([3, 2, 1])
    expect(contractRows(rows, 'expiring', 'hit', ['QB']).map((r) => r.player.id)).toEqual([2])
    expect(contractRows(rows, 'off', 'hit', ['QB']).map((r) => r.player.id)).toEqual([3])
    expect(contractRows(rows, 'all', 'age', ['QB'])[0].player.id).toBe(2)
  })
  it('notes where a player is', () => {
    expect(rowNote(rows[2])).toBe('Age 25 · through 2028 · injured reserve · out 5 weeks')
  })
})

describe('trades', () => {
  it('is ready once both sides give something', () => {
    const t = { other: 'x', players: [1], picks: [], other_players: [], other_picks: [] }
    expect(readyTrade(t)).toBeNull()
    expect(readyTrade({ ...t, other_picks: [4] })).not.toBeNull()
    expect(toggled([1, 2], 2)).toEqual([1])
    expect(toggled([1], 2)).toEqual([1, 2])
  })
})
