import type { Conference, TeamSummary } from '../api/types'

// Finding a team by what it's called: the teams page's search and the exhibition's team picker.

/** Lower case, without accents or punctuation: "Texas A&M" → "texas am", so "a&m" and "am" both find
 * it. */
export function plain(text: string): string {
  return text
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9 ]+/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

/** Whether a team answers to ``query``: its school, short name, nickname or abbreviation. */
export function teamMatcher(query: string): (team: TeamSummary) => boolean {
  const needle = plain(query)
  if (!needle) return () => true
  return (t) => [t.school, t.short_name, t.nickname, t.abbr, `${t.school} ${t.nickname}`].some((s) => plain(s).includes(needle))
}

export interface TeamEntry {
  team: TeamSummary
  conference: Conference
}

export type TeamIndex = ReadonlyMap<string, TeamEntry>

/** Every team in the world by its key, with its conference. */
export function teamIndex(conferences: readonly Conference[]): TeamIndex {
  return new Map(conferences.flatMap((conference) => conference.teams.map((team) => [team.key, { team, conference }] as const)))
}
