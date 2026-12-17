import { describe, expect, it } from 'vitest'

import type { GameSummaryOut, UndoOut } from '../api/weekly'
import { rankTone, summaryHeadline, todoHref, todoTag, undoPoint } from './weekly'

describe('to-do items', () => {
  it('lead to their page with its search', () => {
    expect(todoHref({ to: '/roster', search: { view: 'depth' } })).toBe('/roster?view=depth')
    expect(todoHref({ to: '/playbook' })).toBe('/playbook')
    expect(todoHref({ to: '/recruiting', search: null })).toBe('/recruiting')
    expect(todoHref({ to: '/recruiting', search: { tab: '' } })).toBe('/recruiting')
  })
  it('have a tag for every kind', () => {
    expect(todoTag('injury')).toBe('Injury')
    expect(todoTag('deadline')).toBe('Deadline')
  })
})

describe('undo', () => {
  const state: UndoOut = { available: true, reason: null, season: 2026, date: '2026-09-05', phase: 'regular', week: 1, record: '0-0' }
  it('says where it goes back to', () => {
    expect(undoPoint(state)).toBe('Sep 5, 2026 · regular season, week 1 · 0-0')
    expect(undoPoint({ ...state, phase: 'preseason', week: null, record: null })).toBe('Sep 5, 2026 · preseason')
    expect(undoPoint({ ...state, date: null })).toBeNull()
  })
})

describe('game summary', () => {
  const summary = {
    game_id: 1,
    result: 'W',
    score: '31-24',
    opponent: { key: 'michigan', school: 'Michigan' },
  } as GameSummaryOut
  it('reads as a line', () => {
    expect(summaryHeadline(summary)).toBe('W 31-24 vs Michigan')
  })
  it('colours a ranking move', () => {
    expect(rankTone('entered')).toBe('good')
    expect(rankTone('down')).toBe('bad')
    expect(rankTone('pending')).toBe('neutral')
  })
})
