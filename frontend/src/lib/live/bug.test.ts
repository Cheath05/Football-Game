import { describe, expect, it } from 'vitest'

import { isTwoMinuteWarning, periodText, snapText, timeoutSlots } from './bug'

describe('the scorebug', () => {
  it('names the period, overtimes included', () => {
    expect([1, 4, 5, 6].map((period) => periodText({ period }))).toEqual(['Q1', 'Q4', 'OT', '2OT'])
  })
  it('names the coming snap', () => {
    expect(snapText({ down: 3, distance: 7, yardline: 40, phase: 'down' })).toBe('3rd & 7')
    expect(snapText({ down: null, distance: null, yardline: 35, phase: 'kickoff' })).toBe('Kickoff')
    expect(snapText({ down: null, distance: null, yardline: 98, phase: 'try' })).toBe('Try')
    expect(snapText({ down: null, distance: null, yardline: 50 })).toBeNull()
  })
  it('shows the timeouts a team can have: two in the NFL’s regular-season overtime', () => {
    expect(timeoutSlots({})).toHaveLength(3)
    expect(timeoutSlots({ overtime: { had: { home: true, away: false }, note: '', timeouts: 2 } })).toHaveLength(2)
  })
  it('knows the two-minute warning from a team’s timeout', () => {
    expect(isTwoMinuteWarning({ kind: 'timeout', text: 'Two-minute warning' })).toBe(true)
    expect(isTwoMinuteWarning({ kind: 'timeout', text: 'Timeout, KC' })).toBe(false)
  })
})
