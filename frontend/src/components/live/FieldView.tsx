import { Button } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useEffect, useRef, useState } from 'react'

import { useRanks } from '../../api/hooks'
import type { LiveClientMessage, LiveDecision, LiveTeam, Side } from '../../api/types'
import { sheetTitle } from '../../lib/live/calls'
import { periodText, snapText, timeoutSlots } from '../../lib/live/bug'
import { clockText } from '../../lib/live/clock'
import { SPEEDS, type LiveDirector, type LiveView } from '../../lib/live/director'
import { CAMERAS, type CallChoice, callersOf, callsOf, setPrefs, useLivePrefs } from '../../lib/live/settings'
import { markColor } from '../../lib/teamColors'
import Segmented from '../Segmented'
import FieldCanvas from './FieldCanvas'
import PlayPicker from './PlayPicker'
import ReplayBar, { ReplayButton, ReplayList } from './ReplayBar'

// Field view (docs/LIVE.md, "Field view"): the field fills the screen, with a small scorebug over
// it and a menu button. Between snaps the teams jog to their huddles; a call the user owes slides
// up over the lower field as a see-through panel (along the right in landscape), with the picture
// cards, the play clock and a Timeout button; when the call isn't his, nothing pops up.

const CALLS: { value: CallChoice; label: string }[] = [
  { value: 'offense', label: 'Offense' },
  { value: 'defense', label: 'Defense' },
  { value: 'both', label: 'Both' },
  { value: 'watch', label: 'Watch' },
]

/** The same media query as the CSS: wide and short is landscape on a phone. */
export const LANDSCAPE = '(orientation: landscape) and (max-height: 31em)'

