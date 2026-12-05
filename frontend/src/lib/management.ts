import type { PlanKey, PracticeOption } from '../api/types'

// Words for the management pages (M6): the game plan's sliders and what a setting means, practice
// focuses, money, morale, injuries and scheme fit.

export interface Slider {
  key: PlanKey
  side: 'offense' | 'defense'
  label: string
  low: string // what 0 means
  high: string // what 100 means
  bands: [string, string, string, string, string] // the tendency, from 0-20 up to 81-100
}

export const SLIDERS: readonly Slider[] = [
  {
    key: 'run_pass',
    side: 'offense',
    label: 'Run or pass',
    low: 'Run',
    high: 'Pass',
    bands: ['Runs the ball nearly every down.', 'Leans on the run game.', 'Balanced between run and pass.', 'Leans on the passing game.', 'Throws the ball nearly every down.'],
  },
  {
    key: 'tempo',
    side: 'offense',
    label: 'Tempo',
    low: 'Slow',
    high: 'No-huddle',
    bands: ['Huddles and runs the play clock down.', 'Takes its time between plays.', 'Plays at a normal pace.', 'Hurries to the line.', 'No-huddle: snaps as fast as it can.'],
  },
  {
    key: 'deep_shots',
    side: 'offense',
    label: 'Deep shots',
    low: 'Underneath',
    high: 'Downfield',
    bands: ['Almost never throws deep: takes what’s underneath.', 'Picks its spots for shots downfield.', 'Takes shots downfield now and then.', 'Looks deep often.', 'Throws deep whenever it can.'],
  },
  {
    key: 'fourth_down',
    side: 'offense',
    label: 'Fourth down',
    low: 'Punt',
    high: 'Go for it',
    bands: ['Punts or kicks unless it’s inches.', 'Goes for it only when it’s short.', 'Goes for it in the usual spots.', 'Goes for it more than most.', 'Goes for it almost every time.'],
  },
  {
    key: 'two_point',
    side: 'offense',
    label: 'Two-point tries',
    low: 'Kick',
    high: 'Go for two',
    bands: ['Kicks the extra point every time.', 'Goes for two only when the score demands it.', 'Goes for two when the chart says so.', 'Goes for two more than the chart says.', 'Goes for two almost every time.'],
  },
  {
    key: 'blitz_rate',
    side: 'defense',
    label: 'Blitz',
    low: 'Rush four',
    high: 'Send more',
    bands: ['Rushes four and drops seven.', 'Blitzes now and then.', 'Blitzes as often as most.', 'Blitzes a lot.', 'Sends extra rushers nearly every down.'],
  },
  {
    key: 'shell',
    side: 'defense',
    label: 'Safeties',
    low: 'One high',
    high: 'Two high',
    bands: ['Single-high nearly always (Cover 1 and 3).', 'Mostly single-high.', 'A mix of one- and two-high looks.', 'Mostly two-high.', 'Two-high nearly always (Cover 2, 4 and 6).'],
  },
  {
    key: 'man_zone',
    side: 'defense',
    label: 'Man or zone',
    low: 'Zone',
    high: 'Man',
    bands: ['Plays zone nearly every down.', 'Mostly zone.', 'A mix of man and zone.', 'Mostly man.', 'Plays man nearly every down.'],
  },
  {
    key: 'press',
    side: 'defense',
    label: 'Press',
    low: 'Off',
    high: 'Press',
    bands: ['Corners play off the receivers.', 'Corners press now and then.', 'Corners press as often as most.', 'Corners press often.', 'Corners press nearly every snap.'],
  },
]

/** A slider's tendency at a value: one line. */
export function tendency(slider: Slider, value: number): string {
  return slider.bands[Math.min(4, Math.max(0, Math.floor((value - 1) / 20)))]
}

