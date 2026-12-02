// Adapted from footsim frontend/src/router.tsx @124b08b
import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router'

import Layout from './components/Layout'
import { UNITS, type Unit } from './lib/positions'
import type { NavPath } from './nav'
import ComingSoonPage, { NotFoundPage } from './pages/ComingSoonPage'
import PlayerPage from './pages/PlayerPage'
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

/** /teams/$key?unit=defense: the roster's filter. */
export interface TeamSearch {
  unit?: Unit
}

// The world's pages (M1): browsable with or without a career (Layout gives them a light shell
// when there is none).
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
    validateSearch: (search: Record<string, unknown>): TeamSearch => ({
      unit: UNITS.find((u) => u.value === search.unit)?.value,
    }),
    component: TeamPage,
  }),
  createRoute({ getParentRoute: () => rootRoute, path: '/players/$id', component: PlayerPage }),
]

const routes = [
  placeholder('/'),
  // Layout shows the start page itself here, with or without a career.
  createRoute({ getParentRoute: () => rootRoute, path: '/start', component: () => null }),
  placeholder('/roster'),
  placeholder('/schedule'),
  placeholder('/recruiting'),
  placeholder('/playbook'),
  placeholder('/rankings'),
  placeholder('/postseason'),
  placeholder('/settings'),
  ...browse,
]

export const router = createRouter({ routeTree: rootRoute.addChildren(routes), defaultNotFoundComponent: NotFoundPage, scrollRestoration: true })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
