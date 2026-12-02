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
// The roster of the career's own team needs a career, so it comes with them (M3); M1's team and
// roster pages are the world's (Teams).
export const NAV = [
  { to: '/', label: 'Home', icon: 'home', tab: true, milestone: 'M3' },
  { to: '/roster', label: 'Roster', icon: 'roster', tab: true, milestone: 'M3' },
  { to: '/schedule', label: 'Schedule', icon: 'schedule', tab: true, milestone: 'M3' },
  { to: '/recruiting', label: 'Recruiting', icon: 'recruiting', tab: true, milestone: 'M7' },
  { to: '/world', label: 'Teams', icon: 'teams', tab: false, milestone: null },
  { to: '/playbook', label: 'Playbook', icon: 'playbook', tab: false, milestone: 'M6' },
  { to: '/rankings', label: 'Rankings', icon: 'rankings', tab: false, milestone: 'M3' },
  { to: '/postseason', label: 'Postseason', icon: 'trophy', tab: false, milestone: 'M5' },
  { to: '/settings', label: 'Settings', icon: 'settings', tab: false, milestone: 'M3' },
  { to: '/start', label: 'Save / Load', icon: 'saves', tab: false, milestone: null },
] as const satisfies readonly NavEntry[]

export type NavPath = (typeof NAV)[number]['to']

/** The world's pages: every team and player, browsable before a career starts (in a light shell of
 * their own) and during one (under Teams). */
export function isBrowsePath(path: string): boolean {
  return path === '/world' || path.startsWith('/world/') || path.startsWith('/teams/') || path.startsWith('/players/')
}
