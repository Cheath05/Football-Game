// Adapted from footsim frontend/src/api/hooks.ts @124b08b
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import type {
  AdvanceOut,
  AdvanceTo,
  Career,
  CareerSettings,
  Conferences,
  DashboardOut,
  ExhibitionRequest,
  GameInfo,
  GameReport,
  Health,
  HistoryOut,
  PostseasonOut,
  TeamSeasonsOut,
  LiveStartOut,
  LiveStartRequest,
  NewCareerRequest,
  Ok,
  Openings,
  PlaybookCatalog,
  PlayerDetail,
  PollKind,
  RankingsOut,
  SaveSlots,
  ScheduleOut,
  ScoreboardOut,
  StandingsOut,
  TeamDetail,
  WorldInfo,
} from './types'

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

/** The offensive and defensive playbooks a team can be given for a game: fixed while the server runs. */
export const usePlaybooks = () =>
  useQuery({ queryKey: ['playbooks'], queryFn: () => api.get<PlaybookCatalog>('/playbooks'), staleTime: Infinity, retry: answered })

/** Play an exhibition game between two teams: its whole report comes back (a few milliseconds of
 * simulation; longer on the phone). The same request with the same seed always gives the same game. */
export const usePlayExhibition = () => useMutation({ mutationFn: (request: ExhibitionRequest) => api.post<GameReport>('/exhibition', request) })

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

// What never changes while the server runs: kept when everything else is fetched again.
const FIXED = new Set<unknown>(['game', 'playbooks'])

/** Everything the server knows except what's fixed, fetched again: a career was loaded or closed, or
 * the season moved on. */
export function useInvalidateAll() {
  const client = useQueryClient()
  return () => client.invalidateQueries({ predicate: (query) => !FIXED.has(query.queryKey[0]) })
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

// --- The career (M3): docs/SEASON.md. Every route needs a loaded career, else a 409. ------------

/** A query string from the parameters that are set: "?team=georgia&season=2026", or "". */
function query(params: Record<string, string | number | null | undefined>): string {
  const set = Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== '')
  return set.length ? `?${new URLSearchParams(set.map(([k, v]) => [k, String(v)])).toString()}` : ''
}

const CAREER = { retry: answered }

/** Whether a career is loaded. The season's routes answer 409 without one, so their queries wait for
 * it: a page of the career can be on screen for a moment while the frame swaps (no career yet, or one
 * just closed), and shouldn't ask. */
function useCareerLoaded(): boolean {
  return useCareer().data !== undefined
}

/** Coach mode's openings: a few low-prestige FBS jobs. */
export const useOpenings = (enabled = true) =>
  useQuery({ queryKey: ['openings'], queryFn: () => api.get<Openings>('/career/openings'), ...CAREER, enabled })

/** Start a career in a slot; it settles once everything has been fetched again for it. */
export function useNewCareer() {
  const invalidate = useInvalidateAll()
  return useMutation({ mutationFn: (request: NewCareerRequest) => api.post<Career>('/career/new', request), onSuccess: invalidate })
}

/** Play the season forward (and autosave). Every query is fetched again afterwards. */
export function useAdvance() {
  const invalidate = useInvalidateAll()
  return useMutation({ mutationKey: ['advance'], mutationFn: (to: AdvanceTo) => api.post<AdvanceOut>('/career/advance', { to }), onSuccess: invalidate })
}

/** The career's home page: its team, next and last games, standings, the AP top 25 and the news. */
export const useDashboard = () =>
  useQuery({ queryKey: ['dashboard'], queryFn: () => api.get<DashboardOut>('/dashboard'), ...CAREER, enabled: useCareerLoaded() })

/** A team's season (by default the user's, this season). */
export const useSchedule = (team?: string, season?: number) =>
  useQuery({
    queryKey: ['schedule', team ?? null, season ?? null],
    queryFn: () => api.get<ScheduleOut>(`/schedule${query({ team, season })}`),
    ...CAREER,
    enabled: useCareerLoaded(),
  })

/** A week's games (by default the latest played week). */
export const useScoreboard = (week?: number, season?: number) =>
  useQuery({
    queryKey: ['scoreboard', season ?? null, week ?? null],
    queryFn: () => api.get<ScoreboardOut>(`/scoreboard${query({ season, week })}`),
    ...CAREER,
    enabled: useCareerLoaded(),
    placeholderData: keepPreviousData, // the last week stays up while the next one loads
  })

/** Conference standings: one conference, or every FBS conference. */
export const useStandings = (conference?: string, season?: number) =>
  useQuery({
    queryKey: ['standings', season ?? null, conference ?? null],
    queryFn: () => api.get<StandingsOut>(`/standings${query({ season, conference })}`),
    ...CAREER,
    enabled: useCareerLoaded(),
  })

/** A poll (by default the latest AP poll). */
export const useRankings = (poll: PollKind, week?: number, season?: number) =>
  useQuery({
    queryKey: ['rankings', poll, season ?? null, week ?? null],
    queryFn: () => api.get<RankingsOut>(`/rankings${query({ season, week, poll })}`),
    ...CAREER,
    enabled: useCareerLoaded(),
    placeholderData: keepPreviousData,
  })

/** A played game's report: the stored one for the user's games, else rebuilt from the box score (no
 * plays, drives or scoring). */
export const useGameReport = (id: number) =>
  useQuery({
    queryKey: ['games', id],
    queryFn: () => api.get<GameReport>(`/games/${id}`),
    ...CAREER,
    staleTime: Infinity, // a played game never changes
    enabled: useCareerLoaded() && Number.isInteger(id) && id > 0,
  })

export const useSettings = () =>
  useQuery({ queryKey: ['settings'], queryFn: () => api.get<CareerSettings>('/settings'), ...CAREER, enabled: useCareerLoaded() })

/** Change the career's settings; the season's pages are fetched again, as the format changes them. */
export function useSaveSettings() {
  const invalidate = useInvalidateAll()
  return useMutation({ mutationFn: (settings: CareerSettings) => api.put<unknown>('/settings', settings), onSuccess: invalidate })
}

/** Open a live game (M4): the next career game, an exhibition, or a stored game again. */
export const useStartLive = () => useMutation({ mutationFn: (request: LiveStartRequest) => api.post<LiveStartOut>('/live', request) })

/** A season's postseason: title games, the CFP bracket, the bowls, the FCS playoff, the champions. */
export const usePostseason = (season?: number) =>
  useQuery({
    queryKey: ['postseason', season ?? null],
    queryFn: () => api.get<PostseasonOut>(`/postseason${query({ season })}`),
    ...CAREER,
    enabled: useCareerLoaded(),
  })

/** Past champions, and the user's seasons. */
export const useHistory = () => useQuery({ queryKey: ['history'], queryFn: () => api.get<HistoryOut>('/history'), ...CAREER, enabled: useCareerLoaded() })

/** A team's finished seasons (a career's: without one there are none to ask for). */
export const useTeamSeasons = (key: string) =>
  useQuery({
    queryKey: ['team-seasons', key],
    queryFn: () => api.get<TeamSeasonsOut>(`/teams/${encodeURIComponent(key)}/seasons`),
    ...CAREER,
    enabled: useCareerLoaded(),
  })
