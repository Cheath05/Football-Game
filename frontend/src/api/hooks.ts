// Adapted from footsim frontend/src/api/hooks.ts @124b08b
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import type {
  AdvanceOut,
  CompareCandidatesOut,
  CompareOut,
  PotentialTiersOut,
  ThinOut,
  Changelog,
  AwardsOut,
  DraftOut,
  HallOut,
  RecordsOut,
  WatchOut,
  AdvanceTo,
  AdvanceToDate,
  CalendarOut,
  StartClubsOut,
  StartProgress,
  StayOut,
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
  SeasonSummaryOut,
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
  AssistantOut,
  AtRiskOut,
  PortalAssistantOut,
  RosterPlanOut,
  BoardOut,
  ClassOut,
  ClassRankingsOut,
  FinancesOut,
  LedgerOut,
  PortalOfferIn,
  PortalOffersOut,
  PortalOut,
  ProspectFilters,
  ProspectOut,
  ProspectsOut,
  RecruitPlan,
  RecruitingOut,
  RevenueShareOut,
  CfpProjectionOut,
  RanksOut,
} from './types'

// Refetched on focus once stale, so a page left open across an update notices the new server.
export const useHealth = () =>
  useQuery({ queryKey: ['health'], queryFn: () => api.get<Health>('/health'), staleTime: 60_000, refetchOnWindowFocus: true })

/** The game's name, first season and ratings source: fixed while the server runs. */
export const useGame = () => useQuery({ queryKey: ['game'], queryFn: () => api.get<GameInfo>('/game'), staleTime: Infinity })

export const useWorld = () => useQuery({ queryKey: ['world'], queryFn: () => api.get<WorldInfo>('/world') })

// The world as the pages browse it. It changes only when a career is loaded or closed (which
// refetches everything) or the game moves on, so it is kept a while. An answer such as a 404 (no
// such team) or a 409 (no world yet) isn't retried.
const answered = (count: number, error: Error) => !(error instanceof ApiError && error.answered && error.status < 500) && count < 2
const BROWSE = { staleTime: 5 * 60_000, retry: answered }

/** This season's conferences and their teams. */
export const useConferences = () => useQuery({ queryKey: ['conferences'], queryFn: () => api.get<Conferences>('/conferences'), ...BROWSE })
/** The NFL's conferences (the AFC and NFC) and their teams, by division (docs/NFL.md). */
export const useNflConferences = (enabled = true) =>
  useQuery({ queryKey: ['conferences', 'nfl'], queryFn: () => api.get<Conferences>('/conferences?league=nfl'), enabled, ...BROWSE })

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

/** The NFL's clubs for a new career there, by division, coach mode's openings marked. */
export const useStartClubs = (enabled = true) =>
  useQuery({ queryKey: ['start-clubs'], queryFn: () => api.get<StartClubsOut>('/career/nfl-clubs'), ...CAREER, enabled })

/** Start a career in a slot; it settles once everything has been fetched again for it. */
export function useNewCareer() {
  const invalidate = useInvalidateAll()
  return useMutation({ mutationFn: (request: NewCareerRequest) => api.post<Career>('/career/new', request), onSuccess: invalidate })
}

/** Play the season forward (and autosave). Every query is fetched again afterwards. */
export function useAdvance() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationKey: ['advance'],
    mutationFn: (to: AdvanceTo | AdvanceToDate) => api.post<AdvanceOut>('/career/advance', typeof to === 'string' ? { to } : to),
    onSuccess: invalidate,
  })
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

// --- Recruiting (M7): the class, the user's board and his actions -------------------------------
// Every recruiting query is under the 'recruiting' key, so an action fetches them all again (the
// overview's hours and counts, the board, the prospect and the class move together).

/** The cycle's dates and the user's week: hours, scouting, offers, board, class and needs. */
export const useRecruiting = () =>
  useQuery({ queryKey: ['recruiting', 'overview'], queryFn: () => api.get<RecruitingOut>('/recruiting'), ...CAREER, enabled: useCareerLoaded() })

/** The user's board, keenest first. */
export const useRecruitingBoard = () =>
  useQuery({ queryKey: ['recruiting', 'board'], queryFn: () => api.get<BoardOut>('/recruiting/board'), ...CAREER, enabled: useCareerLoaded() })

/** A page of the class, filtered. */
export const useProspects = (filters: ProspectFilters, limit: number) =>
  useQuery({
    queryKey: ['recruiting', 'prospects', filters, limit],
    queryFn: () => api.get<ProspectsOut>(`/recruiting/prospects${query({ ...filters, realistic: filters.realistic ? 'true' : undefined, limit })}`),
    ...CAREER,
    enabled: useCareerLoaded(),
    placeholderData: keepPreviousData, // the last list stays up while a filter changes
  })

