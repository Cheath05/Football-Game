// Adapted from footsim frontend/src/api/hooks.ts @124b08b
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import type { Career, Conferences, GameInfo, Health, Ok, PlayerDetail, SaveSlots, TeamDetail, WorldInfo } from './types'

// Refetched on focus once stale, so a page left open across an update notices the new server.
export const useHealth = () =>
  useQuery({ queryKey: ['health'], queryFn: () => api.get<Health>('/health'), staleTime: 60_000, refetchOnWindowFocus: true })

/** The game's name, first season and roadmap: fixed while the server runs. */
export const useGame = () => useQuery({ queryKey: ['game'], queryFn: () => api.get<GameInfo>('/game'), staleTime: Infinity })

export const useWorld = () => useQuery({ queryKey: ['world'], queryFn: () => api.get<WorldInfo>('/world') })

// The world as the pages browse it. It changes only when a career is loaded or closed (which
// refetches everything) or the game moves on, so it is kept a while. An answer such as a 404 (no
// such team) or a 409 (no world yet) isn't retried.
const answered = (count: number, error: Error) => !(error instanceof ApiError && error.answered && error.status < 500) && count < 2
const BROWSE = { staleTime: 5 * 60_000, retry: answered }

/** This season's conferences and their teams. */
export const useConferences = () => useQuery({ queryKey: ['conferences'], queryFn: () => api.get<Conferences>('/conferences'), ...BROWSE })

/** A team and its roster. */
export const useTeam = (key: string) =>
  useQuery({ queryKey: ['team', key], queryFn: () => api.get<TeamDetail>(`/teams/${encodeURIComponent(key)}`), ...BROWSE })

/** A player and his ratings. */
export const usePlayer = (id: number) =>
  useQuery({ queryKey: ['player', id], queryFn: () => api.get<PlayerDetail>(`/players/${id}`), ...BROWSE, enabled: Number.isInteger(id) && id > 0 })

/** The three save slots, in order. */
export const useSaves = () =>
  useQuery({ queryKey: ['saves'], queryFn: () => api.get<SaveSlots>('/saves'), select: (data) => data.slots })

/** The career being played. A 409 means there is none: that is an answer, so it isn't retried. */
export const useCareer = () =>
  useQuery({
    queryKey: ['career'],
    queryFn: () => api.get<Career>('/career'),
    retry: (count, error) => !(error instanceof ApiError && error.status === 409) && count < 2,
  })

/** Everything the server knows except the game itself, fetched again: a career was loaded or closed. */
function useInvalidateAll() {
  const client = useQueryClient()
  return () => client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== 'game' })
}

/** Load the save (or its autosave) in a slot. It settles once the new career has been fetched. */
export function useLoadSave() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ slot, autosave = false }: { slot: number; autosave?: boolean }) =>
      api.post<Ok>(`/saves/${slot}/load?autosave=${autosave}`),
    onSuccess: invalidate,
  })
}

/** Delete a slot's save and autosave for good. */
export function useDeleteSave() {
  const invalidate = useInvalidateAll()
  return useMutation({ mutationFn: (slot: number) => api.delete<Ok>(`/saves/${slot}`), onSuccess: invalidate })
}

/** Save the career being played to its slot. */
export function useSaveCareer() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<Ok>('/career/save'),
    onSuccess: () => client.invalidateQueries({ queryKey: ['saves'] }),
  })
}