export default function FieldView({ director, view, liveId, offenseBook, onDetailed, onAnswer }: {
  director: LiveDirector
  view: LiveView
  liveId: string
  offenseBook: string | null
  onDetailed: () => void
  onAnswer: (calls: LiveClientMessage[]) => void
}) {
  const landscape = !!useMediaQuery(LANDSCAPE, false, { getInitialValueInEffect: false })
  const portraitPhone = !!useMediaQuery('(orientation: portrait) and (max-width: 47.99em)', false, { getInitialValueInEffect: false })
  const prefs = useLivePrefs()
  const [menu, setMenu] = useState(false)
  const panel = useRef<HTMLDivElement>(null)
  const home = view.home!
  const away = view.away!
  const shown = view.shown!
  const user = view.userSide
  // The panel slides away after the pick: the last call stays on screen while it goes. During a
  // replay it steps aside, and comes back with "Back to live".
  const owed = view.replay ? null : view.decision
  const [leaving, setLeaving] = useState<LiveDecision | null>(null)
  const [last, setLast] = useState<LiveDecision | null>(owed)
  if (owed !== last) {
    if (!owed && last) setLeaving(last)
    setLast(owed)
  }
  useEffect(() => {
    if (!leaving) return
    const timer = window.setTimeout(() => setLeaving(null), 260)
    return () => window.clearTimeout(timer)
  }, [leaving])
  const decision = owed ?? leaving
  const open = owed !== null

  // Keep the ball in the part of the field the panel leaves uncovered.
  useEffect(() => {
    const el = panel.current
    if (!el || !open) {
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
  }, [director, open, landscape])
  useEffect(() => () => director.setInset({ bottom: 0, right: 0 }), [director])
  // A replay's bar covers the bottom of the field: the camera keeps the ball above it.
  const replayBar = useRef<HTMLDivElement>(null)
  const replaying = view.replay !== null
  useEffect(() => {
    const el = replayBar.current
    if (!el || !replaying) return
    const measure = () => director.setInset({ bottom: el.offsetHeight, right: 0 })
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    return () => {
      watch.disconnect()
      director.setInset({ bottom: 0, right: 0 })
    }
  }, [director, replaying])

  const timeoutsLeft = user ? shown.timeouts[user] : 0
  const between = view.phase === 'huddle' || view.phase === 'waiting'
  const canTimeout = !!user && between && !view.finishing && !view.clocks.frozen && shown.down !== null && shown.clock !== null
  const clock = user
    ? { play: view.clocks.play, frozen: view.clocks.frozen, realtime: view.clocks.realtime, timeouts: timeoutsLeft, canTimeout, onTimeout: () => director.timeout() }
    : undefined
  return (
    <div className="cc-fv" data-landscape={landscape || undefined} data-replays={(view.replays.length > 0 && !view.replay) || undefined}>
      <FieldCanvas director={director} card={view.replay ? null : view.card} label={`The field: ${shown.ball_on}`} />
      <FieldBug home={home} away={away} view={view} />
      {view.replays.length > 0 && !view.replay && <ReplayButton director={director} className="cc-fv-replay-button" label="" />}
      <button type="button" className="cc-fv-menu-button" aria-label="Game menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>
        <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
        </svg>
      </button>
      {menu && (
        <div className="cc-fv-menu" role="group" aria-label="Game menu">
          <Button size="md" variant={view.paused ? 'filled' : 'default'} onClick={() => director.setPaused(!view.paused)} aria-pressed={view.paused}>
            {view.paused ? 'Resume' : 'Pause'}
          </Button>
          <Segmented label="Speed" grow options={SPEEDS.map((s) => ({ value: String(s), label: `${s}×` }))} value={String(view.speed)} onChange={(s) => director.setSpeed(Number(s))} />
          <Segmented label="Mode" grow options={[{ value: 'full', label: 'Full' }, { value: 'highlights', label: 'Highlights' }, { value: 'scores', label: 'Scores' }]} value={view.mode} onChange={(m) => director.setMode(m)} />
          {user && <Segmented label="I call" variant="chips" options={CALLS} value={callsOf(view.callers)} onChange={(calls) => director.setCallers(callersOf(calls))} />}
          {user && <Segmented label="Clock while I choose" grow options={[{ value: 'realtime', label: 'Real time' }, { value: 'stopped', label: 'Stopped' }]} value={prefs.clock} onChange={(c) => setPrefs({ clock: c })} />}
          <div className="cc-fv-menu-field">
            <span className="cc-fv-menu-label">Camera</span>
            <Segmented label="Camera" grow options={CAMERAS} value={prefs.camera} onChange={(camera) => setPrefs({ camera })} />
          </div>
          <ReplayList director={director} log={view.log} replays={view.replays} onPick={() => setMenu(false)} />
          <div className="cc-fv-menu-row">
            {user && (
              <Button size="md" variant="default" disabled={!canTimeout || timeoutsLeft === 0} onClick={() => director.timeout()}>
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
        </div>
      )}
      {portraitPhone && prefs.rotateHint && !decision && !menu && !view.replay && (
        <button type="button" className="cc-fv-hint" onClick={() => setPrefs({ rotateHint: false })}>
          <span>Rotate your phone for the best view</span>
          <span aria-hidden="true" className="cc-fv-hint-x">
            ×
          </span>
        </button>
      )}
      {decision && (
        <div ref={panel} className="cc-fv-panel" data-leaving={!open || undefined} role="dialog" aria-label={sheetTitle(decision)}>
          <div className="cc-fv-panel-head">
            <span className="cc-fv-panel-title">{sheetTitle(decision)}</span>
          </div>
          <div className="cc-fv-panel-body">
            <PlayPicker key={decision.snap} decision={decision} liveId={liveId} offenseBook={offenseBook} onAnswer={open ? onAnswer : () => undefined} clock={clock} />
          </div>
        </div>
      )}
      {view.replay && (
        <div ref={replayBar} className="cc-fv-replay">
          <ReplayBar director={director} replay={view.replay} />
        </div>
      )}
    </div>
  )
}

/** The scorebug over the field: both scores ("#12" before a top-25 team) and timeouts, the quarter,
 * the game clock and the play clock, the down and distance. */
function FieldBug({ home, away, view }: { home: LiveTeam; away: LiveTeam; view: LiveView }) {
  const state = view.shown!
  const ranks = useRanks()
  const rankOf = (t: LiveTeam) => t.rank ?? ranks.get(t.key) ?? null
  const named = (t: LiveTeam) => `${rankOf(t) ? `#${rankOf(t)} ` : ''}${t.abbr}`
  const team = (s: Side, t: LiveTeam) => (
    <div className="cc-fv-team" data-ball={state.offense === s || undefined} style={{ ['--cc-team' as string]: markColor([t.color_primary, t.color_secondary]) }}>
      <span className="cc-fv-abbr">
        {rankOf(t) && <span className="cc-bug-rank">#{rankOf(t)}</span>}
        {t.abbr}
      </span>
      <span className="cc-fv-score">{state[s]}</span>
      <span className="cc-bug-pips" aria-label={`${state.timeouts[s]} timeouts left`}>
        {timeoutSlots(state).map((i) => (
          <span key={i} data-left={i < state.timeouts[s] || undefined} />
        ))}
      </span>
    </div>
  )
  const down = snapText(state)
  const game = view.clocks.game
  const play = view.clocks.play
  return (
    <section className="cc-fv-bug" aria-label={`${named(away)} ${state.away}, ${named(home)} ${state.home}`}>
      {team('away', away)}
      <div className="cc-fv-mid">
        <span className="cc-fv-clock">
          {periodText(state)} <span data-testid="game-clock">{game !== null ? clockText(game) : (state.clock ?? '')}</span>
          {play !== null && (
            <span className="cc-bug-play" data-low={play <= 10 || undefined} data-frozen={view.clocks.frozen || undefined} aria-label={`Play clock ${Math.ceil(play - 1e-6)}`} data-testid="play-clock">
              {Math.max(0, Math.ceil(play - 1e-6))}
            </span>
          )}
        </span>
        {down && <span className="cc-fv-down">{down}</span>}
        {state.overtime && <span className="cc-bug-ot">{state.overtime.note}</span>}
      </div>
      {team('home', home)}
    </section>
  )
}
