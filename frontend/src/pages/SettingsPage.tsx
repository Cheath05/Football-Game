import { Alert, Card, Skeleton, Stack, Text, Title } from '@mantine/core'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useSaveSettings, useSettings } from '../api/hooks'
import type { CfpFormat } from '../api/types'
import QueryProblem from '../components/QueryProblem'
import Segmented from '../components/Segmented'
import { usePageHeader } from '../lib/pageHeader'

const FORMATS: { value: CfpFormat; label: string; about: string }[] = [
  { value: 'auto', label: 'Auto', about: 'As the real playoff goes: 12 teams in 2026-27, 24 from 2027-28.' },
  { value: '12', label: '12 teams', about: 'Twelve teams every season: the top four seeds get a bye.' },
  { value: '24', label: '24 teams', about: 'Twenty-four teams every season: the top eight seeds get a bye.' },
]

// The career's settings: for now, the College Football Playoff's size.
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
    </Stack>
  )
}
