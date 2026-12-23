// Adapted from footsim frontend/src/router.tsx @124b08b
import { createRootRoute, createRoute, createRouter, lazyRouteComponent } from '@tanstack/react-router'

import type { MoveGroup } from './api/nflFront'
import type { PollKind, ProspectFilters, RecordKind, RecruitStatus, Side } from './api/types'
import Layout from './components/Layout'
import type { ResultTab } from './lib/exhibition'
import { POSITIONS, UNITS, type Unit } from './lib/positions'
import { CLASSES } from './lib/rosterFilter'
import type { RoomView } from './pages/NflDraftRoomPage'
import type { OfficeTab } from './pages/NflOfficePage'
import { NotFoundPage } from './pages/NotFoundPage'
import HomePage from './pages/HomePage'

// The shell (Layout, with the start page) and the career's home load with the app; every other
// page is its own chunk, fetched when the route is first visited (the router waits for it before
// it switches pages, so there is no blank frame). Chunks are under /assets beside the main one.
const NflOfficePage = lazyRouteComponent(() => import('./pages/NflOfficePage'))
const NflTransactionsPage = lazyRouteComponent(() => import('./pages/NflTransactionsPage'))
const NflFreeAgentsPage = lazyRouteComponent(() => import('./pages/NflFreeAgentsPage'))
const NflDraftPage = lazyRouteComponent(() => import('./pages/NflDraftPage'))
const NflFormerPage = lazyRouteComponent(() => import('./pages/NflFormerPage'))
const NflMarketPage = lazyRouteComponent(() => import('./pages/NflMarketPage'))
const NflTradesPage = lazyRouteComponent(() => import('./pages/NflTradesPage'))
const NflDraftRoomPage = lazyRouteComponent(() => import('./pages/NflDraftRoomPage'))
const ExhibitionPage = lazyRouteComponent(() => import('./pages/ExhibitionPage'))
const GamePage = lazyRouteComponent(() => import('./pages/GamePage'))
const HistoryPage = lazyRouteComponent(() => import('./pages/HistoryPage'))
const LivePage = lazyRouteComponent(() => import('./pages/LivePage'))
const PlayerPage = lazyRouteComponent(() => import('./pages/PlayerPage'))
const PlaybookPage = lazyRouteComponent(() => import('./pages/PlaybookPage'))
const PostseasonPage = lazyRouteComponent(() => import('./pages/PostseasonPage'))
const RankingsPage = lazyRouteComponent(() => import('./pages/RankingsPage'))
const RosterPage = lazyRouteComponent(() => import('./pages/RosterPage'))
const SchedulePage = lazyRouteComponent(() => import('./pages/SchedulePage'))
const CalendarPage = lazyRouteComponent(() => import('./pages/CalendarPage'))
const ScoreboardPage = lazyRouteComponent(() => import('./pages/ScoreboardPage'))
const SettingsPage = lazyRouteComponent(() => import('./pages/SettingsPage'))
const StaffPage = lazyRouteComponent(() => import('./pages/StaffPage'))
const StandingsPage = lazyRouteComponent(() => import('./pages/StandingsPage'))
const TeamPage = lazyRouteComponent(() => import('./pages/TeamPage'))
const WorldPage = lazyRouteComponent(() => import('./pages/WorldPage'))
const RecruitingPage = lazyRouteComponent(() => import('./pages/RecruitingPage'))
const ProspectPage = lazyRouteComponent(() => import('./pages/ProspectPage'))
const PortalPage = lazyRouteComponent(() => import('./pages/PortalPage'))
const FinancesPage = lazyRouteComponent(() => import('./pages/FinancesPage'))
const CoachPage = lazyRouteComponent(() => import('./pages/CoachPage'))
const AwardsPage = lazyRouteComponent(() => import('./pages/AwardsPage'))
const DraftPage = lazyRouteComponent(() => import('./pages/DraftPage'))
const RecordsPage = lazyRouteComponent(() => import('./pages/RecordsPage'))
const HallOfFamePage = lazyRouteComponent(() => import('./pages/HallOfFamePage'))
const AlumniPage = lazyRouteComponent(() => import('./pages/AlumniPage'))
const LeadersPage = lazyRouteComponent(() => import('./pages/LeadersPage'))
const ComparePage = lazyRouteComponent(() => import('./pages/ComparePage'))
const NflScoreboardPage = lazyRouteComponent(() => import('./pages/NflScoreboardPage'))
const NflStandingsPage = lazyRouteComponent(() => import('./pages/NflStandingsPage'))
const NflPlayoffsPage = lazyRouteComponent(() => import('./pages/NflPlayoffsPage'))
const NflAwardsPage = lazyRouteComponent(() => import('./pages/NflAwardsPage'))
const NflGamePage = lazyRouteComponent(() => import('./pages/NflGamePage'))

