import type { RosterPlayer } from '../api/types'
import { potentialKey } from './potential'

// The roster's filters and sorts (/roster and /teams/$key, kept in the address): a position, a
// class, a potential tier and, for the user's own team, who's leaving after this season.

export const CLASSES = ['Fr', 'So', 'Jr', 'Sr', '5th'] as const

export type RosterSort = 'position' | 'overall' | 'potential' | 'class'

export interface RosterFilters {
  pos?: string // a position key ("QB")
  cls?: string // a class label ("Jr")
  pot?: string // a potential tier's key ("elite")
  leaving?: boolean
}

type Leaver = Pick<RosterPlayer, 'seasons_left' | 'draft_watch'>

/** Why he leaves after this season, or null: his eligibility runs out (5-in-5: this is his last
 * season) or he's likely to declare early for the NFL Draft, or has (the draft watch). */
export function leavingWhy(p: Leaver): string | null {
  if (p.draft_watch === 'declared') return 'Declared for the NFL Draft'
  if (p.seasons_left !== undefined && p.seasons_left <= 1) return 'Last season of eligibility'
  if (p.draft_watch === 'likely') return 'Likely to declare for the NFL Draft'
  return null
}

export const leavingAfterSeason = (p: Leaver): boolean => leavingWhy(p) !== null

/** The players who pass every filter that's set, in the order given. */
export function filterRoster<T extends RosterPlayer>(players: readonly T[], f: RosterFilters): T[] {
  return players.filter(
    (p) =>
      (!f.pos || p.position === f.pos) &&
      (!f.cls || p.class_label === f.cls) &&
      (!f.pot || p.potential?.tier === f.pot) &&
      (!f.leaving || leavingAfterSeason(p)),
  )
}

/** How many filters are set (the Clear button's count). */
export const filterCount = (f: RosterFilters): number => [f.pos, f.cls, f.pot, f.leaving].filter(Boolean).length

const byName = (a: RosterPlayer, b: RosterPlayer) => a.last_name.localeCompare(b.last_name) || a.first_name.localeCompare(b.first_name) || a.id - b.id

/** The players sorted: by overall or potential (best first), or by class (oldest first, then the
 * best). ``position`` keeps them as given (grouped by position): null. */
export function sortRoster<T extends RosterPlayer>(players: readonly T[], sort: RosterSort): T[] | null {
  if (sort === 'position') return null
  const value = (p: RosterPlayer) => (sort === 'overall' ? p.overall : sort === 'potential' ? potentialKey(p.potential) : p.class_year)
  return [...players].sort((a, b) => value(b) - value(a) || b.overall - a.overall || byName(a, b))
}
