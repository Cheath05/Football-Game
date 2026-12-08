import { describe, expect, it } from 'vitest'

import type { LiveDecision } from '../../api/types'
import { reasonFor, sheetTitle } from './calls'

const d = (patch: Partial<LiveDecision>): LiveDecision => ({ snap: 1, kind: 'play', team: 'home', period: 1, clock: '10:00', need: ['offense'], ...patch })

describe('the play-call sheet', () => {
  it('titles the sheet with the situation', () => {
    expect(sheetTitle(d({ down: 3, distance: 7, yardline: 40, ball_on: 'UGA 40' }))).toBe('Your offense · 3rd & 7 · UGA 40')
    expect(sheetTitle(d({ down: 1, distance: 5, yardline: 95, ball_on: 'MTST 5', need: ['defense'] }))).toBe('Your defense · 1st & Goal · MTST 5')
  })

  it('gives the OC a plain reason', () => {
    expect(reasonFor(d({ down: 3, distance: 9 }), 'deep', [])).toBe('Needs 9: gets past the sticks')
    expect(reasonFor(d({ down: 3, distance: 1 }), 'run_inside', ['a loaded box'])).toMatch(/^Short yardage/)
    expect(reasonFor(d({ down: 1, distance: 10 }), 'play_action', ['the blitz'])).toBe('Off the run look on 1st down; good against the blitz')
  })
})
