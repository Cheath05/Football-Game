import { Outlet, useNavigate, useRouter, useRouterState } from '@tanstack/react-router'
import { useState, type ReactNode } from 'react'

import { PageHeaderContext, type PageHeader } from '../lib/pageHeader'

// The frame around the world's pages and exhibition games when no career is loaded: a header with
// the way back (or home, to the start page) and the page's title, and no career menu or tab bar. It runs edge to
// edge in the iPhone app, so the header clears the status bar and the page the home indicator.
export default function BrowseShell() {
  const [header, setHeader] = useState<PageHeader>({ title: null, parent: null })
  const path = useRouterState({ select: (s) => s.location.pathname })
  const router = useRouter()
  const navigate = useNavigate()
  const top = path === '/world' || path === '/exhibition' // reached from the start page: Home, no Back
  const kind = path.startsWith('/teams/') ? 'Team' : path.startsWith('/players/') ? 'Player' : path === '/exhibition' ? 'Exhibition' : path.startsWith('/live/') ? 'Live' : 'Teams'
  const home = () => void navigate({ to: '/' })
  const back = () => {
    if (router.history.canGoBack()) router.history.back()
    else void navigate({ href: header.parent ?? '/world' })
  }

  return (
    <PageHeaderContext value={{ ...header, set: setHeader, inShell: true }}>
      <div className="cc-browse">
        <header className="cc-browse-bar">
          <div className="cc-browse-bar-inner">
            {top ? (
              <BarButton label="Home" onClick={home}>
                <HomeGlyph />
              </BarButton>
            ) : (
              <BarButton label="Back" onClick={back}>
                <BackGlyph />
              </BarButton>
            )}
            <h1 className="cc-browse-title">{header.title ?? kind}</h1>
            {!top && (
              <BarButton label="Home" onClick={home}>
                <HomeGlyph />
              </BarButton>
            )}
          </div>
        </header>
        <main className="cc-browse-body">
          <Outlet />
        </main>
      </div>
    </PageHeaderContext>
  )
}

function BarButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" className="cc-bar-button" aria-label={label} title={label} onClick={onClick}>
      {children}
    </button>
  )
}

const glyph = { viewBox: '0 0 24 24', width: 24, height: 24, fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true } as const

function BackGlyph() {
  return (
    <svg {...glyph}>
      <path d="M15 5.5 8.5 12l6.5 6.5" />
    </svg>
  )
}

function HomeGlyph() {
  return (
    <svg {...glyph} strokeWidth={1.8}>
      <path d="M4 11.5 12 4l8 7.5" />
      <path d="M6.5 10v9h11v-9" />
      <path d="M10 19v-5h4v5" />
    </svg>
  )
}
