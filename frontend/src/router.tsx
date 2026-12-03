// Adapted from footsim frontend/src/router.tsx @124b08b
import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router'

import type { PollKind, Side } from './api/types'
import Layout from './components/Layout'
import type { ResultTab } from './lib/exhibition'
import { UNITS, type Unit } from './lib/positions'
import type { NavPath } from './nav'
import ComingSoonPage, { NotFoundPage } from './pages/ComingSoonPage'
import ExhibitionPage from './pages/ExhibitionPage'
import GamePage from './pages/GamePage'
import HomePage from './pages/HomePage'
import LivePage from './pages/LivePage'
import PlayerPage from './pages/PlayerPage'
import RankingsPage from './pages/RankingsPage'
import RosterPage from './pages/RosterPage'
import SchedulePage from './pages/SchedulePage'
import ScoreboardPage from './pages/ScoreboardPage'
import SettingsPage from './pages/SettingsPage'
import StandingsPage from './pages/StandingsPage'
import TeamPage from './pages/TeamPage'
import WorldPage from './pages/WorldPage'

const rootRoute = createRootRoute({ component: Layout })

// A page of the menu (nav.ts) that a later milestone brings: a placeholder that says which.
function placeholder<Path extends NavPath>(path: Path) {
  return createRoute({ getParentRoute: () => rootRoute, path, component: () => <ComingSoonPage to={path} /> })
}

const text = (value: unknown) => (typeof value === 'string' && value.trim() ? value : undefined)

/** /world?level=fcs&q=…: which division's teams, and the search, kept in the address so Back
 * returns to the same list. */
export interface WorldSearch {
  level?: 'fcs'
  q?: string
}

/** /teams/$key?unit=defense (and /roster): the roster's filter. */
export interface TeamSearch {
  unit?: Unit
}

const unitSearch = (search: Record<string, unknown>): TeamSearch => ({ unit: UNITS.find((u) => u.value === search.unit)?.value })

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

// The world's pages (M1) and exhibition games (M2): with or without a career (Layout gives them a
// light shell when there is none).
const browse = [
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/world',
    validateSearch: (search: Record<string, unknown>): WorldSearch => ({
      level: search.level === 'fcs' ? 'fcs' : undefined,
      q: text(search.q),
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
  createRoute({ getParentRoute: () => rootRoute, path: '/roster', validateSearch: unitSearch, component: RosterPage }),
  createRoute({ getParentRoute: () => rootRoute, path: '/schedule', component: SchedulePage }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/scoreboard',
    validateSearch: (search: Record<string, unknown>): { week?: number } => ({ week: whole(search.week) }),
    component: ScoreboardPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/standings',
    validateSearch: (search: Record<string, unknown>): { conference?: string } => ({ conference: text(search.conference) }),
    component: StandingsPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: '/rankings',
    validateSearch: (search: Record<string, unknown>): { poll?: PollKind; week?: number } => ({
      poll: POLLS.find((p) => p === search.poll),
      week: whole(search.week),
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
]

const routes = [
  // Layout shows the start page itself here, with or without a career.
  createRoute({ getParentRoute: () => rootRoute, path: '/start', component: () => null }),
  ...career,
  placeholder('/recruiting'),
  placeholder('/playbook'),
  placeholder('/postseason'),
  ...browse,
]

export const router = createRouter({ routeTree: rootRoute.addChildren(routes), defaultNotFoundComponent: NotFoundPage, scrollRestoration: true })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
