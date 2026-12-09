import { Card, Stack, Text, Title } from '@mantine/core'

import { type CallChoice, setPrefs, useLivePrefs } from '../../lib/live/settings'
import Segmented from '../Segmented'
import Toggle from '../Toggle'

/** Settings' "Watching games": the defaults the pre-game sheet starts from (kept on this device). */
export default function LivePrefsCard() {
  const prefs = useLivePrefs()
  return (
    <Card withBorder padding="lg">
      <Stack gap="sm">
        <div>
          <Title order={3}>Watching games</Title>
          <Text size="sm" c="dimmed">
            How a game you watch starts. You can change all of it before kickoff and during the game.
          </Text>
        </div>
        <Segmented
          label="I call"
          variant="chips"
          options={[
            { value: 'auto', label: 'Game’s default' },
            { value: 'offense', label: 'Offense' },
            { value: 'defense', label: 'Defense' },
            { value: 'both', label: 'Both' },
            { value: 'watch', label: 'Watch' },
          ]}
          value={prefs.calls ?? 'auto'}
          onChange={(v) => setPrefs({ calls: v === 'auto' ? null : (v as CallChoice) })}
        />
        <Segmented label="Clock while I choose" grow options={[{ value: 'realtime', label: 'Real time' }, { value: 'stopped', label: 'Stopped while I choose' }]} value={prefs.clock} onChange={(clock) => setPrefs({ clock })} />
        <Toggle
          label="Delay of game"
          description="When the play clock runs out on your call, take a 5-yard penalty (off: the OC’s call is snapped)."
          checked={prefs.delayOfGame}
          onChange={(delayOfGame) => setPrefs({ delayOfGame })}
        />
        <Segmented label="Watch" grow options={[{ value: 'full', label: 'Every play' }, { value: 'highlights', label: 'Highlights' }]} value={prefs.mode} onChange={(mode) => setPrefs({ mode })} />
        <Segmented
          label="View"
          grow
          options={[
            { value: 'auto', label: 'Automatic' },
            { value: 'field', label: 'Field view' },
            { value: 'detailed', label: 'Detailed' },
          ]}
          value={prefs.view ?? 'auto'}
          onChange={(v) => setPrefs({ view: v === 'auto' ? null : (v as 'field' | 'detailed') })}
        />
      </Stack>
    </Card>
  )
}
