import { describe, expect, it } from 'vitest'

import { clockText, gameAfter, parseClock, playAfter, type ClockBase } from './clock'

describe('the clocks between snaps', () => {
  const base = (mode: ClockBase['mode']): ClockBase => ({ seconds: 600, playClock: 40, mode, readyDelay: 7 })

  it('reads and writes the game clock', () => {
    expect(parseClock('12:34')).toBe(754)
    expect(parseClock(null)).toBeNull()
    expect(clockText(754)).toBe('12:34')
    expect(clockText(0.2)).toBe('0:01') // 0:00 only when it's out
    expect(clockText(-3)).toBe('0:00')
  })

  it('runs the game clock with the play clock, from the ready-for-play, or not at all', () => {
    expect(gameAfter(base('running'), 30)).toBe(570)
    expect(gameAfter(base('ready'), 30)).toBe(577)
    expect(gameAfter(base('ready'), 5)).toBe(600)
    expect(gameAfter(base('stopped'), 30)).toBe(600)
    expect(gameAfter({ ...base('running'), seconds: null }, 30)).toBeNull()
    expect(playAfter(base('running'), 30)).toBe(10)
    expect(playAfter(base('running'), 45)).toBe(0)
  })
})

describe('the two-minute warning', () => {
  const base = { seconds: 128, playClock: 40, mode: 'running', readyDelay: 7 } as const
  it('holds a running clock at 2:00', () => {
    expect(gameAfter({ ...base, stopAt: 120 }, 30)).toBe(120)
    expect(gameAfter({ ...base, stopAt: 120 }, 5)).toBe(123)
    expect(gameAfter({ ...base, stopAt: null }, 30)).toBe(98)
  })
})
