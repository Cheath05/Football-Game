// The weekly flow (docs/SEASON.md, "The weekly flow"): Home's to-do card, the scouting report before a
// game, the summary after it, and undoing the last sim. Its own file, so the shared types and hooks
// stay as they are.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import { useCareer, useInvalidateAll } from './hooks'
import type { GameLine, RankedTeam, TeamBrief } from './types'

const retry = (count: number, error: Error) => !(error instanceof ApiError && error.answered && error.status < 500) && count < 2
const useLoaded = () => useCareer().data !== undefined

// --- Home's to-do card -------------------------------------------------------------------------------

export type TodoKind = 'depth' | 'injury' | 'plan' | 'recruiting' | 'deadline' | 'office' | 'staff'

export interface TodoItem {
  key: string
  kind: TodoKind
  title: string
  detail: string | null
  link: { to: string; search?: Record<string, string> | null }
  action: 'plan_checked' | null // a button beside the link: keep the game plan as it is
}

export interface TodoOut {
  items: TodoItem[] // most pressing first
  total: number // before the card's limit
}

export const useTodo = () => useQuery({ queryKey: ['todo'], queryFn: () => api.get<TodoOut>('/todo'), retry, enabled: useLoaded() })

/** Keep the game plan as it is for the coming game: its to-do item goes. */
export function usePlanChecked() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<TodoOut>('/todo/plan-checked'),
    onSuccess: (todo) => client.setQueryData(['todo'], todo),
  })
}

// --- The scouting report ------------------------------------------------------------------------------

export interface ScoutLine {
  key: string
  label: string
  value: string
}

export interface ScoutPlayer {
  id: number
  name: string
  position: string
  overall: number
  jersey: number | null
  class_label: string
  injury: string | null
  injury_weeks: number
}

export interface RecentResult {
  game_id: number
  result: 'W' | 'L' | 'T'
  score: string // theirs first
  where: 'vs' | 'at'
  opponent: TeamBrief
}

export interface ScoutStats {
  games: number
  points_per_game: number | null
  points_allowed_per_game: number | null
  yards_per_game: number | null
  yards_allowed_per_game: number | null
  pass_share: number | null
  giveaways_per_game: number | null
  sacks_per_game: number | null
  run_ypc_allowed: number | null
  pass_ypa_allowed: number | null
}

export interface ScoutTip {
  coach: 'OC' | 'DC'
  role: string // "offensive coordinator"
  name: string | null // null with the job open
  metric: string | null
  text: string
}

export interface ScoutingOut {
  game: GameLine
  opponent: RankedTeam & { conference_record: string }
  recent: RecentResult[] // newest first
  players: ScoutPlayer[]
  offense: ScoutLine[]
  defense: ScoutLine[]
  stats: ScoutStats | null
  suggestions: ScoutTip[]
}

/** The scouting report for one of the user's games (by default his next one). */
export const useScouting = (gameId?: number | null, enabled = true) =>
  useQuery({
    queryKey: ['scouting', gameId ?? null],
    queryFn: () => api.get<ScoutingOut>(gameId ? `/scouting?game_id=${gameId}` : '/scouting'),
    retry,
    enabled: useLoaded() && enabled,
    staleTime: 60_000,
  })

// --- The summary after a game -------------------------------------------------------------------------

export interface KeyStat {
  key: string
  label: string
  ours: string
  theirs: string
}

export type RankStatus = 'pending' | 'unranked' | 'entered' | 'left' | 'up' | 'down' | 'same'

export interface GameInjury {
  player: { id: number; name: string; pos: string; jersey?: number | null }
  kind: string
  weeks: number // games out from the injury (0: back for the next)
  weeks_left: number // still to miss now
  season_ending: boolean
  text: string
}

export interface GameSummaryOut {
  game_id: number
  result: 'W' | 'L' | 'T'
  score: string // the user's first
  opponent: TeamBrief
  player_of_game: { id: number; name: string; position: string; team: TeamBrief | null; line: string } | null
  key_stats: KeyStat[]
  ranking: { status: RankStatus; before: number | null; after: number | null; text: string }
  injuries: GameInjury[]
}

/** The summary of one of the user's played games (a 422 for anyone else's: an answer, not retried). */
export const useGameSummary = (gameId: number, enabled = true) =>
  useQuery({
    queryKey: ['game-summary', gameId],
    queryFn: () => api.get<GameSummaryOut>(`/games/${gameId}/summary`),
    // A game watched live is stored as it ends: "not played yet" (409) may come first, briefly.
    retry: (count: number, error: Error) => (error instanceof ApiError && error.status === 409 ? count < 4 : retry(count, error)),
    enabled: useLoaded() && enabled && Number.isInteger(gameId) && gameId > 0,
  })

// --- Undo last sim ---------------------------------------------------------------------------------------

export interface UndoOut {
  available: boolean
  reason: string | null // why not, when it isn't
  season: number | null // where it goes back to
  date: string | null
  phase: string | null
  week: number | null
  record: string | null
}

export const useUndoState = () => useQuery({ queryKey: ['undo'], queryFn: () => api.get<UndoOut>('/undo'), retry, enabled: useLoaded() })

/** Put the career back as it was before the last sim. ``refresh`` then fetches everything again: the
 * caller runs it once it has closed what showed the undone sim (a summary of a game that's now
 * unplayed would ask for it again). */
export function useUndoSim() {
  const invalidate = useInvalidateAll()
  const client = useQueryClient()
  const mutation = useMutation({ mutationFn: () => api.post<{ ok: boolean }>('/undo') })
  const refresh = () => {
    client.removeQueries({ queryKey: ['game-summary'] })
    void invalidate()
  }
  return { ...mutation, refresh }
}
