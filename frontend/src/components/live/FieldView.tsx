import { Button } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useEffect, useRef, useState } from 'react'

import type { LiveClientMessage, LiveTeam, Side } from '../../api/types'
import { downAndDistance, periodLabel } from '../../lib/gameReport'
import { SPEEDS, type LiveDirector, type LiveView } from '../../lib/live/director'
import { clockText } from '../../lib/live/clock'
import { setPrefs, useLivePrefs } from '../../lib/live/settings'
import Segmented from '../Segmented'
import FieldCanvas from './FieldCanvas'
import PlayPicker, { sheetTitle } from './PlayPicker'

// Field view (docs/LIVE.md, "Field view"): the field fills the screen with a small scorebug over it
// and a menu button; a call the user owes slides up over the lower part of the field (or along the
// right in landscape) as a see-through panel with the play clock and a Timeout button.

export default function FieldView({ director, view, liveId, offenseBook, onDetailed, onAnswer }: {
  director: LiveDirector
  view: LiveView
  liveId: string
  offenseBook: string | null
  onDetailed: () => void
  onAnswer: (calls: LiveClientMessage[]) => void
}) {
  const landscape = !!useMediaQuery('(orientation: landscape)', false, { getInitialValueInEffect: false })
  const prefs = useLivePrefs()
  const [menu, setMenu] = useState(false)
  const panel = useRef<HTMLDivElement>(null)
  const home = view.home!
  const away = view.away!
  const shown = view.shown!
  const user = view.userSide
  const decision = view.decision

  // Keep the line of scrimmage in the part of the field the panel leaves uncovered.
  useEffect(() => {
    const el = panel.current
    if (!el || !decision) {
      director.setInset({ bottom: 0, right: 0 })
      return
    }
    const measure = () => director.setInset(landscape ? { bottom: 0, right: el.offsetWidth } : { bottom: el.offsetHeight, right: 0 })
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    return () => {
      watch.disconnect()
      director.setInset({ bottom: 0, right: 0 })
    }
  }, [director, decision, landscape])

  const timeoutsLeft = user ? shown.timeouts[user] : 0
  const between = view.phase === 'huddle' || view.phase === 'waiting'
  const canTimeout = !!user && timeoutsLeft > 0 && between && !view.finishing && !view.clocks.frozen
  return (
    <div className="cc-fv" data-landscape={landscape || undefined}>
      <FieldCanvas director={director} card={view.card} label={`The field: ${shown.ball_on}`} />
      <FieldBug home={home} away={away} view={view} />
      <button type="button" className="cc-fv-menu-button" aria-label="Game menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>
        <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
        </svg>
      </button>
      {menu && (
        <div className="cc-fv-menu" role="menu" aria-label="Game menu">
          <Button size="md" variant={view.paused ? 'filled' : 'default'} onClick={() => director.setPaused(!view.paused)} aria-pressed={view.paused}>
            {view.paused ? 'Resume' : 'Pause'}
          </Button>
          <Segmented label="Speed" grow options={SPEEDS.map((s) => ({ value: String(s), label: `${s}×` }))} value={String(view.speed)} onChange={(s) => director.setSpeed(Number(s))} />
          <Segmented label="Mode" grow options={[{ value: 'full', label: 'Full' }, { value: 'highlights', label: 'Highlights' }, { value: 'scores', label: 'Scores' }]} value={view.mode} onChange={(m) => director.setMode(m)} />
          {user && (
            <Segmented label="Clock" grow options={[{ value: 'realtime', label: 'Real time' }, { value: 'stopped', label: 'Stopped while I choose' }]} value={prefs.clock} onChange={(c) => setPrefs({ clock: c })} />
          )}
          {user && (
            <Button size="md" variant="default" disabled={!canTimeout} onClick={() => director.timeout()}>
              Timeout ({timeoutsLeft})
            </Button>
          )}
          <Button
            size="md"
            variant="default"
            onClick={() => {
              setMenu(false)
              onDetailed()
            }}
          >
            Detailed view
          </Button>
          <Button size="md" variant="light" color="red" loading={view.finishing} onClick={() => director.finish()}>
            Finish game
          </Button>
        </div>
      )}
      {!landscape && prefs.rotateHint && !decision && (
        <button type="button" className="cc-fv-hint" onClick={() => setPrefs({ rotateHint: false })}>
          Rotate your phone for the best view <span aria-hidden="true">×</span>
        </button>
      )}
      {decision && (
        <div ref={panel} className="cc-fv-panel" role="dialog" aria-label={sheetTitle(decision)}>
          <div className="cc-fv-panel-head">
            <span className="cc-fv-panel-title">{sheetTitle(decision)}</span>
            {view.clocks.play !== null && (
              <span className="cc-fv-playclock" data-low={(view.clocks.play ?? 99) <= 5 || undefined} aria-label={`Play clock ${Math.ceil(view.clocks.play)}`}>
                {Math.ceil(view.clocks.play)}
              </span>
            )}
            {user && (
              <Button size="sm" variant="default" className="cc-fv-timeout" disabled={!canTimeout} onClick={() => director.timeout()}>
                Timeout
              </Button>
            )}
          </div>
          <div className="cc-fv-panel-body">
            <PlayPicker key={decision.snap} decision={decision} liveId={liveId} offenseBook={offenseBook} onAnswer={onAnswer} />
          </div>
        </div>
      )}
    </div>
  )
}

/** The scorebug over the field: both scores, the quarter, the game clock and play clock, down and
 * distance, timeouts as pips. */
export function FieldBug({ home, away, view }: { home: LiveTeam; away: LiveTeam; view: LiveView }) {
  const state = view.shown!
  const team = (s: Side, t: LiveTeam) => (
    <div className="cc-fv-team" data-ball={state.offense === s || undefined} style={{ ['--cc-team' as string]: t.color_primary }}>
      <span className="cc-fv-abbr">{t.abbr}</span>
      <span className="cc-fv-score">{state[s]}</span>
      <span className="cc-bug-pips" aria-label={`${state.timeouts[s]} timeouts left`}>
        {[0, 1, 2].map((i) => (
          <span key={i} data-left={i < state.timeouts[s] || undefined} />
        ))}
      </span>
    </div>
  )
  const down = downAndDistance({ down: state.down, distance: state.distance, yardline: state.yardline } as Parameters<typeof downAndDistance>[0])
  const game = view.clocks.game
  return (
    <section className="cc-fv-bug" aria-label={`${away.abbr} ${state.away}, ${home.abbr} ${state.home}`}>
      {team('away', away)}
      {team('home', home)}
      <div className="cc-fv-mid">
        <span className="cc-fv-clock">
          {state.period <= 4 ? `Q${state.period}` : periodLabel(state.period)} {game !== null ? clockText(game) : (state.clock ?? '')}
        </span>
        {view.clocks.play !== null && <span className="cc-fv-pc">{Math.ceil(view.clocks.play)}</span>}
      </div>
      {down && <span className="cc-fv-down">{down}</span>}
    </section>
  )
}
