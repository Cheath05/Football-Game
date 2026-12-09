import { Card, Stack, Text, Title } from '@mantine/core'

import { setPrefs, useLivePrefs } from '../../lib/live/settings'
import Segmented from '../Segmented'
import Toggle from '../Toggle'

/** Settings' "Watching games": how the clocks run when you call plays (kept on this device). */
export default function LivePrefsCard() {
  const prefs = useLivePrefs()
  return (
    <Card withBorder padding="lg">
      <Stack gap="sm">
        <div>
          <Title order={3}>Watching games</Title>
          <Text size="sm" c="dimmed">
            The clock when you call the plays. You can change it during a game too.
          </Text>
        </div>
        <Segmented label="Clock while I choose" grow options={[{ value: 'realtime', label: 'Real time' }, { value: 'stopped', label: 'Stopped while I choose' }]} value={prefs.clock} onChange={(clock) => setPrefs({ clock })} />
        <Toggle
          label="Delay of game"
          description="When the play clock runs out on your call, take a 5-yard penalty (off: the OC’s call is snapped)."
          checked={prefs.delayOfGame}
          onChange={(delayOfGame) => setPrefs({ delayOfGame })}
        />
      </Stack>
    </Card>
  )
}
