// Adapted from footsim frontend/src/router.tsx @124b08b
import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router'

import Layout from './components/Layout'
import type { NavPath } from './nav'
import ComingSoonPage, { NotFoundPage } from './pages/ComingSoonPage'

const rootRoute = createRootRoute({ component: Layout })

// A page of the menu (nav.ts) that a later milestone brings: a placeholder that says which.
function placeholder<Path extends NavPath>(path: Path) {
  return createRoute({ getParentRoute: () => rootRoute, path, component: () => <ComingSoonPage to={path} /> })
}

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
]

export const router = createRouter({ routeTree: rootRoute.addChildren(routes), defaultNotFoundComponent: NotFoundPage })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
