import { describe, expect, it } from 'vitest'

import type { GameLine, SaveMeta } from '../api/types'
import { NAV, NFL_NAV, isActive, navFor } from '../nav'
import { resultFor, winnerOf } from './games'
import { bossOf, careerLeague, gamePath, recordText, watchRequest, weekName } from './league'

const team = (key: string, score: number) => ({ key, school: key, nickname: '', abbr: key, color_primary: '#000', color_secondary: '#fff', level: 'NFL', conference: 'nfc', overall: 80, prestige: 0, rank: null, record: '0-0', score })
const game = (home: number, away: number, league?: 'nfl') =>
  ({ league, game_id: 7, season: 2026, week: 5, date: '2026-10-11', kind: 'regular', name: null, neutral: false, conference_game: true, status: 'final', home: team('bears', home), away: team('lions', away), overtimes: 1 }) as unknown as GameLine

describe('the league he coaches in', () => {
  it('is college football unless the save says the NFL', () => {
    expect(careerLeague(undefined)).toBe('ncaa')
    expect(careerLeague({ career: {} } as SaveMeta)).toBe('ncaa')
    expect(careerLeague({ career: { league: 'nfl' } } as unknown as SaveMeta)).toBe('nfl')
  })

  it('names the boss, the weeks and the records', () => {
    expect(bossOf('nfl')).toBe('owner')
    expect(bossOf(undefined)).toBe('athletic director')
    expect(weekName(5, 'nfl')).toBe('Week 5')
    expect(weekName(19, 'nfl')).toBe('Wild Card')
    expect(weekName(19, 'ncaa')).toBe('Week 19')
    expect(recordText({ wins: 9, losses: 7, ties: 1 })).toBe('9-7-1')
    expect(recordText({ wins: 9, losses: 8, ties: 0 })).toBe('9-8')
  })

  it('opens and watches each league’s games under their own ids', () => {
    expect(gamePath(game(1, 0))).toBe('/games/$id')
    expect(gamePath(game(1, 0, 'nfl'))).toBe('/nfl/games/$id')
    expect(watchRequest(game(1, 0))).toEqual({ game_id: 7 })
    expect(watchRequest(game(1, 0, 'nfl'))).toEqual({ game_id: 7, league: 'nfl' })
  })

  it('reads a tie as one', () => {
    expect(winnerOf(game(20, 20, 'nfl'))).toBeNull()
    expect(resultFor(game(20, 20, 'nfl'), 'bears')).toEqual({ outcome: 'T', text: 'T 20–20 (OT)' })
    expect(resultFor(game(20, 17, 'nfl'), 'lions')?.outcome).toBe('L')
  })
})

describe('the menu', () => {
  it('has the league’s own tabs', () => {
    expect(navFor('ncaa')).toBe(NAV)
    expect(navFor('nfl').filter((n) => n.tab).map((n) => n.label)).toEqual(['Home', 'Roster', 'Schedule', 'Front office'])
    expect(NFL_NAV.some((n) => ['/recruiting', '/portal', '/finances'].includes(n.to))).toBe(false)
  })

  it('marks one page at a time', () => {
    const on = (path: string) => navFor('nfl').filter((n) => isActive(n.to, path, 'nfl')).map((n) => n.to)
    expect(on('/')).toEqual(['/'])
    expect(on('/nfl')).toEqual(['/nfl'])
    expect(on('/nfl/standings')).toEqual(['/nfl'])
    expect(on('/nfl/office')).toEqual(['/nfl/office'])
    expect(on('/nfl/market')).toEqual(['/nfl/office'])
    expect(on('/nfl/games/12')).toEqual(['/schedule'])
    expect(navFor('ncaa').filter((n) => isActive(n.to, '/nfl/games/12', 'ncaa')).map((n) => n.to)).toEqual(['/nfl'])
  })
})
