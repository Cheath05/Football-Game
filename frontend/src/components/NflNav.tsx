import { Link, useRouterState } from '@tanstack/react-router'

import { NFL_TABS } from '../lib/nfl'

/** The NFL pages' tabs (scores, standings, playoffs, awards), each a link of its own. */
export function NflTabs() {
  const path = useRouterState({ select: (s) => s.location.pathname })
  return (
    <nav className="cc-nfl-tabs" aria-label="NFL pages">
      {NFL_TABS.map((tab) => (
        <Link key={tab.to} to={tab.to} className="cc-follow-chip cc-nfl-tab" data-on={path === tab.to || undefined} aria-current={path === tab.to ? 'page' : undefined}>
          {tab.label}
        </Link>
      ))}
    </nav>
  )
}

/** College football or the NFL, on the pages both have (the scoreboard and the standings). */
export function LeagueSwitch({ league, college, nfl }: { league: 'college' | 'nfl'; college: '/scoreboard' | '/standings' | '/leaders'; nfl: '/nfl' | '/nfl/standings' | '/leaders' }) {
  return (
    <div className="cc-league-switch" role="group" aria-label="League">
      <Link
        to={college}
        search={college === '/leaders' ? {} : undefined}
        className="cc-follow-chip"
        data-on={league === 'college' || undefined}
        aria-current={league === 'college' ? 'page' : undefined}
      >
        College
      </Link>
      <Link
        to={nfl}
        search={nfl === '/leaders' ? { league: 'nfl' } : undefined}
        className="cc-follow-chip"
        data-on={league === 'nfl' || undefined}
        aria-current={league === 'nfl' ? 'page' : undefined}
      >
        NFL
      </Link>
    </div>
  )
}
