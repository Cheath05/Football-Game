// The weekly flow's wording (api/weekly.ts): where a to-do item leads, its tag, what undoing a sim
// gives up, and how a game's summary reads. Pure, so it's tested on its own (weekly.test.ts).
import type { GameSummaryOut, RankStatus, TodoItem, TodoKind, UndoOut } from '../api/weekly'
import { longDate } from './format'
import { placeName } from './nfl'

/** The page a to-do item fixes, as an address: "/roster?view=depth". */
export function todoHref(link: TodoItem['link']): string {
  const search = Object.entries(link.search ?? {}).filter(([, v]) => v !== '')
  return search.length ? `${link.to}?${new URLSearchParams(search).toString()}` : link.to
}

const TAGS: Record<TodoKind, string> = {
  depth: 'Depth chart',
  injury: 'Injury',
  plan: 'Game plan',
  recruiting: 'Recruiting',
  deadline: 'Deadline',
  office: 'Front office',
  staff: 'Staff',
}

/** The small tag above a to-do item. */
export function todoTag(kind: TodoKind): string {
  return TAGS[kind] ?? 'To do'
}

const PHASES: Record<string, string> = { preseason: 'preseason', regular: 'regular season', postseason: 'postseason', offseason: 'offseason' }

/** Where Undo goes back to: "Sat, Sep 5, 2026 · regular season, week 1 · 0-0". */
export function undoPoint(state: UndoOut): string | null {
  if (!state.date) return null
  const parts = [longDate(state.date)]
  const phase = state.phase ? PHASES[state.phase] ?? state.phase : null
  if (phase) parts.push(state.phase === 'regular' && state.week !== null ? `${phase}, week ${state.week}` : phase)
  if (state.record) parts.push(state.record)
  return parts.join(' · ')
}

/** What the confirm dialog warns of. */
export const UNDO_LOSES =
  'Everything since then is lost: the games played, results, injuries and polls, recruiting steps, and any changes you made after the sim. The game goes back to just before you pressed Continue.'

/** "W 31-24 vs Michigan" (the user's score first). */
export function summaryHeadline(s: GameSummaryOut): string {
  return `${s.result} ${s.score} vs ${placeName(s.opponent)}`
}

/** How a ranking move reads: good, bad, or neither. */
export function rankTone(status: RankStatus): 'good' | 'bad' | 'neutral' {
  if (status === 'up' || status === 'entered') return 'good'
  if (status === 'down' || status === 'left') return 'bad'
  return 'neutral'
}

/** Home's "Next game" when there is none. Late on the regular season's last Saturday the title
 * games aren't set yet, and before selection day neither are the playoff and the bowls: the
 * season may still go on, so it doesn't say it's over. ``post`` is the postseason so far (GET
 * /api/postseason), or null while it loads (then there's nothing to say yet). */
export function noNextGame(phase: string, post: { title_games: readonly unknown[]; cfp: unknown } | null | undefined): string | null {
  if (phase !== 'postseason' || post?.cfp) return 'No more games this season.'
  if (!post) return null // the postseason still loading: nothing rather than the wrong thing
  return post.title_games.length
    ? 'Nothing set yet: the playoff field and the bowls are picked on selection day.'
    : 'Nothing set yet: the conference title games are set once the regular season’s last games are played, then the playoff and the bowls.'
}

/** Home's postseason card: where the player's team stands. ``games`` are its own postseason games
 * (title game, playoff, bowl); ``seed`` its playoff seed, if in. */
export function postseasonStatus(post: { title_games: readonly unknown[]; cfp: unknown; champions: { national: { key: string; school: string } | null } },
  team: string, games: readonly { kind: string; status: string }[], seed: { seed: number; bye: boolean } | null | undefined): string {
  const champion = post.champions.national
  if (champion) return champion.key === team ? 'National champions!' : `${champion.school} won the national title.`
  if (seed) return `In the playoff: the #${seed.seed} seed${seed.bye ? ', with a first-round bye' : ''}.`
  if (games.some((g) => g.status !== 'final')) return 'Your season goes on into the postseason.'
  if (!post.cfp) {
    return post.title_games.length
      ? 'The playoff field and the bowls are picked on selection day.'
      : 'The title games are set once the regular season’s last games are played.'
  }
  return games.some((g) => g.kind !== 'title') ? 'Your postseason is over.' : 'Not in the playoff or a bowl this year.'
}
