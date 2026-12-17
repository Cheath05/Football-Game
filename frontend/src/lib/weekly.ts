// The weekly flow's wording (api/weekly.ts): where a to-do item leads, its tag, what undoing a sim
// gives up, and how a game's summary reads. Pure, so it's tested on its own (weekly.test.ts).
import type { GameSummaryOut, RankStatus, TodoItem, TodoKind, UndoOut } from '../api/weekly'
import { longDate } from './format'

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
  return `${s.result} ${s.score} vs ${s.opponent.school}`
}

/** How a ranking move reads: good, bad, or neither. */
export function rankTone(status: RankStatus): 'good' | 'bad' | 'neutral' {
  if (status === 'up' || status === 'entered') return 'good'
  if (status === 'down' || status === 'left') return 'bad'
  return 'neutral'
}
