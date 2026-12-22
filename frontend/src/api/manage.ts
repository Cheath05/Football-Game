// Management extras (docs/SEASON.md: "Saved game plans", "Program alumni", "A team's recent moves").
// Their own file, so the shared types and hooks stay as they are.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import { useCareer } from './hooks'
import type { SchemeOut, TeamBrief } from './types'

const retry = (count: number, error: Error) => !(error instanceof ApiError && error.answered && error.status < 500) && count < 2
const useLoaded = () => useCareer().data !== undefined

// --- Saved game plans --------------------------------------------------------------------------------

export interface SavedPlan {
  id: number
  name: string
  offense: string // playbook keys
  defense: string
  sliders: number // sliders set away from the playbooks' own
  with_depth: boolean
  saved: string // the career's date
}

/** POST /api/scheme/plans/{id}/load */
export interface LoadedPlan {
  scheme: SchemeOut
  kept: number // players of a saved depth chart still on the team
  dropped: number // those who have left since (the rest is filled automatically)
}

export const useSavedPlans = () => useQuery({ queryKey: ['saved-plans'], queryFn: () => api.get<SavedPlan[]>('/scheme/plans'), retry, enabled: useLoaded() })

export function useSavePlan() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { name: string; with_depth: boolean }) => api.post<SavedPlan[]>('/scheme/plans', body),
    onSuccess: (plans) => client.setQueryData(['saved-plans'], plans),
  })
}

/** Load a saved plan: the playbooks and sliders change, and the depth chart with a plan saved with it. */
export function useLoadPlan() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.post<LoadedPlan>(`/scheme/plans/${id}/load`),
    onSuccess: (loaded) => {
      client.setQueryData(['scheme'], loaded.scheme)
      void client.invalidateQueries({ queryKey: ['depth-chart'] })
      void client.invalidateQueries({ queryKey: ['team'] })
      void client.invalidateQueries({ queryKey: ['player'] })
    },
  })
}

export function useDeletePlan() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.delete<SavedPlan[]>(`/scheme/plans/${id}`),
    onSuccess: (plans) => client.setQueryData(['saved-plans'], plans),
  })
}

// --- Program alumni ----------------------------------------------------------------------------------

export type WhereNowStatus = 'roster' | 'transferred' | 'drafted' | 'declared' | 'graduated' | 'left' | 'nfl'

export interface Alumnus {
  player: { id: number; name: string; position: string }
  first_season: number
  last_season: number
  seasons: number
  games: number // for the program
  line: string // his career line for it: "8,120 pass yds, 71 TD, 14 INT"
  production: number // what the line is worth, in yards (for sorting)
  honours: string[] // with the program, newest first
  awards: number // national awards won
  all_america: number // All-America teams made
  hall_of_fame: boolean
  drafted: { year: number; round: number; pick: number; overall: number } | null
  now: { status: WhereNowStatus; text: string; team: TeamBrief | null }
  great: boolean
  favourite: boolean
}

/** GET /api/alumni */
export interface AlumniOut {
  team: TeamBrief
  season: number
  alumni: Alumnus[]
}

export const useAlumni = () => useQuery({ queryKey: ['alumni'], queryFn: () => api.get<AlumniOut>('/alumni'), retry, enabled: useLoaded() })

/** Star or unstar an alumnus; the list comes back. */
export function useFavourite() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, on }: { id: number; on: boolean }) => api.put<AlumniOut>(`/alumni/${id}/favourite`, { on }),
    onSuccess: (list) => client.setQueryData(['alumni'], list),
  })
}

// --- A team's recent moves ---------------------------------------------------------------------------

export type MoveKind = 'transfer_in' | 'transfer_out' | 'signed' | 'declared' | 'coach'

export interface Move {
  date: string
  kind: MoveKind
  text: string
  player: { id: number | null; name: string; position: string } | null // null: a coaching change
  recruit_id: number | null // a signed recruit's prospect page
  stars: number | null
  coach: string | null
  team: TeamBrief | null // the other school
}

/** GET /api/teams/{key}/moves */
export interface MovesOut {
  team: TeamBrief
  moves: Move[] // newest first
}

export const useTeamMoves = (key: string) =>
  useQuery({ queryKey: ['team-moves', key], queryFn: () => api.get<MovesOut>(`/teams/${encodeURIComponent(key)}/moves`), retry, enabled: useLoaded() })
