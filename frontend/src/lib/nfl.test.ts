import { describe, expect, it } from 'vitest'

import type { Conference, TeamSummary } from '../api/types'
import { divisionCards, experience, experienceWords, isPro, levelFrom, levelParam } from './nfl'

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
