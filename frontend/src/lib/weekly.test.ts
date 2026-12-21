import { describe, expect, it } from 'vitest'

import type { GameSummaryOut, UndoOut } from '../api/weekly'
import { noNextGame, postseasonStatus, rankTone, summaryHeadline, todoHref, todoTag, undoPoint } from './weekly'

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

describe('no next game', () => {
  it('says the season is over only once the postseason is set', () => {
    expect(noNextGame('regular', null)).toBe('No more games this season.')
    expect(noNextGame('postseason', null)).toBeNull()
    expect(noNextGame('offseason', { title_games: [], cfp: null })).toBe('No more games this season.')
    expect(noNextGame('postseason', { title_games: [], cfp: { teams: 12 } })).toBe('No more games this season.')
    expect(noNextGame('postseason', { title_games: [], cfp: null })).toMatch(/title games are set/)
    expect(noNextGame('postseason', { title_games: [{}], cfp: null })).toMatch(/selection day/)
  })
})

describe('postseason status', () => {
  const none = { title_games: [], cfp: null, champions: { national: null } }
  const title = { kind: 'title', status: 'final' }
  it('waits for the title games and selection day before saying the season is over', () => {
    expect(postseasonStatus(none, 'oregon', [], null)).toMatch(/title games are set/)
    expect(postseasonStatus({ ...none, title_games: [{}] }, 'oregon', [{ ...title, status: 'scheduled' }], null)).toBe('Your season goes on into the postseason.')
    expect(postseasonStatus({ ...none, title_games: [{}] }, 'oregon', [title], null)).toMatch(/selection day/)
    expect(postseasonStatus({ ...none, cfp: {} }, 'oregon', [title], null)).toBe('Not in the playoff or a bowl this year.')
    expect(postseasonStatus({ ...none, cfp: {} }, 'oregon', [title, { kind: 'bowl', status: 'scheduled' }], null)).toBe('Your season goes on into the postseason.')
    expect(postseasonStatus({ ...none, cfp: {} }, 'oregon', [{ kind: 'bowl', status: 'final' }], null)).toBe('Your postseason is over.')
  })
  it('names the seed and the champion', () => {
    expect(postseasonStatus({ ...none, cfp: {} }, 'oregon', [], { seed: 2, bye: true })).toBe('In the playoff: the #2 seed, with a first-round bye.')
    expect(postseasonStatus({ ...none, champions: { national: { key: 'oregon', school: 'Oregon' } } }, 'oregon', [], null)).toBe('National champions!')
    expect(postseasonStatus({ ...none, champions: { national: { key: 'lsu', school: 'LSU' } } }, 'oregon', [], null)).toBe('LSU won the national title.')
  })
})
