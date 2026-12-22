import { NativeSelect, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'

import { useFreeAgents } from '../api/nflFront'
import { NflTabs } from '../components/NflNav'
import QueryProblem from '../components/QueryProblem'
import { shortDate } from '../lib/games'
import { dollars, experienceWords } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'
import { ratingColor } from '../lib/players'
import { POSITIONS } from '../lib/positions'

// The NFL's free agents, the best first (by position: ?position=), with their age, last club and what
// they ask a year.
export default function NflFreeAgentsPage() {
  usePageHeader('NFL free agents')
  const search = useSearch({ from: '/nfl/free-agents' })
  const navigate = useNavigate({ from: '/nfl/free-agents' })
  const agents = useFreeAgents(search.position)
  const data = agents.data
  if (agents.error && !data) return <QueryProblem error={agents.error} onRetry={() => void agents.refetch()} />
  return (
    <Stack gap="md">
      <Title order={2}>NFL free agents</Title>
      <NflTabs />
      {!data ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          <NativeSelect
            className="cc-select cc-season-pick"
            label="Position"
            size="md"
            value={search.position ?? ''}
            onChange={(e) => void navigate({ search: { position: e.currentTarget.value || undefined }, replace: true })}
            data={[
              { value: '', label: 'Any' },
              ...POSITIONS.filter((p) => data.counts[p.key] || p.key === search.position).map((p) => ({ value: p.key, label: `${p.key} (${data.counts[p.key] ?? 0})` })),
            ]}
          />
          <Text size="sm" c="dimmed">
            {data.total} without a team. Free agency opens {shortDate(data.opens)}, when expiring contracts run out.
          </Text>
          {data.players.length === 0 ? (
            <Text c="dimmed">Nobody.</Text>
          ) : (
            <ol className="cc-honours-list" aria-label="Free agents">
              {data.players.map((p) => (
                <li key={p.player.id}>
                  <Link to="/players/$id" params={{ id: String(p.player.id) }} className="cc-honour" data-lead>
                    <span className="cc-honour-lead">{p.player.position}</span>
                    <span className="cc-num cc-nfl-ovr" style={{ color: ratingColor(p.overall) }} aria-label={`Overall ${p.overall}`}>
                      {p.overall}
                    </span>
                    <span className="cc-honour-who">
                      <span className="cc-honour-name">{p.player.name}</span>
                      <span className="cc-honour-sub">
                        {[`Age ${p.age}`, experienceWords(p.years_pro), p.last_team ? `last with ${p.last_team.abbr}` : p.college].filter(Boolean).join(' · ')}
                      </span>
                    </span>
                    <span className="cc-honour-figure">
                      <span className="cc-num">{dollars(p.asks)}</span>
                      <span className="cc-figure-label">asks</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </Stack>
  )
}
