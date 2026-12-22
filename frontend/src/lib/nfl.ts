// The NFL's pages (docs/NFL.md, N1 and N2b): its teams by division, a pro's age, experience and
// college where a college player shows his class, and the season's results, standings and bracket.
import type { NflGame, NflPlayoffsOut } from '../api/nfl'
import type { Conference, Level, Side } from '../api/types'

/** The NFL pages' tabs, as /nfl/… addresses. */
export const NFL_TABS = [
  { to: '/nfl', label: 'Scores' },
  { to: '/nfl/standings', label: 'Standings' },
  { to: '/nfl/playoffs', label: 'Playoffs' },
  { to: '/nfl/awards', label: 'Awards' },
  { to: '/nfl/transactions', label: 'Moves' },
  { to: '/nfl/free-agents', label: 'Free agents' },
  { to: '/nfl/draft', label: 'Draft' },
  { to: '/nfl/former', label: 'Your players' },
] as const

/** A final NFL game's winner, "tie" when it ended level (regular-season games can), or null while
 * it is to come. */
export function nflWinner(game: { status: string; home: { score: number | null }; away: { score: number | null } }): Side | 'tie' | null {
  if (game.status !== 'final' || game.home.score === null || game.away.score === null) return null
  if (game.home.score === game.away.score) return 'tie'
  return game.home.score > game.away.score ? 'home' : 'away'
}

const SHARED: Record<string, string> = { 'Los Angeles': 'LA', 'New York': 'NY' }

/** A team's name in a list: its school or city, but "LA Rams" and "NY Jets" where two NFL teams share
 * the city. */
export function placeName(team: { school: string; nickname?: string; level?: Level }): string {
  const city = team.level === 'NFL' ? SHARED[team.school] : undefined
  return city && team.nickname ? `${city} ${team.nickname}` : team.school
}

/** A week's games with the game of the week first, the rest as they came. */
export function bestFirst<T extends { game_id: number }>(games: readonly T[], best: number | null): T[] {
  return [...games.filter((g) => g.game_id === best), ...games.filter((g) => g.game_id !== best)]
}

/** A game's notes under its teams: a division game, a neutral site (with its stadium). */
export function nflNotes(game: Pick<NflGame, 'division_game' | 'neutral' | 'site' | 'kind'>): string[] {
  const out: string[] = []
  if (game.kind === 'regular' && game.division_game) out.push('Division')
  if (game.neutral) out.push(game.site ? `At ${game.site}` : 'Neutral site')
  return out
}

/** The standings' mark for a clinch: z a division title, x a playoff spot. */
export function clinchMark(clinched: string | null | undefined): '' | 'x' | 'z' {
  return clinched === 'division' ? 'z' : clinched === 'playoffs' ? 'x' : ''
}

/** A winning percentage as the NFL prints it: .647, 1.000. */
export function pctText(pct: number): string {
  const s = pct.toFixed(3)
  return s.startsWith('0') ? s.slice(1) : s
}

/** A round's games by conference for the bracket (AFC, NFC, then the Super Bowl's own column). */
export function bracketColumns(round: NflPlayoffsOut['rounds'][number]): { conference: string; games: NflGame[] }[] {
  const by = new Map<string, NflGame[]>()
  for (const game of round.games) {
    const conf = round.key === 'super-bowl' ? 'nfl' : game.home.conference
    by.set(conf, [...(by.get(conf) ?? []), game])
  }
  return ['afc', 'nfc', 'nfl'].filter((c) => by.has(c)).map((conference) => ({ conference, games: by.get(conference) ?? [] }))
}

/** A power-rankings move since last week: "▲3", "▼1", or "" (new or unchanged). */
export function powerMove(rank: number, previous: number | null): string {
  if (previous === null || previous === rank) return ''
  return previous > rank ? `▲${previous - rank}` : `▼${rank - previous}`
}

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

/** Money as the NFL's pages show it: "$14.2M", "$915K". */
export function dollars(n: number): string {
  const size = Math.abs(n)
  const text = size >= 999_500 ? `$${(size / 1_000_000).toFixed(1)}M` : `$${Math.round(size / 1000)}K`
  return n < 0 ? `−${text}` : text
}

/** An NFL club's full name ("New York Giants"): the city alone is two clubs'. */
export function clubName(team: { school: string; nickname: string }): string {
  return `${team.school} ${team.nickname}`
}

/** Where a player is when he isn't on the active roster: "PS" (practice squad), "IR". */
export function slotTag(slot: string | undefined): '' | 'PS' | 'IR' {
  return slot === 'practice' ? 'PS' : slot === 'reserve' ? 'IR' : ''
}

/** Whether a roster or player is a pro's (the server sends years_pro only for pros). */
export function isPro(p: { years_pro?: number | null }): boolean {
  return p.years_pro !== null && p.years_pro !== undefined
}