/** US cents a year as money: "$1.82M", "$260K". */
export function money(cents: number): string {
  const dollars = cents / 100
  const sign = dollars < 0 ? '-' : ''
  const d = Math.abs(dollars)
  if (d >= 1_000_000) return `${sign}$${(d / 1_000_000).toFixed(2)}M`
  if (d >= 1_000) return `${sign}$${Math.round(d / 1_000)}K`
  return `${sign}$${Math.round(d)}`
}

/** A morale (0-100) in a word. */
export function moraleWord(morale: number): string {
  return morale >= 85 ? 'High' : morale >= 65 ? 'Good' : morale >= 45 ? 'Low' : 'Very low'
}

export function moraleColor(morale: number): string {
  return morale >= 65 ? 'var(--cc-good)' : morale >= 45 ? '#f59f00' : '#fa5252'
}

/** An injury in a few words: "Hamstring, out 3 games", "Knee, out for the season". */
export function injuryText(injury: string | null | undefined, weeks: number | undefined, seasonEnding: boolean | undefined): string | null {
  if (!injury) return null
  if (seasonEnding) return `${injury}, out for the season`
  const n = weeks ?? 0
  return n > 0 ? `${injury}, out ${n} ${n === 1 ? 'game' : 'games'}` : injury
}

/** A short tag for an injured player: "OUT 3", "OUT YR". */
export function injuryTag(weeks: number | undefined, seasonEnding: boolean | undefined): string {
  return seasonEnding ? 'Out for year' : `Out ${weeks ?? 0} wk`
}

/** How a playbook suits the roster, against the other playbooks on its side (the fits are sums of
 * z-scores: only their order and gaps mean anything). */
export function fitWord(fit: number, all: number[]): string {
  const best = Math.max(...all)
  if (fit >= best) return 'Best fit'
  if (best - fit <= 0.15) return 'Good fit'
  if (best - fit <= 0.35) return 'Fair fit'
  return 'Poor fit'
}

/** A bar's share for a fit: the worst playbook on its side at a sliver, the best full. */
export function fitShare(fit: number, all: number[]): number {
  const lo = Math.min(...all)
  const hi = Math.max(...all)
  return hi === lo ? 1 : 0.15 + (0.85 * (fit - lo)) / (hi - lo)
}

/** A player's fit (0-100) in a word. */
export function playerFitWord(fit: number): string {
  return fit >= 80 ? 'Great' : fit >= 65 ? 'Good' : fit >= 50 ? 'Fair' : 'Poor'
}

/** What a practice focus does, one line each. */
export function practiceEffects(o: PracticeOption): string[] {
  const lines: string[] = []
  const calls: [number, string][] = [
    [o.oc, 'offensive play-calling'],
    [o.dc, 'defensive play-calling'],
    [o.st, 'special teams'],
  ]
  for (const [n, what] of calls) if (n) lines.push(`${n > 0 ? '+' : '−'}${Math.abs(n)} ${what} in the next game`)
  const pct = (x: number) => `${Math.round(Math.abs(x - 1) * 100)}%`
  const same = (x: number) => Math.abs(x - 1) < 0.005
  const rest = [
    same(o.development) ? null : o.development >= 2 ? `Young players develop ${trim(o.development)}× as fast` : `Young players develop ${pct(o.development)} ${o.development > 1 ? 'faster' : 'slower'}`,
    same(o.injury) ? null : `Practice injuries ${pct(o.injury)} ${o.injury > 1 ? 'more' : 'less'} likely`,
    same(o.recovery) ? null : o.recovery < 1 ? `Injuries heal ${pct(o.recovery)} faster` : `Injuries take ${pct(o.recovery)} longer to heal`,
  ]
  for (const line of rest) if (line) lines.push(line)
  return lines.length ? lines : ['A normal week: no edges, no extra risk']
}

const trim = (x: number) => (Number.isInteger(x) ? String(x) : x.toFixed(1).replace(/\.0$/, ''))

/** A coach's rating name. */
export const SKILLS: Record<string, string> = {
  play_calling: 'Play-calling',
  development: 'Development',
  recruiting: 'Recruiting',
  discipline: 'Discipline',
}
