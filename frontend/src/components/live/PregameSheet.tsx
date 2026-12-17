import { Button, Drawer, Modal, Stack, Text } from '@mantine/core'
import { useState } from 'react'

import { useRanks } from '../../api/hooks'
import type { LiveTeam } from '../../api/types'
import { useDevice } from '../../lib/device'
import { rankPrefix } from '../../lib/games'
import { type CallChoice, type ClockChoice, callersOf, setPrefs, useLivePrefs } from '../../lib/live/settings'
import ScoutingReport from '../ScoutingReport'
import Segmented from '../Segmented'
import Toggle from '../Toggle'

export interface PregameChoice {
  calls: CallChoice
  askFourth: boolean
  askTry: boolean
  clock: ClockChoice
  mode: 'full' | 'highlights'
}

const CALLS: { value: CallChoice; label: string }[] = [
  { value: 'offense', label: 'Offense' },
  { value: 'defense', label: 'Defense' },
  { value: 'both', label: 'Both' },
  { value: 'watch', label: 'Just watch' },
]

/** Before kickoff: the matchup ("#12 Michigan at #3 Ohio State"), what the user calls, when to ask
 * him, the clock while he chooses, and how much to watch. It starts from his saved choices (else the
 * game's own callers) and saves what he picks. */
export default function PregameSheet({ opened, gameCalls, onStart, home, away, gameId }: { opened: boolean; gameCalls: CallChoice; onStart: (choice: PregameChoice) => void; home?: LiveTeam; away?: LiveTeam; gameId?: number | null }) {
  const { phone } = useDevice()
  const ranks = useRanks()
  const named = (team: LiveTeam) => `${rankPrefix(team.rank ?? ranks.get(team.key))}${team.school}`
  const prefs = useLivePrefs()
  const [calls, setCalls] = useState<CallChoice>(prefs.calls ?? gameCalls)
  const [askFourth, setAskFourth] = useState(prefs.askFourth)
  const [askTry, setAskTry] = useState(prefs.askTry)
  const [clock, setClock] = useState<ClockChoice>(prefs.clock)
  const [mode, setMode] = useState<'full' | 'highlights'>(prefs.mode)
  const start = () => {
    setPrefs({ calls, askFourth, askTry, clock, mode })
    onStart({ calls, askFourth, askTry, clock, mode })
  }
  const callers = callersOf(calls)
  const body = (
    <Stack gap="md" className="cc-pregame">
      {home && away && (
        <Text fw={700} className="cc-pregame-matchup">
          {named(away)} at {named(home)}
        </Text>
      )}
      {!!gameId && opened && <ScoutingReport gameId={gameId} />}
      <div className="cc-pregame-row">
        <Text fw={700}>I call</Text>
        <Segmented label="I call" variant="chips" options={CALLS} value={calls} onChange={setCalls} />
      </div>
      {callers.offense === 'ai' && (
        <div className="cc-pregame-asks">
          <Toggle label="Ask me on 4th down" checked={askFourth} onChange={setAskFourth} />
          <Toggle label="Ask me on tries" description="Kick or go for two." checked={askTry} onChange={setAskTry} />
        </div>
      )}
      {calls !== 'watch' && (
        <div className="cc-pregame-row">
          <Text fw={700}>Clock while I choose</Text>
          <Segmented label="Clock while I choose" grow options={[{ value: 'realtime', label: 'Real time' }, { value: 'stopped', label: 'Stopped' }]} value={clock} onChange={setClock} />
          <Text size="xs" c="dimmed">
            {clock === 'realtime' ? 'The play clock runs while you pick, one second a second.' : 'The clocks wait while you pick.'}
          </Text>
        </div>
      )}
      <div className="cc-pregame-row">
        <Text fw={700}>Watch</Text>
        <Segmented label="Watch" grow options={[{ value: 'full', label: 'Every play' }, { value: 'highlights', label: 'Highlights' }]} value={mode} onChange={setMode} />
      </div>
      <Button size="lg" onClick={start}>
        Kick off
      </Button>
    </Stack>
  )
  if (phone) {
    return (
      <Drawer opened={opened} onClose={start} position="bottom" size="auto" title="Before kickoff" radius="lg" withCloseButton={false} classNames={{ content: 'cc-sheet', header: 'cc-sheet-head', title: 'cc-sheet-title', body: 'cc-sheet-body' }}>
        {body}
      </Drawer>
    )
  }
  return (
    <Modal opened={opened} onClose={start} title="Before kickoff" withCloseButton={false} size="md" centered>
      {body}
    </Modal>
  )
}