/** A prospect, as the user's staff sees him. */
export const useProspect = (id: number) =>
  useQuery({
    queryKey: ['recruiting', 'prospect', id],
    queryFn: () => api.get<ProspectOut>(`/recruiting/prospects/${id}`),
    ...CAREER,
    enabled: useCareerLoaded() && Number.isInteger(id) && id > 0,
  })

/** A team's class (by default the user's, this class). */
export const useRecruitClass = (team?: string) =>
  useQuery({ queryKey: ['recruiting', 'class', team ?? null], queryFn: () => api.get<ClassOut>(`/recruiting/class${query({ team })}`), ...CAREER, enabled: useCareerLoaded() })

/** Every program's class, best first. */
export const useClassRankings = () =>
  useQuery({ queryKey: ['recruiting', 'rankings'], queryFn: () => api.get<ClassRankingsOut>('/recruiting/rankings'), ...CAREER, enabled: useCareerLoaded() })

/** The recruiting assistant: whether it runs the user's board, and whom it suggests. */
export const useAssistant = () =>
  useQuery({ queryKey: ['recruiting', 'assistant'], queryFn: () => api.get<AssistantOut>('/recruiting/assistant'), ...CAREER, enabled: useCareerLoaded() })

/** One of the user's recruiting moves. */
export type RecruitMove =
  | { move: 'board'; recruit_id: number; on: boolean }
  | ({ move: 'plan'; recruit_id: number } & RecruitPlan)
  | { move: 'offer'; recruit_id: number }
  | { move: 'pull'; recruit_id: number }
  | { move: 'visit'; recruit_id: number; kind: 'official' | 'unofficial'; game_id?: number }
  | { move: 'scout'; recruit_id: number }
  | { move: 'assistant'; auto: boolean }
  | { move: 'top' } // contact top targets: the week's hours on the board's best chances

function recruitMove(m: RecruitMove): Promise<unknown> {
  switch (m.move) {
    case 'board':
      return api.post('/recruiting/board', { recruit_id: m.recruit_id, on: m.on })
    case 'plan':
      return api.post('/recruiting/plan', { recruit_id: m.recruit_id, calls: m.calls, texts: m.texts, coach_visit: m.coach_visit })
    case 'offer':
      return api.post('/recruiting/offers', { recruit_id: m.recruit_id })
    case 'pull':
      return api.delete(`/recruiting/offers/${m.recruit_id}`)
    case 'visit':
      return api.post('/recruiting/visits', { recruit_id: m.recruit_id, kind: m.kind, game_id: m.game_id })
    case 'scout':
      return api.post('/recruiting/scout', { recruit_id: m.recruit_id })
    case 'assistant':
      return api.put('/recruiting/assistant', { auto: m.auto })
    case 'top':
      return api.post('/recruiting/plan/top')
  }
}

/** Make a recruiting move; every recruiting query is fetched again after it. */
export function useRecruitMove() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: ['recruiting'],
    mutationFn: recruitMove,
    onSuccess: () => client.invalidateQueries({ queryKey: ['recruiting'] }),
  })
}

// --- The transfer portal and money (M8) ----------------------------------------------------------
// The portal's queries are under 'portal', the money's under 'money'.

/** The window and its entrants, best first. */
export const usePortal = (filters: { position?: string; status?: string; min_overall?: number }) =>
  useQuery({
    queryKey: ['portal', 'entrants', filters],
    queryFn: () => api.get<PortalOut>(`/portal${query(filters)}`),
    ...CAREER,
    enabled: useCareerLoaded(),
    placeholderData: keepPreviousData,
  })

/** The user's players likely to enter the portal. */
export const useAtRisk = () => useQuery({ queryKey: ['portal', 'at-risk'], queryFn: () => api.get<AtRiskOut>('/portal/at-risk'), ...CAREER, enabled: useCareerLoaded() })

/** The user's portal and retention offers, next season's cap and the collective's NIL. */
export const usePortalOffers = () =>
  useQuery({ queryKey: ['portal', 'offers'], queryFn: () => api.get<PortalOffersOut>('/portal/offers'), ...CAREER, enabled: useCareerLoaded() })

/** A retention offer, an offer to an entrant, or taking one back. */
export type PortalMove = ({ move: 'retain' | 'offer' } & PortalOfferIn) | { move: 'withdraw'; player_id: number }

export function usePortalMove() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: ['portal'],
    mutationFn: (m: PortalMove) =>
      m.move === 'withdraw'
        ? api.delete<PortalOffersOut>(`/portal/offers/${m.player_id}`)
        : api.post<PortalOffersOut>(m.move === 'retain' ? '/portal/retain' : '/portal/offers', {
            player_id: m.player_id,
            revenue_share: m.revenue_share,
            nil: m.nil,
            role: m.role ?? null,
          }),
    onSuccess: (offers) => {
      client.setQueryData(['portal', 'offers'], offers)
      void client.invalidateQueries({ queryKey: ['portal'] })
    },
  })
}

