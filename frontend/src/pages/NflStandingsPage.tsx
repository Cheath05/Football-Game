import { Alert, Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useNflStandings, type NflPowerRow } from '../api/nfl'
import StatTable from '../components/game/StatTable'
import NflDivisionTable from '../components/NflDivisionTable'
import { LeagueSwitch, NflTabs } from '../components/NflNav'
import NflSeasonPicker from '../components/NflSeasonPicker'
import QueryProblem from '../components/QueryProblem'
import TeamCell from '../components/TeamCell'
import { powerMove } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'

// The NFL's standings: each conference's four divisions in order by the NFL's tiebreakers (a tie
// counts half a win), or the weekly power rankings. The season, the conference and the view are kept
// in the address.
export default function NflStandingsPage() {
  usePageHeader('NFL standings')
  const search = useSearch({ from: '/nfl/standings' })
  const navigate = useNavigate({ from: '/nfl/standings' })
  const standings = useNflStandings(search.season)
  const data = standings.data
  const conf = search.conference ?? 'afc'

  if (standings.error && !data) return <QueryProblem error={standings.error} onRetry={() => void standings.refetch()} />
  return (
    <Stack gap="md">
      <div className="cc-section-head">
        <Title order={2}>NFL standings</Title>
        {data && (
          <NflSeasonPicker
            seasons={data.seasons}
            value={search.season}
            onChange={(season) =>
              void navigate({
                search: (s) => ({ ...s, season }),
                replace: true,
              })
            }
          />
        )}
      </div>
      <LeagueSwitch league="nfl" college="/standings" nfl="/nfl/standings" />
      <NflTabs />
      {!data ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          {data.note && <Alert variant="light">{data.note}</Alert>}
          <div className="cc-league-switch" role="group" aria-label="Show">
            {[...data.conferences.map((c) => ({ key: c.key, label: c.name })), { key: 'power', label: 'Power rankings' }].map((o) => {
              const on = search.view === 'power' ? o.key === 'power' : o.key === conf
              return (
                <button
                  key={o.key}
                  type="button"
                  className="cc-follow-chip"
                  aria-pressed={on}
                  data-on={on || undefined}
                  onClick={() =>
                    void navigate({
                      search: (s) =>
                        o.key === 'power'
                          ? { ...s, view: 'power' }
                          : {
                              ...s,
                              view: undefined,
                              conference: o.key === 'nfc' ? ('nfc' as const) : undefined,
                            },
                      replace: true,
                    })
                  }
                >
                  {o.label}
                </button>
              )
            })}
          </div>
          <div data-loading={standings.isPlaceholderData || undefined} className="cc-board">
            {search.view === 'power' ? (
              <Power rows={data.power} />
            ) : (
              data.conferences
                .filter((c) => c.key === conf)
                .map((c) => (
                  <Stack key={c.key} gap="md">
                    {c.divisions.map((d) => (
                      <NflDivisionTable key={d.name} name={d.name} rows={d.rows} />
                    ))}
                    <Text size="sm" c="dimmed">
                      z: won the division · x: in the playoffs. {data.final ? 'The seeds are set.' : 'Seeds as they stand:'} {c.seeds.map((s) => `${s.seed}. ${s.team.abbr}`).join(', ')}
                    </Text>
                  </Stack>
                ))
            )}
          </div>
        </>
      )}
    </Stack>
  )
}

function Power({ rows }: { rows: NflPowerRow[] }) {
  return (
    <StatTable
      title="Power rankings"
      note="From each team’s results and margins against its schedule, weighed with its roster early on."
      rows={rows}
      rowKey={(r) => r.team.key}
      first={{
        label: 'Team',
        value: (r) => <TeamCell team={r.team} rank={null} />,
      }}
      columns={[
        { label: 'RK', title: 'Rank', value: (r) => r.rank, sorted: true },
        {
          label: '+/-',
          title: 'Since last week',
          value: (r) => powerMove(r.rank, r.previous) || '–',
        },
        { label: 'REC', title: 'Record', value: (r) => r.record },
        {
          label: 'RTG',
          title: 'Points better than an average team',
          value: (r) => (r.rating > 0 ? `+${r.rating.toFixed(1)}` : r.rating.toFixed(1)),
        },
      ]}
      empty="No rankings yet."
    />
  )
}
