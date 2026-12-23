import { Alert, Button, Loader, Stack, Text } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams } from '@tanstack/react-router'
import { useMediaQuery } from '@mantine/hooks'
import { useCallback, useEffect, useState } from 'react'

import { useCareer, usePlaybooks } from '../api/hooks'
import type { LiveMode, Side } from '../api/types'
import GameReportView from '../components/game/GameReportView'
import GameSummaryCard from '../components/GameSummaryCard'
import FieldCanvas from '../components/live/FieldCanvas'
import FieldView from '../components/live/FieldView'
import LiveTabs from '../components/live/LiveTabs'
import PlayCallSheet from '../components/live/PlayCallSheet'
import PregameSheet, { type PregameChoice } from '../components/live/PregameSheet'
import ReplayBar, { ReplayButton } from '../components/live/ReplayBar'
import Scorebug from '../components/live/Scorebug'
import Segmented from '../components/Segmented'
import Toggle from '../components/Toggle'
import { careerTeam } from '../lib/career'
import type { ResultTab } from '../lib/exhibition'
import { SPEEDS } from '../lib/live/director'
import { callersOf, callsOf, setPrefs, useLivePrefs } from '../lib/live/settings'
import { useLiveGame } from '../lib/live/useLiveGame'
import { useLiveSound } from '../lib/live/sound'
import { usePageHeader } from '../lib/pageHeader'

const MODES: { value: LiveMode; label: string }[] = [
  { value: 'full', label: 'Full' },
  { value: 'highlights', label: 'Highlights' },
  { value: 'scores', label: 'Scores' },
]

// A game watched live (docs/LIVE.md, "Viewer"): the scorebug, the field (drawn by the director, a
// frame at a time), the controls (pause, speed, mode, a timeout, finish), the call sheet when the user
// owes a call, and the box score, play log and drives so far. When it's over, the final report;
// a career game then goes on with Continue (an NFL game back to the NFL's scores). Field view (the default on a phone) is the field alone,
// filling the screen; the user's own game starts with the pre-game sheet.