const rootRoute = createRootRoute({ component: Layout })


const text = (value: unknown) => (typeof value === 'string' && value.trim() ? value : undefined)

/** /world?level=fcs&q=…: which league's teams (FBS by default, fcs or nfl), and the search, kept
 * in the address so Back returns to the same list. */
export interface WorldSearch {
  level?: 'fcs' | 'nfl'
  q?: string
  conference?: string // one conference's teams
}

/** /teams/$key?unit=defense&sort=overall (and /roster): the roster's filter and sort, and the
 * roster's filters (lib/rosterFilter.ts): a position, a class, a potential tier, who's leaving. */
export interface TeamSearch {
  unit?: Unit
  sort?: 'overall' | 'potential' | 'class'
  pos?: string
  cls?: string
  pot?: string
  leaving?: boolean
}

/** /roster?view=depth: the career's roster, or its depth chart. */
export interface RosterSearch extends TeamSearch {
  view?: 'depth'
}

const unitSearch = (search: Record<string, unknown>): TeamSearch => ({
  unit: UNITS.find((u) => u.value === search.unit)?.value,
  sort: search.sort === 'overall' || search.sort === 'potential' || search.sort === 'class' ? search.sort : undefined,
  pos: POSITIONS.find((p) => p.key === search.pos)?.key,
  cls: CLASSES.find((c) => c === search.cls),
  pot: typeof search.pot === 'string' && /^[a-z0-9-]+$/.test(search.pot) ? search.pot : undefined,
  leaving: search.leaving === true || search.leaving === 'true' ? true : undefined,
})

/** /compare?a=p12&b=r34: the two people compared (p<id> a player, r<id> a recruit). */
export interface CompareSearch {
  a?: string
  b?: string
}

const personRef = (value: unknown) => (typeof value === 'string' && /^[pr]\d+$/.test(value) ? value : undefined)

/** A whole number from the address, or nothing. */
const whole = (value: unknown) => {
  const n = typeof value === 'number' ? value : typeof value === 'string' && value.trim() ? Number(value) : NaN
  return Number.isInteger(n) ? n : undefined
}

/** /games/$id?tab=plays&side=home: the report's tab, and whose players. */
export interface GameSearch {
  tab?: ResultTab
  side?: Side
}

const TABS: readonly ResultTab[] = ['box', 'players', 'plays', 'drives', 'scoring']
const POLLS: readonly PollKind[] = ['ap', 'coaches', 'cfp']
type RecruitingTab = 'board' | 'prospects' | 'class' | 'rankings'
const RECRUITING_TABS: readonly RecruitingTab[] = ['board', 'prospects', 'class', 'rankings']
type PortalView = 'plan' | 'at-risk' | 'entrants' | 'offers'
const PORTAL_VIEWS: readonly PortalView[] = ['plan', 'at-risk', 'entrants', 'offers']
const RECRUIT_STATUSES: readonly RecruitStatus[] = ['open', 'committed', 'signed', 'enrolled', 'gone']
const MOVE_GROUPS: readonly MoveGroup[] = ['signings', 'trades', 'cuts', 'tags', 'retirements', 'draft', 'roster']
const position = (value: unknown) => POSITIONS.find((p) => p.key === value)?.key

/** /recruiting?tab=prospects&position=QB&stars=4…: the tab, and the prospect list's filters and sort. */
export interface RecruitingSearch extends ProspectFilters {
  tab?: RecruitingTab
}

/** /portal?view=entrants&position=QB&status=open&min_overall=80: the view and the entrants' filters. */
export interface PortalSearch {
  view?: PortalView
  position?: string
  status?: string
  min_overall?: number
}

// The world's pages (M1) and exhibition games (M2): with or without a career (Layout gives them a
// light shell when there is none).
const browse = [
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/world',
    validateSearch: (search: Record<string, unknown>): WorldSearch => ({
      level: search.level === 'fcs' || search.level === 'nfl' ? search.level : undefined,
      q: text(search.q),
      conference: text(search.conference),
    }),
    component: WorldPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/teams/$key',
    validateSearch: unitSearch,
    component: TeamPage,
  }),
  createRoute({ getParentRoute: () => rootRoute, path: '/players/$id', component: PlayerPage }),
  // An exhibition game (M2): any two teams, an instant result.
  createRoute({ getParentRoute: () => rootRoute, path: '/exhibition', component: ExhibitionPage }),
  // A game watched live (M4): an exhibition's, or with a career one of its games.
  createRoute({ getParentRoute: () => rootRoute, path: '/live/$id', component: LivePage }),
]

