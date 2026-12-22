import { Card, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'

import { useNflAwards, type NflAwardEntry } from '../api/nfl'
import StatTable from '../components/game/StatTable'
import { NflTabs } from '../components/NflNav'
import NflSeasonPicker from '../components/NflSeasonPicker'
import QueryProblem from '../components/QueryProblem'
import TeamCell from '../components/TeamCell'
import { shortDate } from '../lib/games'
import { usePageHeader } from '../lib/pageHeader'

// The NFL's season awards: the MVP, Offensive and Defensive Player of the Year, the two Rookie of
// the Year awards (each with its finalists) and the Super Bowl MVP, and the All-Pro teams.
export default function NflAwardsPage() {
  usePageHeader('NFL awards')
  const search = useSearch({ from: '/nfl/awards' })
  const navigate = useNavigate({ from: '/nfl/awards' })
  const awards = useNflAwards(search.season)
  const data = awards.data

  if (awards.error && !data) return <QueryProblem error={awards.error} onRetry={() => void awards.refetch()} />
  return (
    <Stack gap="md">
      <div className="cc-section-head">
        <Title order={2}>NFL awards</Title>
        {data && <NflSeasonPicker seasons={data.seasons} value={search.season} onChange={(season) => void navigate({ search: { season }, replace: true })} />}
      </div>
      <NflTabs />
      {!data ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          {data.awards.length === 0 && (
            <Text c="dimmed">
              The All-Pro teams are named {shortDate(data.all_pro_date)}, the awards at NFL Honors {shortDate(data.honors_date)}.
            </Text>
          )}
          {data.awards.map((a) => (
            <Card key={a.key} withBorder padding="lg">
              <Stack gap={6}>
                <Text size="sm" c="dimmed">
                  {a.name}
                </Text>
                <Entry entry={a.winner} />
                {a.finalists.length > 0 && (
                  <Text size="sm" c="dimmed">
                    Finalists: {a.finalists.map((f) => `${f.player.name} (${f.team?.abbr ?? 'FA'})`).join(', ')}
                  </Text>
                )}
              </Stack>
            </Card>
          ))}
          {data.all_pro.map((t) => (
            <StatTable
              key={t.team}
              title={`All-Pro ${t.team === 1 ? 'first' : 'second'} team`}
              rows={t.players}
              rowKey={(r) => `${r.slot}-${r.player.id}`}
              first={{
                label: 'Player',
                value: (r) => <PlayerLink entry={r} />,
              }}
              columns={[
                {
                  label: 'POS',
                  title: 'Position',
                  value: (r) => r.slot,
                  align: 'left',
                },
                {
                  label: 'TEAM',
                  title: 'Team',
                  value: (r) => r.team?.abbr ?? '–',
                  align: 'left',
                },
                {
                  label: 'SEASON',
                  title: 'His season',
                  value: (r) => r.line || '–',
                  align: 'left',
                },
              ]}
              empty="Not named yet."
            />
          ))}
        </>
      )}
    </Stack>
  )
}

function PlayerLink({ entry }: { entry: NflAwardEntry }) {
  return (
    <Link className="cc-nfl-link" to="/players/$id" params={{ id: String(entry.player.id) }}>
      {entry.player.name}
    </Link>
  )
}

function Entry({ entry }: { entry: NflAwardEntry }) {
  return (
    <div>
      <Text fw={600}>
        {entry.player.position} <PlayerLink entry={entry} />
      </Text>
      {entry.team && <TeamCell team={entry.team} rank={null} />}
      {entry.line && (
        <Text size="sm" c="dimmed">
          {entry.line}
        </Text>
      )}
    </div>
  )
}
