import { Text } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useCareer } from '../api/hooks'
import { careerTeam } from '../lib/career'
import { TeamView, type Filter, type RosterView } from './TeamPage'

// The career's own team: its banner, ratings and roster, as the world's team page shows any team,
// and (M6) its depth chart (?view=depth).
export default function RosterPage() {
  const career = useCareer()
  const search = useSearch({ from: '/roster' })
  const navigate = useNavigate({ from: '/roster' })
  const team = career.data ? careerTeam(career.data.meta) : null
  if (!team) {
    return (
      <Text c="dimmed" p="md">
        This career doesn’t name its team yet.
      </Text>
    )
  }
  const setFilter = (next: Filter) => void navigate({ search: (s) => ({ ...s, unit: next === 'all' ? undefined : next }), replace: true })
  const setView = (next: RosterView) => void navigate({ search: (s) => ({ ...s, view: next === 'depth' ? 'depth' : undefined }), replace: true })
  return <TeamView teamKey={team} filter={search.unit ?? 'all'} onFilter={setFilter} own view={search.view ?? 'players'} onView={setView} />
}
