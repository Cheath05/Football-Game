import type { Conference, TeamSummary } from '../api/types'

// Finding a team by what it's called: the teams page's search, the exhibition's team picker and the
// header's team search; and a conference by its name or abbreviation (the conference pickers).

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

/** Everything a team answers to: its school, short name, nickname, abbreviation and what fans call
 * it (the server's aliases: "osu", "bama"). */
function teamNames(t: TeamSummary): string[] {
  return [t.school, t.short_name, t.nickname, t.abbr, `${t.school} ${t.nickname}`, ...(t.aliases ?? [])]
}

/** How well ``name`` answers to ``needle`` (both plain): 0 exactly, 1 at the start of a word, 2
 * somewhere inside, null not at all. Spaces don't count ("texasam" finds "Texas A&M"). */
function closeness(name: string, needle: string): number | null {
  const p = plain(name)
  if (!p) return null
  const tight = needle.replace(/ /g, '')
  if (p === needle || p.replace(/ /g, '') === tight) return 0
  if (p.startsWith(needle) || p.includes(` ${needle}`)) return 1
  if (p.includes(needle) || p.replace(/ /g, '').includes(tight)) return 2
  return null
}

/** Whether a team answers to ``query``: its school, short name, nickname, abbreviation or aliases. */
export function teamMatcher(query: string): (team: TeamSummary) => boolean {
  const needle = plain(query)
  if (!needle) return () => true
  return (t) => teamNames(t).some((s) => closeness(s, needle) !== null)
}

const LEVEL_ORDER: Record<string, number> = { FBS: 0, FCS: 1, NFL: 2 }

export interface TeamEntry {
  team: TeamSummary
  conference: Conference
}

export type TeamIndex = ReadonlyMap<string, TeamEntry>

/** Every team in the world by its key, with its conference. */
export function teamIndex(conferences: readonly Conference[]): TeamIndex {
  return new Map(conferences.flatMap((conference) => conference.teams.map((team) => [team.key, { team, conference }] as const)))
}

/** The teams (FBS, FCS and the NFL's) that answer to ``query``, best first: an exact name or alias
 * ("osu" is Ohio State, Oklahoma State and Oregon State), then a name that starts with it, then one
 * that has it anywhere; among equals FBS first, then FCS, then the NFL ("miami" is the Hurricanes
 * before the Dolphins; "chiefs" only the Chiefs), then the stronger program. At most ``limit``. */
export function searchTeams(conferences: readonly Conference[], query: string, limit = 8): TeamEntry[] {
  const needle = plain(query)
  if (!needle) return []
  const found: { entry: TeamEntry; score: number }[] = []
  for (const conference of conferences) {
    for (const team of conference.teams) {
      let score: number | null = null
      for (const name of teamNames(team)) {
        const c = closeness(name, needle)
        if (c !== null && (score === null || c < score)) score = c
      }
      if (score !== null) found.push({ entry: { team, conference }, score })
    }
  }
  const level = (e: TeamEntry) => LEVEL_ORDER[e.conference.level] ?? LEVEL_ORDER.NFL
  return found
    .sort((a, b) => a.score - b.score || level(a.entry) - level(b.entry) || (b.entry.team.prestige ?? 0) - (a.entry.team.prestige ?? 0) || a.entry.team.school.localeCompare(b.entry.team.school))
    .slice(0, limit)
    .map((f) => f.entry)
}

/** A conference to pick: its key and names, as the pages have them. */
export interface ConferenceOption {
  key: string
  short_name: string // "Big Ten"
  name?: string // "Big Ten Conference"
  aliases?: readonly string[] // "b1g"
}

/** Whether a conference answers to ``query``: its name, short name or abbreviation ("b1g", "mwc"). */
export function conferenceMatches(c: ConferenceOption, query: string): boolean {
  const needle = plain(query)
  if (!needle) return true
  return [c.short_name, c.name ?? '', ...(c.aliases ?? [])].some((s) => closeness(s, needle) !== null)
}
