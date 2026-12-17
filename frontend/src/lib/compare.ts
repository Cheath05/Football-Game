import type { CompareSide, StatTotals } from '../api/types'

// Comparing two people side by side (/compare?a=p12&b=r34): who is better on each line, honest about
// scouting. A recruit's overall and potential are ranges, so one side is better only when the ranges
// don't overlap; his ratings stay hidden.

export const playerRef = (id: number) => `p${id}`
export const recruitRef = (id: number) => `r${id}`

export type Side = 'a' | 'b'

/** Which side is better (``higher``: the bigger number), or null: a tie, a missing value, or ranges
 * that overlap (scouting can't tell them apart). A number is a range of one. */
export function better(a: number | readonly [number, number] | null | undefined, b: number | readonly [number, number] | null | undefined, higher = true): Side | null {
  if (a === null || a === undefined || b === null || b === undefined) return null
  const [aLow, aHigh] = typeof a === 'number' ? [a, a] : a
  const [bLow, bHigh] = typeof b === 'number' ? [b, b] : b
  if (aLow > bHigh) return higher ? 'a' : 'b'
  if (bLow > aHigh) return higher ? 'b' : 'a'
  return null
}

/** "78", or a scouted range: "70-78". */
export const rangeText = ([low, high]: readonly [number, number]) => (low === high ? String(low) : `${low}-${high}`)

/** His potential as the game shows it: "84" (the staff's estimate) or "78-86" (scouted). */
export function potentialRange(p: CompareSide['potential']): [number, number] | null {
  if (!p) return null
  return p.own ? [p.value, p.value] : [p.low, p.high]
}

/** "3 seasons left" (counting this one), or a recruit's "Class of 2027". */
export function eligibility(s: CompareSide): string {
  if (s.kind === 'recruit') return s.class_year ? `Class of ${s.class_year}` : 'Recruit'
  const left = s.seasons_left ?? 0
  return left > 0 ? `${left} ${left === 1 ? 'season' : 'seasons'} left` : 'Out of eligibility'
}

export interface StatRow {
  key: string
  label: string
  value: (stats: StatTotals, games: number) => number | null
  text?: (n: number) => string
  lower?: boolean // fewer is better (interceptions thrown)
}

const v = (s: StatTotals, group: string, field: string) => s[group]?.[field] ?? 0
const per = (num: number, den: number) => (den > 0 ? num / den : null)
const oneDp = (n: number) => n.toFixed(1)
const pct = (n: number) => `${(n * 100).toFixed(1)}%`

const ROWS: Record<string, StatRow> = {
  pass_yds: { key: 'pass_yds', label: 'Pass yards', value: (s) => v(s, 'passing', 'yds') },
  pass_td: { key: 'pass_td', label: 'Pass TD', value: (s) => v(s, 'passing', 'td') },
  pass_int: { key: 'pass_int', label: 'INT thrown', value: (s) => v(s, 'passing', 'int'), lower: true },
  comp: { key: 'comp', label: 'Comp %', value: (s) => per(v(s, 'passing', 'comp'), v(s, 'passing', 'att')), text: pct },
  rush_yds: { key: 'rush_yds', label: 'Rush yards', value: (s) => v(s, 'rushing', 'yds') },
  rush_avg: { key: 'rush_avg', label: 'Yards/carry', value: (s) => per(v(s, 'rushing', 'yds'), v(s, 'rushing', 'car')), text: oneDp },
  rush_td: { key: 'rush_td', label: 'Rush TD', value: (s) => v(s, 'rushing', 'td') },
  rec: { key: 'rec', label: 'Catches', value: (s) => v(s, 'receiving', 'rec') },
  rec_yds: { key: 'rec_yds', label: 'Rec yards', value: (s) => v(s, 'receiving', 'yds') },
  rec_td: { key: 'rec_td', label: 'Rec TD', value: (s) => v(s, 'receiving', 'td') },
  tkl: { key: 'tkl', label: 'Tackles', value: (s) => v(s, 'defense', 'tkl'), text: oneDp },
  tfl: { key: 'tfl', label: 'For loss', value: (s) => v(s, 'defense', 'tfl'), text: oneDp },
  sacks: { key: 'sacks', label: 'Sacks', value: (s) => v(s, 'defense', 'sacks'), text: oneDp },
  def_int: { key: 'def_int', label: 'Interceptions', value: (s) => v(s, 'defense', 'int') },
  pd: { key: 'pd', label: 'Passes defended', value: (s) => v(s, 'defense', 'pd') },
  fgm: { key: 'fgm', label: 'Field goals', value: (s) => v(s, 'kicking', 'fgm') },
  fg_pct: { key: 'fg_pct', label: 'FG %', value: (s) => per(v(s, 'kicking', 'fgm'), v(s, 'kicking', 'fga')), text: pct },
  punts: { key: 'punts', label: 'Punts', value: (s) => v(s, 'punting', 'punts') },
  punt_avg: { key: 'punt_avg', label: 'Yards/punt', value: (s) => per(v(s, 'punting', 'yds'), v(s, 'punting', 'punts')), text: oneDp },
  in20: { key: 'in20', label: 'Inside 20', value: (s) => v(s, 'punting', 'in20') },
}

const DEFENSE = ['tkl', 'tfl', 'sacks', 'def_int', 'pd']
const BY_POSITION: Record<string, string[]> = {
  QB: ['pass_yds', 'pass_td', 'pass_int', 'comp', 'rush_yds'],
  RB: ['rush_yds', 'rush_avg', 'rush_td', 'rec_yds'],
  FB: ['rush_yds', 'rush_td', 'rec_yds'],
  WR: ['rec', 'rec_yds', 'rec_td'],
  TE: ['rec', 'rec_yds', 'rec_td'],
  EDGE: DEFENSE,
  DT: DEFENSE,
  LB: DEFENSE,
  CB: DEFENSE,
  S: DEFENSE,
  K: ['fgm', 'fg_pct'],
  P: ['punts', 'punt_avg', 'in20'],
}

/** The season stats compared: the first position's key lines, then the second's not already there. */
export function statRows(...positions: string[]): StatRow[] {
  const keys: string[] = []
  for (const position of positions) for (const k of BY_POSITION[position] ?? []) if (!keys.includes(k)) keys.push(k)
  return keys.map((k) => ROWS[k])
}
