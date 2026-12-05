// Adapted from footsim frontend/src/api/hooks.ts @124b08b
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import type {
  AdvanceOut,
  AdvanceTo,
  CandidatesOut,
  Career,
  CareerSettings,
  Conferences,
  DashboardOut,
  DepthChartOut,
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
  PracticeOut,
  RankingsOut,
  SaveSlots,
  SchemeIn,
  SchemeOut,
  ScheduleOut,
  ScoreboardOut,
  StaffOut,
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
    // A page that asks whether there's a career mustn't ask the server again as it mounts: retrying an
    // answered 409 puts the query back to pending, the frame shows its loader, the page remounts…
    retryOnMount: false,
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

// --- Management (M6): the depth chart, the scheme, the staff and practice ------------------------

/** The user's depth chart: as it will play, the healthy in order and the injured after them. */
export const useDepthChart = () =>
  useQuery({ queryKey: ['depth-chart'], queryFn: () => api.get<DepthChartOut>('/depth-chart'), ...CAREER, enabled: useCareerLoaded() })

/** Change positions of the chart (only those sent), or put it back to the engine's own order. The
 * answer replaces the chart: a PUT's also says who now plays out of position. */
export function useSetDepthChart() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: ['depth-chart'],
    mutationFn: (change: { chart: Record<string, number[]> } | 'auto') =>
      change === 'auto' ? api.post<DepthChartOut>('/depth-chart/auto') : api.put<DepthChartOut>('/depth-chart', change),
    onSuccess: (chart) => client.setQueryData(['depth-chart'], chart),
  })
}

/** The user's playbooks, game plan, the roster's fit for each playbook and the coordinators. */
export const useScheme = () => useQuery({ queryKey: ['scheme'], queryFn: () => api.get<SchemeOut>('/scheme'), ...CAREER, enabled: useCareerLoaded() })

/** Change the playbooks or sliders. Players' scheme fit follows the playbook, so the roster and
 * player pages are fetched again. */
export function useSetScheme() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: ['scheme'],
    mutationFn: (change: SchemeIn) => api.put<SchemeOut>('/scheme', change),
    onSuccess: (scheme, change) => {
      client.setQueryData(['scheme'], scheme)
      if (change.offense || change.defense) {
        void client.invalidateQueries({ queryKey: ['team'] })
        void client.invalidateQueries({ queryKey: ['player'] })
      }
    },
  })
}

/** The user's staff, its budget and the room left in it. */
export const useStaff = () => useQuery({ queryKey: ['staff'], queryFn: () => api.get<StaffOut>('/staff'), ...CAREER, enabled: useCareerLoaded() })

/** The free agents for a role, best first. */
export const useCandidates = (role: string | null) =>
  useQuery({
    queryKey: ['staff', 'candidates', role],
    queryFn: () => api.get<CandidatesOut>(`/staff/candidates${query({ role })}`),
    ...CAREER,
    enabled: useCareerLoaded() && !!role,
  })

/** Hire a free agent into his role's opening, or let a coach go (he joins the free agents). The
 * staff, the candidates, the coordinators on the playbook page and the news change with it. */
export function useStaffMove() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: ['staff'],
    mutationFn: ({ move, staffId }: { move: 'hire' | 'fire'; staffId: number }) => api.post<StaffOut>(`/staff/${move}`, { staff_id: staffId }),
    onSuccess: (staff) => {
      client.setQueryData(['staff'], staff)
      void client.invalidateQueries({ queryKey: ['staff', 'candidates'] })
      void client.invalidateQueries({ queryKey: ['scheme'] })
      void client.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })
}

/** The week's practice focus and what each one does. */
export const usePractice = () => useQuery({ queryKey: ['practice'], queryFn: () => api.get<PracticeOut>('/practice'), ...CAREER, enabled: useCareerLoaded() })

export function useSetPractice() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: ['practice'],
    mutationFn: (focus: string) => api.put<PracticeOut>('/practice', { focus }),
    onSuccess: (practice) => client.setQueryData(['practice'], practice),
  })
}
