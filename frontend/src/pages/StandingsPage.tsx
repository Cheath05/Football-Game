import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useCareer, useStandings } from '../api/hooks'
import ConferencePicker from '../components/ConferencePicker'
import { LeagueSwitch } from '../components/NflNav'
import QueryProblem from '../components/QueryProblem'
import SeasonPicker from '../components/SeasonPicker'
import StandingsTable from '../components/StandingsTable'
import { careerTeam } from '../lib/career'
import { usePageHeader } from '../lib/pageHeader'

// The FBS conferences' standings: one picked (the user's own and the Power Four a tap away, the rest
// found by name), or all of them stacked; this season's or a past one's. The picks are kept in the
// address, so Back returns to them.
export default function StandingsPage() {
  usePageHeader('Standings')
  const search = useSearch({ from: '/standings' })
  const navigate = useNavigate({ from: '/standings' })
  const standings = useStandings(undefined, search.season)
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null
  const tables = standings.data?.tables ?? []
  const picked = search.conference ?? null
  const shown = picked ? tables.filter((t) => t.conference === picked) : tables
  const own = tables.find((t) => t.rows.some((r) => r.team.key === mine))?.conference ?? null

  if (standings.error) return <QueryProblem error={standings.error} onRetry={() => void standings.refetch()} />
  return (
    <Stack gap="md">
      <div className="cc-section-head">
        <Title order={2}>Standings</Title>
        <SeasonPicker value={search.season} onChange={(season) => void navigate({ search: (s) => ({ ...s, season }), replace: true })} />
      </div>
      <LeagueSwitch league="college" college="/standings" nfl="/nfl/standings" />
      {!standings.data ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          <ConferencePicker
            conferences={tables.map((t) => ({ key: t.conference, short_name: t.name }))}
            value={picked}
            mine={own}
            onChange={(conference) => void navigate({ search: (s) => ({ ...s, conference: conference ?? undefined }), replace: true })}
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