// The career's pages (M3): they need a career (Layout shows the start page without one).
const career = [
  createRoute({ getParentRoute: () => rootRoute, path: '/', component: HomePage }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/roster',
    validateSearch: (search: Record<string, unknown>): RosterSearch => ({ ...unitSearch(search), view: search.view === 'depth' ? 'depth' : undefined }),
    component: RosterPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/schedule',
    validateSearch: (search: Record<string, unknown>): { season?: number } => ({ season: whole(search.season) }),
    component: SchedulePage,
  }),
  // The season a month at a time (?month=2026-10), and simming to a day.
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/calendar',
    validateSearch: (search: Record<string, unknown>): { month?: string } => ({
      month: typeof search.month === 'string' && /^\d{4}-\d{2}$/.test(search.month) ? search.month : undefined,
    }),
    component: CalendarPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/scoreboard',
    validateSearch: (search: Record<string, unknown>): { week?: number; season?: number; conference?: string } => ({
      week: whole(search.week),
      season: whole(search.season),
      conference: text(search.conference),
    }),
    component: ScoreboardPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/standings',
    validateSearch: (search: Record<string, unknown>): { conference?: string; season?: number } => ({
      conference: text(search.conference),
      season: whole(search.season),
    }),
    component: StandingsPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/rankings',
    validateSearch: (search: Record<string, unknown>): { poll?: PollKind; week?: number; season?: number } => ({
      poll: POLLS.find((p) => p === search.poll),
      week: whole(search.week),
      season: whole(search.season),
    }),
    component: RankingsPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/games/$id',
    validateSearch: (search: Record<string, unknown>): GameSearch => ({
      tab: TABS.find((t) => t === search.tab),
      side: search.side === 'home' || search.side === 'away' ? search.side : undefined,
    }),
    component: GamePage,
  }),
  createRoute({ getParentRoute: () => rootRoute, path: '/settings', component: SettingsPage }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/postseason',
    validateSearch: (search: Record<string, unknown>): { season?: number } => ({ season: whole(search.season) }),
    component: PostseasonPage,
  }),
  createRoute({ getParentRoute: () => rootRoute, path: '/history', component: HistoryPage }),
  // The honours (M9), reached from History: awards, the NFL Draft, records, the Hall of Fame.
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/awards',
    validateSearch: (search: Record<string, unknown>): { season?: number; conference?: string; aa?: number; ac?: number } => ({
      season: whole(search.season),
      conference: text(search.conference),
      aa: whole(search.aa), // which All-America team (1st, 2nd, 3rd)
      ac: whole(search.ac), // which all-conference team
    }),
    component: AwardsPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/draft',
    validateSearch: (search: Record<string, unknown>): { year?: number; round?: number } => ({
      year: whole(search.year),
      round: whole(search.round),
    }),
    component: DraftPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/records',
    validateSearch: (search: Record<string, unknown>): { scope?: 'fbs'; kind?: RecordKind } => ({
      scope: search.scope === 'fbs' ? 'fbs' : undefined,
      kind: search.kind === 'season' || search.kind === 'career' ? search.kind : undefined,
    }),
    component: RecordsPage,
  }),
  createRoute({ getParentRoute: () => rootRoute, path: '/hall-of-fame', component: HallOfFamePage }),
  // The national leaders and the weekly Heisman watch: ?view=heisman, ?group=Rushing, season, conference.
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/leaders',
    validateSearch: (search: Record<string, unknown>): { view?: 'heisman'; group?: 'Rushing' | 'Receiving' | 'Defense'; season?: number; conference?: string; league?: 'nfl' } => ({
      view: search.view === 'heisman' ? 'heisman' : undefined,
      group: search.group === 'Rushing' || search.group === 'Receiving' || search.group === 'Defense' ? search.group : undefined,
      season: whole(search.season),
      conference: text(search.conference),
      league: search.league === 'nfl' ? 'nfl' : undefined,
    }),
    component: LeadersPage,
  }),
  // The NFL season's pages (N2b): its scores, standings and power rankings, playoffs, awards and
  // box scores; the season, week and view kept in the address.
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl',
    validateSearch: (search: Record<string, unknown>): { week?: number; season?: number } => ({ week: whole(search.week), season: whole(search.season) }),
    component: NflScoreboardPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/standings',
    validateSearch: (search: Record<string, unknown>): { season?: number; conference?: 'nfc'; view?: 'power' } => ({
      season: whole(search.season),
      conference: search.conference === 'nfc' ? 'nfc' : undefined,
      view: search.view === 'power' ? 'power' : undefined,
    }),
    component: NflStandingsPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/playoffs',
    validateSearch: (search: Record<string, unknown>): { season?: number } => ({ season: whole(search.season) }),
    component: NflPlayoffsPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/awards',
    validateSearch: (search: Record<string, unknown>): { season?: number } => ({ season: whole(search.season) }),
    component: NflAwardsPage,
  }),
  // The NFL's front offices (N3): transactions, free agents, the draft and the user's former players.
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/transactions',
    validateSearch: (search: Record<string, unknown>): { season?: number; group?: MoveGroup; team?: string; offset?: number } => ({
      season: whole(search.season),
      group: MOVE_GROUPS.find((g) => g === search.group),
      team: text(search.team),
      offset: whole(search.offset),
    }),
    component: NflTransactionsPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/free-agents',
    validateSearch: (search: Record<string, unknown>): { position?: string } => ({ position: position(search.position) }),
    component: NflFreeAgentsPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/draft',
    validateSearch: (search: Record<string, unknown>): { year?: number; round?: number } => ({ year: whole(search.year), round: whole(search.round) }),
    component: NflDraftPage,
  }),
  createRoute({ getParentRoute: () => rootRoute, path: '/nfl/former', component: NflFormerPage }),
  // The user's own NFL front office (N4b): the cap and contracts, free agency, trades, the draft room.
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/office',
    validateSearch: (search: Record<string, unknown>): { tab?: OfficeTab; show?: 'expiring' | 'off'; sort?: 'overall' | 'position' | 'age' } => ({
      tab: (['contracts', 'assistant'] as const).find((t) => t === search.tab),
      show: (['expiring', 'off'] as const).find((s) => s === search.show),
      sort: (['overall', 'position', 'age'] as const).find((s) => s === search.sort),
    }),
    component: NflOfficePage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/market',
    validateSearch: (search: Record<string, unknown>): { view?: 'practice' | 'waivers'; position?: string } => ({
      view: (['practice', 'waivers'] as const).find((v) => v === search.view),
      position: position(search.position),
    }),
    component: NflMarketPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/trades',
    validateSearch: (search: Record<string, unknown>): { view?: 'offers'; club?: string; want?: number; pick?: number } => ({
      view: search.view === 'offers' ? 'offers' : undefined,
      club: text(search.club),
      want: whole(search.want),
      pick: whole(search.pick),
    }),
    component: NflTradesPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/draft-room',
    validateSearch: (search: Record<string, unknown>): { view?: RoomView; position?: string } => ({
      view: (['picks', 'needs', 'undrafted'] as const).find((v) => v === search.view),
      position: position(search.position),
    }),
    component: NflDraftRoomPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/nfl/games/$id',
    validateSearch: (search: Record<string, unknown>): GameSearch => ({
      tab: TABS.find((t) => t === search.tab),
      side: search.side === 'home' || search.side === 'away' ? search.side : undefined,
    }),
    component: NflGamePage,
  }),
  createRoute({ getParentRoute: () => rootRoute, path: '/alumni', component: AlumniPage }), // the program's alumni, beside the Hall of Fame
  // Management (M6): the playbook and game plan, and the staff. The depth chart is the roster's.
  createRoute({ getParentRoute: () => rootRoute, path: '/playbook', component: PlaybookPage }),
  createRoute({ getParentRoute: () => rootRoute, path: '/staff', component: StaffPage }),
  createRoute({ getParentRoute: () => rootRoute, path: '/coach', component: CoachPage }),
  // Recruiting (M7): ?tab=prospects|class|rankings and the prospects' filters, and a prospect's page.
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/recruiting',
    validateSearch: (search: Record<string, unknown>): RecruitingSearch => ({
      tab: RECRUITING_TABS.find((t) => t === search.tab),
      position: position(search.position),
      stars: whole(search.stars),
      state: text(search.state),
      min_interest: whole(search.min_interest),
      status: RECRUIT_STATUSES.find((s) => s === search.status),
      sort: search.sort === 'interest' ? 'interest' : undefined,
      realistic: search.realistic === true || search.realistic === 'true' ? true : undefined,
    }),
    component: RecruitingPage,
  }),
  createRoute({ getParentRoute: () => rootRoute, path: '/recruiting/$id', component: ProspectPage }),
  // The transfer portal and money (M8): ?view=plan|at-risk|entrants|offers and the entrants' filters.
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/portal',
    validateSearch: (search: Record<string, unknown>): PortalSearch => ({
      view: PORTAL_VIEWS.find((v) => v === search.view),
      position: position(search.position),
      status: text(search.status),
      min_overall: whole(search.min_overall),
    }),
    component: PortalPage,
  }),
  createRoute({ getParentRoute: () => rootRoute, path: '/finances', component: FinancesPage }),
  // Two people side by side: players (the roster, the portal, anyone's) and recruits.
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/compare',
    validateSearch: (search: Record<string, unknown>): CompareSearch => ({ a: personRef(search.a), b: personRef(search.b) }),
    component: ComparePage,
  }),
]

const routes = [
  // Layout shows the start page itself here, with or without a career.
  createRoute({ getParentRoute: () => rootRoute, path: '/start', component: () => null }),
  ...career,
  ...browse,
]

export const router = createRouter({ routeTree: rootRoute.addChildren(routes), defaultNotFoundComponent: NotFoundPage, scrollRestoration: true })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
