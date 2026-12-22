import { describe, expect, it } from 'vitest'

import { contrast } from '../teamColors'
import { teamLooks } from './draw'
import { distance } from './pixel/palette'

const RAVENS: [string, string] = ['#241773', '#9e7c0c']
const TEXANS: [string, string] = ['#03202f', '#a71930']
const CHIEFS: [string, string] = ['#e31837', '#ffb81c']

const BEARS: [string, string] = ['#0b162a', '#c83803']
const BRONCOS: [string, string] = ['#fb4f14', '#002244']

describe('the overhead view’s colours', () => {
  it('tells two dark teams apart', () => {
    const { offense, defense } = teamLooks({ offense: RAVENS, defense: TEXANS, home: 'offense' })
    expect(contrast(offense.fill, defense.fill)).toBeGreaterThanOrEqual(1.4)
  })
  it('keeps each team’s colour when the ball changes hands', () => {
    const before = teamLooks({ offense: RAVENS, defense: TEXANS, home: 'offense' })
    const after = teamLooks({ offense: TEXANS, defense: RAVENS, home: 'defense' })
    expect(after.defense).toEqual(before.offense)
    expect(after.offense).toEqual(before.defense)
  })
  it('tells a team from itself', () => {
    const { offense, defense } = teamLooks({ offense: CHIEFS, defense: CHIEFS, home: 'defense' })
    expect(contrast(offense.fill, defense.fill)).toBeGreaterThanOrEqual(1.4)
  })
  it('doesn’t put two orange teams on the field', () => {
    const { offense, defense } = teamLooks({ offense: BRONCOS, defense: BEARS, home: 'defense' })
    expect(distance(offense.fill, defense.fill)).toBeGreaterThanOrEqual(200)
    expect(distance(offense.fill, defense.helmet)).toBeGreaterThanOrEqual(200) // nor the same two colours, swapped
  })
  it('tells every pair of these teams apart, on the grass', () => {
    const all: [string, string][] = [RAVENS, TEXANS, CHIEFS, BEARS, BRONCOS, ['#000000', '#a5acaf'], ['#002244', '#69be28'], ['#203731', '#ffb612'], ['#125740', '#ffffff'], ['#d3bc8d', '#101820'], ['#003594', '#869397'], ['#ffb612', '#101820']]
    for (const offense of all) for (const defense of all) {
      const looks = teamLooks({ offense, defense, home: 'defense' })
      expect(distance(looks.offense.fill, looks.defense.fill)).toBeGreaterThanOrEqual(200)
      expect(contrast(looks.offense.fill, looks.defense.fill)).toBeGreaterThanOrEqual(1.4)
      expect(contrast(looks.offense.fill, '#1d4a2c')).toBeGreaterThanOrEqual(1.3)
    }
  })
})
