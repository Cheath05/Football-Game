import { describe, expect, it } from 'vitest'

import type { Conference, TeamSummary } from '../api/types'
import type { NflGame } from '../api/nfl'
import { bestFirst, bracketColumns, clinchMark, clubName, divisionCards, dollars, experience, experienceWords, isPro, levelFrom, levelParam, nflNotes, nflWinner, pctText, placeName, powerMove, slotTag } from './nfl'

const team = (key: string, division: string | null): TeamSummary => ({
  key,
  school: key,
  short_name: key,
  nickname: key,
  abbr: key.toUpperCase(),
  colors: ['#000000', '#ffffff'],
  rating: null,
  fcs_rating: null,
  players: 69,
  division,
})

const conf = (key: string, teams: TeamSummary[]): Conference => ({ key, name: key.toUpperCase(), short_name: key.toUpperCase(), level: 'NFL', tier: 'NFL', teams })

describe('the /world level in the address', () => {
  it('reads and writes each league', () => {
    expect(levelFrom(undefined)).toBe('FBS')
    expect(levelFrom('fcs')).toBe('FCS')
    expect(levelFrom('nfl')).toBe('NFL')
    expect(levelFrom('nope')).toBe('FBS')
    expect(levelParam('FBS')).toBeUndefined()
    expect(levelParam('FCS')).toBe('fcs')
    expect(levelParam('NFL')).toBe('nfl')
  })
})

describe('divisionCards', () => {
  it('makes a card per division, East to West, keeping the conference and the teams’ order', () => {
    const afc = conf('afc', [team('kc', 'AFC West'), team('buf', 'AFC East'), team('den', 'AFC West'), team('bal', 'AFC North'), team('hou', 'AFC South')])
    const nfc = conf('nfc', [team('phi', 'NFC East')])
    const cards = divisionCards([afc, nfc])
    expect(cards.map((c) => c.short_name)).toEqual(['AFC East', 'AFC North', 'AFC South', 'AFC West', 'NFC East'])
    expect(cards.map((c) => c.key)).toEqual(['afc', 'afc', 'afc', 'afc', 'nfc'])
    expect(cards[3].teams.map((t) => t.key)).toEqual(['kc', 'den'])
    expect(cards[0].name).toBe('AFC')
  })

  it('keeps a team without a division under its conference', () => {
    expect(divisionCards([conf('afc', [team('x', null)])]).map((c) => c.short_name)).toEqual(['AFC'])
  })
})

describe('a pro’s experience', () => {
  it('shows rookies as R and counts seasons in words', () => {
    expect(experience(0)).toBe('R')
    expect(experience(9)).toBe('9')
    expect(experience(null)).toBe('–')
    expect(experienceWords(0)).toBe('Rookie')
    expect(experienceWords(1)).toBe('2nd season')
    expect(experienceWords(2)).toBe('3rd season')
    expect(experienceWords(10)).toBe('11th season')
    expect(experienceWords(20)).toBe('21st season')
  })

  it('tells a pro from a college player', () => {
    expect(isPro({ years_pro: 0 })).toBe(true)
    expect(isPro({ years_pro: null })).toBe(false)
    expect(isPro({})).toBe(false)
  })
})

describe('the NFL season', () => {
  const game = (home: number | null, away: number | null, status = 'final') => ({ status, home: { score: home }, away: { score: away } })

  it('knows a tie from a win', () => {
    expect(nflWinner(game(20, 17))).toBe('home')
    expect(nflWinner(game(10, 24))).toBe('away')
    expect(nflWinner(game(23, 23))).toBe('tie')
    expect(nflWinner(game(null, null, 'scheduled'))).toBeNull()
  })

  it('writes the standings as the NFL does', () => {
    expect(pctText(0.647)).toBe('.647')
    expect(pctText(1)).toBe('1.000')
    expect(pctText(0)).toBe('.000')
    expect(clinchMark('division')).toBe('z')
    expect(clinchMark('playoffs')).toBe('x')
    expect(clinchMark(null)).toBe('')
    expect(powerMove(3, 6)).toBe('▲3')
    expect(powerMove(7, 5)).toBe('▼2')
    expect(powerMove(1, 1)).toBe('')
    expect(powerMove(4, null)).toBe('')
  })

  it('notes division games and neutral sites', () => {
    expect(nflNotes({ kind: 'regular', division_game: true, neutral: false, site: null })).toEqual(['Division'])
    expect(nflNotes({ kind: 'playoff', division_game: true, neutral: true, site: 'SoFi Stadium' })).toEqual(['At SoFi Stadium'])
  })

  it('splits a round by conference', () => {
    const g = (conference: string) => ({ home: { conference } }) as unknown as NflGame
    const round = { key: 'wild-card', name: 'Wild Card', dates: [], games: [g('nfc'), g('afc'), g('afc')] }
    expect(bracketColumns(round).map((c) => [c.conference, c.games.length])).toEqual([
      ['afc', 2],
      ['nfc', 1],
    ])
    expect(bracketColumns({ ...round, key: 'super-bowl', games: [g('nfc')] }).map((c) => c.conference)).toEqual(['nfl'])
  })
})

describe('the front office', () => {
  it('writes money short', () => {
    expect(dollars(14_249_000)).toBe('$14.2M')
    expect(dollars(885_000)).toBe('$885K')
    expect(dollars(999_600)).toBe('$1.0M')
    expect(dollars(0)).toBe('$0K')
    expect(dollars(-3_500_000)).toBe('−$3.5M')
  })
  it('names a club in full and marks who isn’t on the active roster', () => {
    expect(clubName({ school: 'New York', nickname: 'Giants' })).toBe('New York Giants')
    expect(slotTag('practice')).toBe('PS')
    expect(slotTag('reserve')).toBe('IR')
    expect(slotTag('active')).toBe('')
    expect(slotTag(undefined)).toBe('')
  })
})

describe('the game of the week', () => {
  it('comes first, the rest in order', () => {
    const games = [1, 2, 3].map((game_id) => ({ game_id }))
    expect(bestFirst(games, 3).map((g) => g.game_id)).toEqual([3, 1, 2])
    expect(bestFirst(games, null)).toEqual(games)
  })
})

describe('a team in a list', () => {
  it('has its nickname where two teams share the city', () => {
    expect(placeName({ school: 'Los Angeles', nickname: 'Rams', level: 'NFL' })).toBe('LA Rams')
    expect(placeName({ school: 'New York', nickname: 'Jets', level: 'NFL' })).toBe('NY Jets')
    expect(placeName({ school: 'Buffalo', nickname: 'Bills', level: 'NFL' })).toBe('Buffalo')
    expect(placeName({ school: 'Buffalo', nickname: 'Bulls', level: 'FBS' })).toBe('Buffalo')
  })
})
