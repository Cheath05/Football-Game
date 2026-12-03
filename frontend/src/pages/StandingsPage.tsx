import { NativeSelect, Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useCareer, useStandings } from '../api/hooks'
import QueryProblem from '../components/QueryProblem'
import StandingsTable from '../components/StandingsTable'
import { careerTeam } from '../lib/career'
import { usePageHeader } from '../lib/pageHeader'

const ALL = ''

// The FBS conferences' standings: one picked, or all of them stacked. The pick is kept in the
// address.
export default function StandingsPage() {
  usePageHeader('Standings')
  const search = useSearch({ from: '/standings' })
  const navigate = useNavigate({ from: '/standings' })
  const standings = useStandings()
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null
  const tables = standings.data?.tables ?? []
  const picked = search.conference ?? ALL
  const shown = picked ? tables.filter((t) => t.conference === picked) : tables

  if (standings.error) return <QueryProblem error={standings.error} onRetry={() => void standings.refetch()} />
  return (
    <Stack gap="md">
      <Title order={2}>Standings</Title>
      {!standings.data ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          <NativeSelect
            className="cc-select cc-standings-pick"
            size="md"
            aria-label="Conference"
            value={picked}
            data={[{ value: ALL, label: 'All conferences' }, ...tables.map((t) => ({ value: t.conference, label: t.name }))]}
            onChange={(e) => void navigate({ search: { conference: e.currentTarget.value || undefined }, replace: true })}
          />
          {shown.length === 0 && <Text c="dimmed">No standings yet.</Text>}
          {shown.map((table) => (
            <StandingsTable key={table.conference} table={table} mine={mine} full />
          ))}
        </>
      )}
    </Stack>
  )
}
