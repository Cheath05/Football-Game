import { describe, expect, it } from 'vitest'

import type { Conference, TeamSummary } from '../api/types'
import { conferenceMatches, plain, searchTeams, teamMatcher } from './teamSearch'

const team = (key: string, school: string, abbr: string, nickname: string, prestige: number, aliases: string[] = []): TeamSummary => ({
  key,
  school,
  short_name: school,
  nickname,
  abbr,
  colors: ['#000000', '#ffffff'],
  rating: null,
  fcs_rating: null,
  players: 0,
  prestige,
  aliases,
})

const conference = (key: string, level: 'FBS' | 'FCS', teams: TeamSummary[]): Conference => ({
  key,
  name: key,
  short_name: key,
  level,
  tier: level === 'FBS' ? 'P4' : 'FCS',
  teams,
})

const WORLD = [
  conference('big-ten', 'FBS', [team('ohio-state', 'Ohio State', 'OSU', 'Buckeyes', 95, ['osu', 'tosu']), team('oregon-state', 'Oregon State', 'ORST', 'Beavers', 55, ['osu'])]),
  conference('big-12', 'FBS', [team('oklahoma-state', 'Oklahoma State', 'OKST', 'Cowboys', 60, ['osu'])]),
  conference('sec', 'FBS', [team('alabama', 'Alabama', 'BAMA', 'Crimson Tide', 95, ['bama']), team('texas-am', 'Texas A&M', 'TAMU', 'Aggies', 80), team('missouri', 'Missouri', 'MIZ', 'Tigers', 60)]),
  conference('swac', 'FCS', [team('alabama-state', 'Alabama State', 'ALST', 'Hornets', 30), team('florida-am', 'Florida A&M', 'FAMU', 'Rattlers', 35)]),
]

const keys = (query: string) => searchTeams(WORLD, query).map((e) => e.team.key)

describe('the team search', () => {
  it('ignores case, accents and punctuation', () => {
    expect(plain('  Texas A&M ')).toBe('texas am')
    expect(plain('San José State')).toBe('san jose state')
    expect(keys('a&m').slice(0, 2)).toEqual(['texas-am', 'florida-am']) // then "alabama", which has "am" inside
    expect(keys('TEXASAM')).toEqual(['texas-am'])
  })

  it('finds every school a nickname belongs to, the best programs first', () => {
    expect(keys('osu')).toEqual(['ohio-state', 'oklahoma-state', 'oregon-state'])
    expect(keys('bama')[0]).toBe('alabama')
  })

  it('puts an exact name first, then a start, then anywhere; FBS before FCS', () => {
    expect(keys('alabama')).toEqual(['alabama', 'alabama-state'])
    expect(keys('tide')).toEqual(['alabama'])
    expect(keys('zzz')).toEqual([])
    expect(keys('  ')).toEqual([])
    expect(searchTeams(WORLD, 'state', 2)).toHaveLength(2)
  })

  it('narrows a list by the same names', () => {
    const matches = teamMatcher('osu')
    expect(WORLD.flatMap((c) => c.teams).filter(matches).map((t) => t.key)).toEqual(['ohio-state', 'oregon-state', 'oklahoma-state'])
  })

  it('finds NFL clubs by name and nickname, college teams first only on a tie', () => {
    const nfl: Conference = {
      key: 'afc',
      name: 'American Football Conference',
      short_name: 'AFC',
      level: 'NFL',
      tier: 'NFL',
      teams: [team('kansas-city-chiefs', 'Kansas City', 'KC', 'Chiefs', 90, ['chiefs', 'kc']), team('miami-dolphins', 'Miami', 'MIA', 'Dolphins', 70, ['fins'])],
    }
    const miami = conference('acc', 'FBS', [team('miami', 'Miami', 'MIA', 'Hurricanes', 60, ['the u'])])
    const world = [...WORLD, miami, nfl]
    const find = (query: string) => searchTeams(world, query).map((e) => e.team.key)
    expect(find('chiefs')).toEqual(['kansas-city-chiefs'])
    expect(find('KC')).toEqual(['kansas-city-chiefs'])
    expect(find('dolphins')).toEqual(['miami-dolphins'])
    expect(find('miami')).toEqual(['miami', 'miami-dolphins']) // a tie: the college team first, though weaker
    expect(find('kansas')[0]).toBe('kansas-city-chiefs')
  })

  it('finds a conference by its name or abbreviation', () => {
    const big10 = { key: 'big-ten', short_name: 'Big Ten', name: 'Big Ten Conference', aliases: ['b1g', 'big 10'] }
    expect(conferenceMatches(big10, 'B1G')).toBe(true)
    expect(conferenceMatches(big10, 'big 10')).toBe(true)
    expect(conferenceMatches(big10, 'conference')).toBe(true)
    expect(conferenceMatches(big10, 'sec')).toBe(false)
    expect(conferenceMatches(big10, '')).toBe(true)
  })
})