const COMPACT = '(max-width: 47.99em), (max-height: 31em)' // a phone, either way up
const pregameKey = (id: string) => `cfbcoach.live.pregame.${id}`
export default function LivePage() {
  const { id } = useParams({ from: '/live/$id' })
  const { view, director } = useLiveGame(id)
  useLiveSound()
  const navigate = useNavigate()
  const client = useQueryClient()
  const catalog = usePlaybooks()
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null
  const { home, away, shown } = view
  usePageHeader(home && away ? `${away.abbr} at ${home.abbr}` : 'Live')
  const [tab, setTab] = useState<ResultTab>('box')
  const [side, setSide] = useState<Side>('away')
  const prefs = useLivePrefs()
  const compact = !!useMediaQuery(COMPACT, false, { getInitialValueInEffect: false })
  const field = (prefs.view ?? (compact ? 'field' : 'detailed')) === 'field'
  // The pre-game sheet: the user's own game, before its first snap, once.
  const [pregameDone, setPregameDone] = useState(() => {
    try {
      return globalThis.sessionStorage?.getItem(pregameKey(id)) === '1'
    } catch {
      return false
    }
  })
  const pregame = !pregameDone && !!view.userSide && !!shown && shown.snap === 0 && !view.report
  useEffect(() => director.setHeld(pregame), [director, pregame])
  const kickOff = (choice: PregameChoice) => {
    director.setCallers(callersOf(choice.calls))
    director.setAsk({ fourth: choice.askFourth, try: choice.askTry })
    if (choice.mode !== view.mode) director.setMode(choice.mode)
    try {
      globalThis.sessionStorage?.setItem(pregameKey(id), '1')
    } catch {
      // private browsing: asked again if the page reloads
    }
    setPregameDone(true)
  }
  const playbookName = useCallback((kind: 'offense' | 'defense', key: string) => catalog.data?.[kind].find((p) => p.key === key)?.name ?? key, [catalog.data])

  if (view.error && !home) {
    return (
      <Alert color="red" variant="light" title="This game can’t be shown">
        {view.error}
      </Alert>
    )
  }
  if (!home || !away || !shown) {
    return (
      <Stack align="center" p="xl">
        <Loader />
        <Text c="dimmed">Getting the teams on the field…</Text>
      </Stack>
    )
  }
  if (view.report) {
    const career = view.gameId !== null
    const user = view.userSide !== null && view.userSide !== undefined // his own game, in either league
    return (
      <Stack gap="md" className="cc-live-final">
        <GameReportView
          report={view.report}
          tab={tab}
          onTab={setTab}
          side={side}
          onSide={setSide}
          playbookName={playbookName}
          actions={
            <>
              {view.gameId !== null && view.userSide && <GameSummaryCard gameId={view.gameId} />}
              <div className="cc-game-buttons">
                <Button
                  size="md"
                  onClick={() => {
                    void client.invalidateQueries()
                    void navigate({ to: view.nfl && !user ? '/nfl' : career ? '/' : '/exhibition' })
                  }}
                >
                  {view.nfl && !user ? 'Back to the NFL' : career ? 'Continue' : 'Back to the exhibition'}
                </Button>
              </div>
            </>
          }
        />
      </Stack>
    )
  }

  const user = view.userSide
  const offenseBook = user ? (user === 'home' ? home : away).offense : null
  const pregameSheet = <PregameSheet opened={pregame} gameCalls={callsOf(view.callers)} onStart={kickOff} home={home} away={away} gameId={view.gameId} />
  if (field) {
    return (
      <>
        <FieldView director={director} view={pregame ? { ...view, decision: null } : view} liveId={id} offenseBook={offenseBook} onDetailed={() => setPrefs({ view: 'detailed' })} onAnswer={(calls) => director.answer(calls)} />
        {pregameSheet}
      </>
    )
  }
  const timeoutsLeft = user ? shown.timeouts[user] : 0
  const between = view.phase === 'huddle' || view.phase === 'waiting'
  // a timeout is called before a down in regulation, once
  const canTimeout = between && !view.finishing && !view.clocks.frozen && shown.down !== null && shown.clock !== null
  const sheetClock = user
    ? { play: view.clocks.play, frozen: view.clocks.frozen, realtime: view.clocks.realtime, timeouts: timeoutsLeft, canTimeout, onTimeout: () => director.timeout() }
    : undefined
  return (
    <div className="cc-live">
      <Scorebug home={home} away={away} state={shown} clocks={view.clocks} />
      {view.connection === 'reconnecting' && (
        <Text size="sm" c="orange" role="status">
          Connection lost: reconnecting…
        </Text>
      )}
      {view.error && (
        <Alert color="red" variant="light">
          {view.error}
        </Alert>
      )}
      <FieldCanvas director={director} card={view.replay ? null : view.card} label={`The field: ${shown.ball_on}`} />
      {view.replay && <ReplayBar director={director} replay={view.replay} />}
      <div className="cc-live-controls">
        <Button size="md" variant={view.paused ? 'filled' : 'default'} onClick={() => director.setPaused(!view.paused)} aria-pressed={view.paused}>
          {view.paused ? 'Resume' : 'Pause'}
        </Button>
        {view.replays.length > 0 && !view.replay && <ReplayButton director={director} />}
        <Segmented label="Speed" options={SPEEDS.map((s) => ({ value: String(s), label: `${s}×` }))} value={String(view.speed)} onChange={(s) => director.setSpeed(Number(s))} />
        <Segmented label="Mode" options={MODES} value={view.mode} onChange={(m) => director.setMode(m)} />
        {user && (
          <Button size="md" variant="default" disabled={timeoutsLeft === 0 || !canTimeout} onClick={() => director.timeout()}>
            Timeout ({timeoutsLeft})
          </Button>
        )}
        <Button size="md" variant="default" onClick={() => setPrefs({ view: 'field' })}>
          Field view
        </Button>
        <Button size="md" variant="light" color="red" loading={view.finishing} onClick={() => director.finish()}>
          Finish game
        </Button>
      </div>
      {user && (
        <div className="cc-live-callers">
          <div className="cc-live-you-call" role="group" aria-label="You call">
            <span className="cc-live-you-call-label">You call</span>
            {(['offense', 'defense'] as const).map((unit) => {
              const on = view.callers[unit] === 'user'
              return (
                <button
                  key={unit}
                  type="button"
                  className="cc-live-caller"
                  aria-pressed={on}
                  data-on={on || undefined}
                  onClick={() => director.setCallers({ ...view.callers, [unit]: on ? 'ai' : 'user' })}
                >
                  <span className="cc-live-caller-name">{unit === 'offense' ? 'Offense' : 'Defense'}</span>
                  <span className="cc-live-caller-who">{on ? 'You' : unit === 'offense' ? 'OC' : 'DC'}</span>
                </button>
              )
            })}
          </div>
          <Segmented label="Clock while I choose" options={[{ value: 'realtime', label: 'Real time' }, { value: 'stopped', label: 'Stopped' }]} value={prefs.clock} onChange={(clock) => setPrefs({ clock })} />
          <details className="cc-live-ask">
            <summary>When the AI calls: ask me…</summary>
            <div className="cc-live-callers-body">
              <Toggle label="Ask me on 4th down" description="When the AI calls the offense." checked={view.ask.fourth} onChange={(fourth) => director.setAsk({ ...view.ask, fourth })} />
              <Toggle label="Ask me on tries" description="Kick or go for two." checked={view.ask.try} onChange={(on) => director.setAsk({ ...view.ask, try: on })} />
            </div>
          </details>
        </div>
      )}
      <LiveTabs
        home={home}
        away={away}
        log={view.log}
        drives={view.drives}
        manage={!!user && !!mine && (home.key === mine || away.key === mine)}
        plan={user ? view.plan : null}
        onPlan={(key, value) => director.setPlan(key, value)}
        replays={view.replay ? [] : view.replays}
        onReplay={(n) => director.startReplay(n)}
      />
      <PlayCallSheet
        decision={pregame || view.replay ? null : view.decision}
        liveId={id}
        offenseBook={offenseBook}
        onAnswer={(calls) => director.answer(calls)}
        clock={sheetClock}
        onReplay={view.replays.length > 0 ? () => director.startReplay() : undefined}
      />
      {pregameSheet}
    </div>
  )
}
