import { Alert, Card, Skeleton, Stack, Text, Title } from '@mantine/core'
import { useState } from 'react'

import { errorText } from '../api/client'
import { type CoachSettings, useSetAllowFiring } from '../api/coach'
import { useSaveSettings, useSettings } from '../api/hooks'
import type { CfpFormat } from '../api/types'
import FavoriteNflCard from '../components/FavoriteNflCard'
import LivePrefsCard from '../components/live/LivePrefsCard'
import QueryProblem from '../components/QueryProblem'
import QuickResultsCard from '../components/QuickResultsCard'
import Segmented from '../components/Segmented'
import Toggle from '../components/Toggle'
import UndoSim from '../components/UndoSim'
import { bossOf, useLeague } from '../lib/league'
import { usePageHeader } from '../lib/pageHeader'

const FORMATS: { value: CfpFormat; label: string; about: string }[] = [
  { value: 'auto', label: 'Auto', about: 'As the real playoff goes: 12 teams in 2026-27, 24 from 2027-28.' },
  { value: '12', label: '12 teams', about: 'Twelve teams every season: the top four seeds get a bye.' },
  { value: '24', label: '24 teams', about: 'Twenty-four teams every season: the top eight seeds get a bye.' },
]

// The career's settings: the College Football Playoff's size, and (a classic career) whether the
// athletic director can fire the coach (M9).
export default function SettingsPage() {
  usePageHeader('Settings')
  const settings = useSettings()
  const save = useSaveSettings()
  const [saved, setSaved] = useState(false)
  // The choice shows at once; the server's answer follows.
  const format = (save.isPending ? save.variables?.cfp_format : undefined) ?? settings.data?.cfp_format ?? 'auto'
  const about = FORMATS.find((f) => f.value === format)?.about

  if (settings.error) return <QueryProblem error={settings.error} onRetry={() => void settings.refetch()} />
  return (
    <Stack gap="md">
      <Title order={2}>Settings</Title>
      <Card withBorder padding="lg">
        <Stack gap="sm">
          <div>
            <Title order={3}>College Football Playoff</Title>
            <Text size="sm" c="dimmed">
              How many teams the playoff takes.
            </Text>
          </div>
          {!settings.data ? (
            <Skeleton h={52} radius="xl" />
          ) : (
            <Segmented
              label="Playoff format"
              grow
              options={FORMATS}
              value={format}
              onChange={(cfp_format) => {
                setSaved(false)
                void save.mutateAsync({ cfp_format }).then(() => setSaved(true), () => undefined)
              }}
            />
          )}
          <Text size="sm" c="dark.1" aria-live="polite">
            {about}
            {saved && !save.isPending && <span className="cc-saved"> Saved.</span>}
          </Text>
          {save.error && (
            <Alert color="red" variant="light">
              {errorText(save.error)}
            </Alert>
          )}
        </Stack>
      </Card>
      {settings.data && <Firing settings={settings.data as CoachSettings} />}
      <FavoriteNflCard />
      <QuickResultsCard />
      <LivePrefsCard />
      <Card withBorder padding="lg">
        <Stack gap="sm">
          <div>
            <Title order={3}>Undo last sim</Title>
            <Text size="sm" c="dimmed">
              Before every Continue the game keeps a copy of the career. Go back to it if a sim went badly.
            </Text>
          </div>
          <UndoSim />
        </Stack>
      </Card>
    </Stack>
  )
}

/** Job security: a coach career always has it; a classic one chooses. */
function Firing({ settings }: { settings: CoachSettings }) {
  const save = useSetAllowFiring()
  const boss = bossOf(useLeague())
  const on = (save.isPending ? save.variables?.allow_firing : undefined) ?? settings.allow_firing
  return (
    <Card withBorder padding="lg">
      <Stack gap="sm">
        <div>
          <Title order={3}>Job security</Title>
          <Text size="sm" c="dimmed">
            The {boss} expects a number of wins and sets a few goals each season; fall well short and the hot seat on Home heats up.
          </Text>
        </div>
        {settings.mode === 'coach' ? (
          <Text size="sm" c="dark.1">
            In a coach career he can always fire you after a bad season.
          </Text>
        ) : (
          <Toggle
            label="Allow firing"
            description={`Let the ${boss} fire you after a bad season, as in a coach career.`}
            checked={on}
            onChange={(allow_firing) => save.mutate({ cfp_format: settings.cfp_format, allow_firing })}
          />
        )}
        {save.error && (
          <Alert color="red" variant="light">
            {errorText(save.error)}
          </Alert>
        )}
      </Stack>
    </Card>
  )
}
