import type { NavIcon } from './components/PhoneNav'

export interface NavEntry {
  to: string
  label: string
  icon: NavIcon
  tab: boolean // in the phone's tab bar; the rest are in its More sheet
}

// Every page of a career, in menu order: the side menu on a computer lists them all; a phone has
// the `tab` ones in its tab bar and the others under More. The router (router.tsx) has a route
// for each.
// Roster is the career's own team (the world's team page); Teams is every team in the world.
export const NAV = [
  { to: '/', label: 'Home', icon: 'home', tab: true },
  { to: '/roster', label: 'Roster', icon: 'roster', tab: true },
  { to: '/schedule', label: 'Schedule', icon: 'schedule', tab: true },
  { to: '/recruiting', label: 'Recruiting', icon: 'recruiting', tab: true },
  { to: '/calendar', label: 'Calendar', icon: 'calendar', tab: false },
  { to: '/scoreboard', label: 'Scoreboard', icon: 'scoreboard', tab: false },
  { to: '/standings', label: 'Standings', icon: 'standings', tab: false },
  { to: '/rankings', label: 'Rankings', icon: 'rankings', tab: false },
  { to: '/nfl', label: 'NFL', icon: 'nfl', tab: false },
  { to: '/world', label: 'Teams', icon: 'teams', tab: false },
  { to: '/exhibition', label: 'Exhibition', icon: 'exhibition', tab: false },
  { to: '/playbook', label: 'Playbook', icon: 'playbook', tab: false },
  { to: '/coach', label: 'Coach', icon: 'coach', tab: false },
  { to: '/staff', label: 'Staff', icon: 'staff', tab: false },
  { to: '/postseason', label: 'Postseason', icon: 'trophy', tab: false },
  { to: '/history', label: 'History', icon: 'history', tab: false },
  { to: '/portal', label: 'Portal', icon: 'portal', tab: false },
  { to: '/finances', label: 'Finances', icon: 'finances', tab: false },
  { to: '/settings', label: 'Settings', icon: 'settings', tab: false },
  { to: '/start', label: 'Save / Load', icon: 'saves', tab: false },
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
