// The NFL's pages (docs/NFL.md, N1): its teams by division, and a pro's age, experience and
// college where a college player shows his class.
import type { Conference, Level } from '../api/types'

/** Shown where a page would otherwise be empty for the NFL (no schedule, no stats yet). */
export const NFL_LATER = 'The NFL season arrives in a later update.'

/** The /world address's level (`?level=fcs`, `?level=nfl`) as a Level; FBS by default. */
export function levelFrom(param: string | undefined): Level {
  return param === 'fcs' ? 'FCS' : param === 'nfl' ? 'NFL' : 'FBS'
}

/** A Level as the /world address writes it (FBS is the default, so it writes nothing). */
export function levelParam(level: Level): 'fcs' | 'nfl' | undefined {
  return level === 'FCS' ? 'fcs' : level === 'NFL' ? 'nfl' : undefined
}

const DIVISION_ORDER = ['East', 'North', 'South', 'West']

/** The NFL's conferences as cards, one per division ("AFC East"), in the conferences' order and
 * then East, North, South, West; each keeps its conference's key (so the picker's AFC or NFC
 * shows that conference's four divisions) and its teams' order (strongest first). */
export function divisionCards(conferences: readonly Conference[]): Conference[] {
  const out: Conference[] = []
  for (const conf of conferences) {
    const groups = new Map<string, Conference['teams']>()
    for (const team of conf.teams) {
      const name = team.division ?? conf.short_name
      groups.set(name, [...(groups.get(name) ?? []), team])
    }
    const names = [...groups.keys()].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b))
    for (const name of names) out.push({ ...conf, short_name: name, teams: groups.get(name) ?? [] })
  }
  return out
}

function rank(division: string): number {
  const at = DIVISION_ORDER.findIndex((d) => division.endsWith(d))
  return at < 0 ? DIVISION_ORDER.length : at
}

/** A pro's experience as a roster shows it: "R" for a rookie, else his seasons in the league. */
export function experience(yearsPro: number | null | undefined): string {
  if (yearsPro === null || yearsPro === undefined) return '–'
  return yearsPro <= 0 ? 'R' : String(yearsPro)
}

/** A pro's experience in words: "Rookie", "2nd season", "10th season". */
export function experienceWords(yearsPro: number): string {
  if (yearsPro <= 0) return 'Rookie'
  return `${ordinal(yearsPro + 1)} season`
}

function ordinal(n: number): string {
  const tens = n % 100
  const suffix = tens >= 11 && tens <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th'
  return `${n}${suffix}`
}

/** Whether a roster or player is a pro's (the server sends years_pro only for pros). */
export function isPro(p: { years_pro?: number | null }): boolean {
  return p.years_pro !== null && p.years_pro !== undefined
}