/** The user's revenue-share split this season. */
export const useRevenueShare = () =>
  useQuery({ queryKey: ['money', 'revenue-share'], queryFn: () => api.get<RevenueShareOut>('/revenue-share'), ...CAREER, enabled: useCareerLoaded() })

/** Change players' revenue share (only those sent), or go back to the automatic split. */
export function useSetRevenueShare() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: ['money', 'revenue-share'],
    mutationFn: (change: { amounts: Record<number, number> } | 'auto') =>
      change === 'auto' ? api.post<RevenueShareOut>('/revenue-share/auto') : api.put<RevenueShareOut>('/revenue-share', change),
    onSuccess: (share) => {
      client.setQueryData(['money', 'revenue-share'], share)
      void client.invalidateQueries({ queryKey: ['portal'] })
    },
  })
}

/** The program's budget, revenue and costs, reserves, NIL collective and facilities. */
export const useFinances = (season?: number) =>
  useQuery({ queryKey: ['money', 'finances', season ?? null], queryFn: () => api.get<FinancesOut>(`/finances${query({ season })}`), ...CAREER, enabled: useCareerLoaded() })

/** The season's ledger, entry by entry. */
export const useLedger = (season?: number, enabled = true) =>
  useQuery({
    queryKey: ['money', 'ledger', season ?? null],
    queryFn: () => api.get<LedgerOut>(`/finances/ledger${query({ season })}`),
    ...CAREER,
    enabled: useCareerLoaded() && enabled,
  })

/** Start a facility's next level, paid from reserves. */
export function useUpgradeFacility() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: ['money', 'upgrade'],
    mutationFn: (kind: string) => api.post<FinancesOut>(`/finances/facilities/${encodeURIComponent(kind)}/upgrade`),
    onSuccess: () => client.invalidateQueries({ queryKey: ['money'] }),
  })
}

// --- Honours (M9): awards, the Heisman watch, the draft, records, the Hall of Fame -----------------

/** A season's awards (default: the latest with any), All-Americans and a conference's honours. */
export const useAwards = (season?: number, conference?: string) =>
  useQuery({
    queryKey: ['awards', season ?? null, conference ?? null],
    queryFn: () => api.get<AwardsOut>(`/awards${query({ season, conference })}`),
    ...CAREER,
    enabled: useCareerLoaded(),
    placeholderData: keepPreviousData,
  })

/** The Heisman watch: the leaders so far, or the vote once it's in. */
export const useHeismanWatch = () =>
  useQuery({ queryKey: ['awards', 'watch'], queryFn: () => api.get<WatchOut>('/awards/watch'), ...CAREER, enabled: useCareerLoaded() })

/** A draft (default: the latest) and a school's picks and draft history (default: the user's). */
export const useDraft = (year?: number, team?: string) =>
  useQuery({
    queryKey: ['draft', year ?? null, team ?? null],
    queryFn: () => api.get<DraftOut>(`/draft${query({ year, team })}`),
    ...CAREER,
    enabled: useCareerLoaded(),
    placeholderData: keepPreviousData,
  })

/** Records: the FBS's, or a program's (default: the user's). */
export const useRecords = (scope: 'fbs' | 'program', team?: string) =>
  useQuery({
    queryKey: ['records', scope, team ?? null],
    queryFn: () => api.get<RecordsOut>(`/records${query({ scope, team })}`),
    ...CAREER,
    enabled: useCareerLoaded(),
    placeholderData: keepPreviousData,
  })

export const useHallOfFame = () =>
  useQuery({ queryKey: ['hall-of-fame'], queryFn: () => api.get<HallOut>('/hall-of-fame'), ...CAREER, enabled: useCareerLoaded() })

// The update log under the version tag (GET /api/changelog): fetched when its window first opens.
export const useChangelog = (enabled: boolean) =>
  useQuery({ queryKey: ['changelog'], queryFn: () => api.get<Changelog>('/changelog'), enabled, staleTime: 10 * 60_000, retry: 1 })

// The playoff if the season ended today, under Rankings → CFP.
export const useCfpProjection = (enabled = true) =>
  useQuery({ queryKey: ['cfp-projection'], queryFn: () => api.get<CfpProjectionOut>('/cfp-projection'), ...CAREER, enabled: useCareerLoaded() && enabled })

// A season in brief (GET /api/season-summary): the pop-up when Continue ends a season.
export const useSeasonSummary = (season: number | null) =>
  useQuery({ queryKey: ['season-summary', season], queryFn: () => api.get<SeasonSummaryOut>(`/season-summary${query({ season: season ?? undefined })}`), ...CAREER, enabled: useCareerLoaded() && season !== null })

