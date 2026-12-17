import { describe, expect, it } from 'vitest'

import type { RosterPlayer } from '../api/types'
import { filterCount, filterRoster, leavingAfterSeason, leavingWhy, sortRoster } from './rosterFilter'

let next = 1
const player = (change: Partial<RosterPlayer>): RosterPlayer => ({
  id: next++,
  first_name: 'Pat',
  last_name: 'Smith',
  position: 'QB',
  ea_position: null,
  jersey: null,
  class_year: 2,
  class_label: 'So',
  seasons_left: 4,
  redshirted: false,
  overall: 70,
  height_in: 74,
  weight_lb: 210,
  home_town: null,
  home_state: null,
  source: 'generated',
  potential: { value: 80, low: 79, high: 81, trait: 'normal', own: true, tier: 'high' },
  draft_watch: null,
  ...change,
})

describe('who leaves after this season', () => {
  it('counts his last season of eligibility and the draft', () => {
    expect(leavingWhy(player({ seasons_left: 1 }))).toBe('Last season of eligibility')
    expect(leavingWhy(player({ draft_watch: 'likely' }))).toBe('Likely to declare for the NFL Draft')
    expect(leavingWhy(player({ draft_watch: 'declared', seasons_left: 1 }))).toBe('Declared for the NFL Draft')
    expect(leavingAfterSeason(player({ draft_watch: 'watch' }))).toBe(false)
    expect(leavingAfterSeason(player({ draft_watch: 'staying' }))).toBe(false)
    expect(leavingAfterSeason(player({ draft_watch: 'staying', seasons_left: 1 }))).toBe(true)
    expect(leavingAfterSeason(player({ seasons_left: undefined }))).toBe(false)
  })
})

describe('the roster filters', () => {
  const qb = player({ position: 'QB', class_label: 'Sr', class_year: 4, seasons_left: 1, overall: 80 })
  const wr = player({ position: 'WR', class_label: 'Fr', class_year: 1, overall: 65, potential: { value: 88, low: 86, high: 90, trait: 'star', own: true, tier: 'elite' } })
  const lb = player({ position: 'LB', class_label: 'Jr', class_year: 3, overall: 75, draft_watch: 'likely', potential: null })
  const all = [qb, wr, lb]

  it('keeps those who pass every filter set', () => {
    expect(filterRoster(all, {})).toEqual(all)
    expect(filterRoster(all, { pos: 'WR' })).toEqual([wr])
    expect(filterRoster(all, { cls: 'Sr' })).toEqual([qb])
    expect(filterRoster(all, { pot: 'elite' })).toEqual([wr])
    expect(filterRoster(all, { leaving: true })).toEqual([qb, lb])
    expect(filterRoster(all, { leaving: true, pos: 'LB' })).toEqual([lb])
    expect(filterRoster(all, { cls: 'Fr', pos: 'QB' })).toEqual([])
    expect(filterCount({ pos: 'QB', leaving: true })).toBe(2)
    expect(filterCount({})).toBe(0)
  })

  it('sorts best first, or oldest first by class', () => {
    expect(sortRoster(all, 'position')).toBeNull()
    expect(sortRoster(all, 'overall')?.map((p) => p.id)).toEqual([qb.id, lb.id, wr.id])
    expect(sortRoster(all, 'potential')?.map((p) => p.id)).toEqual([wr.id, qb.id, lb.id])
    expect(sortRoster(all, 'class')?.map((p) => p.id)).toEqual([qb.id, lb.id, wr.id])
  })
})
