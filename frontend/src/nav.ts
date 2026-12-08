import type { NavIcon } from './components/PhoneNav'

export interface NavEntry {
  to: string
  label: string
  icon: NavIcon
  tab: boolean // in the phone's tab bar; the rest are in its More sheet
  milestone: string | null // the milestone that brings the page; until then its route is a placeholder
}

// Every page of a career, in menu order: the side menu on a computer lists them all; a phone has
// the `tab` ones in its tab bar and the others under More. The router (router.tsx) has a route
// for each. When a milestone brings a page, give its route the page and set `milestone` to null.
// Roster is the career's own team (the world's team page); Teams is every team in the world.
export const NAV = [
  { to: '/', label: 'Home', icon: 'home', tab: true, milestone: null },
  { to: '/roster', label: 'Roster', icon: 'roster', tab: true, milestone: null },
  { to: '/schedule', label: 'Schedule', icon: 'schedule', tab: true, milestone: null },
  { to: '/recruiting', label: 'Recruiting', icon: 'recruiting', tab: true, milestone: null },
  { to: '/scoreboard', label: 'Scoreboard', icon: 'scoreboard', tab: false, milestone: null },
  { to: '/standings', label: 'Standings', icon: 'standings', tab: false, milestone: null },
  { to: '/rankings', label: 'Rankings', icon: 'rankings', tab: false, milestone: null },
  { to: '/world', label: 'Teams', icon: 'teams', tab: false, milestone: null },
  { to: '/exhibition', label: 'Exhibition', icon: 'exhibition', tab: false, milestone: null },
  { to: '/playbook', label: 'Playbook', icon: 'playbook', tab: false, milestone: null },
  { to: '/coach', label: 'Coach', icon: 'coach', tab: false, milestone: null },
  { to: '/staff', label: 'Staff', icon: 'staff', tab: false, milestone: null },
  { to: '/postseason', label: 'Postseason', icon: 'trophy', tab: false, milestone: null },
  { to: '/history', label: 'History', icon: 'history', tab: false, milestone: null },
  { to: '/portal', label: 'Portal', icon: 'portal', tab: false, milestone: null },
  { to: '/finances', label: 'Finances', icon: 'finances', tab: false, milestone: null },
  { to: '/settings', label: 'Settings', icon: 'settings', tab: false, milestone: null },
  { to: '/start', label: 'Save / Load', icon: 'saves', tab: false, milestone: null },
] as const satisfies readonly NavEntry[]

export type NavPath = (typeof NAV)[number]['to']

/** The world's pages: every team and player, browsable before a career starts and during one (under
 * Teams). */
export function isWorldPath(path: string): boolean {
  return path === '/world' || path.startsWith('/world/') || path.startsWith('/teams/') || path.startsWith('/players/')
}

/** The pages that work without a career, in a light shell of their own (BrowseShell): the world's
 * pages, exhibition games and watching one live. With a career they are pages of its menu. */
export function isBrowsePath(path: string): boolean {
  return isWorldPath(path) || path === '/exhibition' || path.startsWith('/live/')
}