// --- The roster plan and the portal assistant ---

/** The user's roster plan for next season, by position. */
export const useRosterPlan = () => useQuery({ queryKey: ['portal', 'plan'], queryFn: () => api.get<RosterPlanOut>('/portal/plan'), ...CAREER, enabled: useCareerLoaded() })

/** The portal assistant's advice: keep, let go, chase. */
export const usePortalAssistant = () =>
  useQuery({ queryKey: ['portal', 'assistant'], queryFn: () => api.get<PortalAssistantOut>('/portal/assistant'), ...CAREER, enabled: useCareerLoaded() })

/** Switch the portal assistant on (it acts) or off (it suggests). */
export function useSetPortalAssistant() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: ['portal', 'assistant'],
    mutationFn: (auto: boolean) => api.put<PortalAssistantOut>('/portal/assistant', { auto }),
    onSuccess: (out) => {
      client.setQueryData(['portal', 'assistant'], out)
      void client.invalidateQueries({ queryKey: ['portal'] })
    },
  })
}

const NO_RANKS: ReadonlyMap<string, number> = new Map()
const rankMap = (out: RanksOut): ReadonlyMap<string, number> => new Map(Object.entries(out.ranks))

/** The AP top 25 as it stands, team key -> rank (GET /api/ranks), for "#12" before ranked teams'
 * names. One small request, shared by every page; none without a career (exhibitions, browsing). */
export function useRanks(): ReadonlyMap<string, number> {
  const query = useQuery({
    queryKey: ['ranks'],
    queryFn: () => api.get<RanksOut>('/ranks'),
    ...CAREER,
    enabled: useCareerLoaded(),
    staleTime: 60_000,
    select: rankMap,
  })
  return query.data ?? NO_RANKS
}

/** The season a day at a time (GET /api/calendar): the user's games, the key dates and the "Sim to"
 * days ahead. Continue's menu reads it too. */
export const useCalendar = (season?: number) =>
  useQuery({
    queryKey: ['calendar', season ?? null],
    queryFn: () => api.get<CalendarOut>(`/calendar${query({ season })}`),
    ...CAREER,
    enabled: useCareerLoaded(),
  })

/** How far the career being started has got, polled while ``starting`` (the start takes seconds). */
export const useStartProgress = (starting: boolean) =>
  useQuery({
    queryKey: ['career-starting'],
    queryFn: () => api.get<StartProgress | null>('/career/starting'),
    enabled: starting,
    refetchInterval: starting ? 300 : false,
    gcTime: 0,
  })

/** Ask one of the user's players who may leave early for the NFL Draft to stay (once a season).
 * His page, the roster and the plans that count him are fetched again. */
export function useAskToStay(id: number) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<StayOut>(`/players/${id}/stay`),
    onSuccess: () => {
      for (const key of ['player', 'team', 'portal', 'recruiting']) void client.invalidateQueries({ queryKey: [key] })
    },
  })
}

// --- The roster's tools (api/roster_tools.py) ------------------------------------------------------

/** Two people side by side (p<id> a player, r<id> a recruit); ``b`` may be missing while one is picked. */
export const useCompare = (a: string | undefined, b: string | undefined) =>
  useQuery({
    queryKey: ['compare', a, b ?? null],
    queryFn: () => api.get<CompareOut>(`/compare${query({ a, b })}`),
    ...CAREER,
    enabled: useCareerLoaded() && !!a,
    placeholderData: keepPreviousData,
  })

/** Whom to compare with: the roster, the portal and the recruiting board (a search: the whole class). */
export const useCompareCandidates = (q: string, position: string | undefined, exclude: string | undefined, enabled = true) =>
  useQuery({
    queryKey: ['compare', 'candidates', q, position ?? null, exclude ?? null],
    queryFn: () => api.get<CompareCandidatesOut>(`/compare/candidates${query({ q: q.trim() || undefined, position, exclude })}`),
    ...CAREER,
    enabled: useCareerLoaded() && enabled,
    placeholderData: keepPreviousData,
  })

/** Positions short of their starters and backups next season (the depth chart's warnings). */
export const useThinPositions = () => useQuery({ queryKey: ['portal', 'thin'], queryFn: () => api.get<ThinOut>('/roster/thin'), ...CAREER, enabled: useCareerLoaded() })

/** The potential tiers the roster's filter offers, best first. */
export const usePotentialTiers = (enabled = true) =>
  useQuery({ queryKey: ['potential-tiers'], queryFn: () => api.get<PotentialTiersOut>('/potential-tiers'), staleTime: Infinity, retry: answered, enabled })
