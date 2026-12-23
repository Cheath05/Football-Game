import type { League } from './api/types'
import type { NavIcon } from './components/PhoneNav'

export interface NavEntry {
  to: string
  label: string
  icon: NavIcon
  tab: boolean // in the phone's tab bar; the rest are in its More sheet
}

// Every page of a career, in menu order: the side menu on a computer lists them all; a phone has
// the `tab` ones in its tab bar and the others under More. The router (router.tsx) has a route
// for each. NAV is a college coach's menu, NFL_NAV an NFL coach's (docs/NFL.md, N4a).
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

/** An NFL user's menu: his club's pages and the league's first, then college football's. */
export const NFL_NAV = [
  { to: '/', label: 'Home', icon: 'home', tab: true },
  { to: '/roster', label: 'Roster', icon: 'roster', tab: true },
  { to: '/schedule', label: 'Schedule', icon: 'schedule', tab: true },
  { to: '/nfl/office', label: 'Front office', icon: 'finances', tab: true },
  { to: '/nfl', label: 'Around the NFL', icon: 'nfl', tab: false },
  { to: '/calendar', label: 'Calendar', icon: 'calendar', tab: false },
  { to: '/playbook', label: 'Playbook', icon: 'playbook', tab: false },
  { to: '/staff', label: 'Coordinators', icon: 'staff', tab: false },
  { to: '/coach', label: 'Coach', icon: 'coach', tab: false },
  { to: '/history', label: 'History', icon: 'history', tab: false },
  { to: '/scoreboard', label: 'College scores', icon: 'scoreboard', tab: false },
  { to: '/standings', label: 'College standings', icon: 'standings', tab: false },
  { to: '/rankings', label: 'College rankings', icon: 'rankings', tab: false },
  { to: '/postseason', label: 'College playoff', icon: 'trophy', tab: false },
  { to: '/world', label: 'Teams', icon: 'teams', tab: false },
  { to: '/exhibition', label: 'Exhibition', icon: 'exhibition', tab: false },
  { to: '/settings', label: 'Settings', icon: 'settings', tab: false },
  { to: '/start', label: 'Save / Load', icon: 'saves', tab: false },
] as const satisfies readonly NavEntry[]

export type NavPath = (typeof NAV)[number]['to'] | (typeof NFL_NAV)[number]['to']
export type NavItemDef = (typeof NAV)[number] | (typeof NFL_NAV)[number]

/** The menu of the league he coaches in. */
export function navFor(league: League): readonly NavItemDef[] {
  return league === 'nfl' ? NFL_NAV : NAV
}

// The front office's own pages (docs/NFL.md, N4b), under /nfl beside the league's.
const OFFICE = ['/nfl/office', '/nfl/market', '/nfl/trades', '/nfl/draft-room']

/** Whether a menu entry is the page (or holds the page) at ``path``. */
export function isActive(to: NavPath, path: string, league: League): boolean {
  const nfl = league === 'nfl'
  if (to === '/') return path === '/'
  if (to === '/world') return isWorldPath(path)
  // a game opens from the schedule, in the league he coaches in
  if (to === '/schedule') return path.startsWith('/schedule') || path.startsWith(nfl ? '/nfl/games/' : '/games/')
  const office = OFFICE.some((p) => path.startsWith(p))
  if (to === '/nfl/office') return office
  if (to === '/nfl') return path.startsWith('/nfl') && !(nfl && (office || path.startsWith('/nfl/games/')))
  return path.startsWith(to)
}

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
