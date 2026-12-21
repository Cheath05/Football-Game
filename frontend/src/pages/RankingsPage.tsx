import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useCareer, useRankings } from '../api/hooks'
import type { PollKind, RankingRow } from '../api/types'
import CfpProjection from '../components/CfpProjection'
import QueryProblem from '../components/QueryProblem'
import SeasonPicker from '../components/SeasonPicker'
import Segmented from '../components/Segmented'
import TeamCell from '../components/TeamCell'
import WeekPicker from '../components/WeekPicker'
import { careerTeam } from '../lib/career'
import { count } from '../lib/players'
import { usePageHeader } from '../lib/pageHeader'

const POLLS: { value: PollKind; label: string }[] = [
  { value: 'ap', label: 'AP' },
  { value: 'coaches', label: 'Coaches' },
  { value: 'cfp', label: 'CFP' },
]

// The polls: the AP top 25, the coaches' poll and the playoff committee's ranking, a week at a time,
// with each team's move since the week before and the others receiving votes. The poll, the season
// and the week are kept in the address.
export default function RankingsPage() {
  usePageHeader('Rankings')
  const search = useSearch({ from: '/rankings' })
  const navigate = useNavigate({ from: '/rankings' })
  const poll = search.poll ?? 'ap'
  const rankings = useRankings(poll, search.week, search.season)
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null
  const data = rankings.data?.poll === poll ? rankings.data : undefined // not the last poll's while another loads

  return (
    <Stack gap="md">
      <div className="cc-section-head">
        <Title order={2}>Rankings</Title>
        <SeasonPicker value={search.season} onChange={(season) => void navigate({ search: (s) => ({ ...s, season, week: undefined }), replace: true })} />
      </div>
      <Segmented label="Poll" options={POLLS} value={poll} onChange={(next) => void navigate({ search: (s) => ({ season: s.season, poll: next === 'ap' ? undefined : next }), replace: true })} grow />
      {rankings.error && !data ? (
        <QueryProblem error={rankings.error} onRetry={() => void rankings.refetch()} />
      ) : !data ? (
        <Skeleton h={480} radius="lg" />
      ) : data.rows.length === 0 ? (
        <Text c="dimmed">{poll === 'cfp' ? 'The playoff committee hasn’t released a ranking yet this season.' : 'No poll yet.'}</Text>
      ) : (
        <>
          {data.weeks.length > 0 && (
            <WeekPicker
              options={data.weeks.map((w) => ({ value: w, label: data.week_labels?.[String(w)] ?? `Week ${w}` }))}
              value={data.week}
              onChange={(week) => void navigate({ search: (prev) => ({ ...prev, week }), replace: true })}
            />
          )}
          <ol className="cc-poll" aria-label={`${POLLS.find((p) => p.value === poll)?.label} rankings, week ${data.week}`}>
            {data.rows.map((row) => (
              <PollRow key={row.team.key} row={row} mine={row.team.key === mine} points={poll !== 'cfp'} first={data.week === data.weeks[0]} />
            ))}
          </ol>
          {data.others.length > 0 && (
            <Text size="sm" c="dimmed" className="cc-poll-others">
              <span className="cc-label">Others receiving votes</span>{' '}
              {data.others.map((o, i) => (
                <span key={o.team.key}>
                  {i > 0 && ', '}
                  {o.team.school} {count(o.points)}
                </span>
              ))}
            </Text>
          )}
          {poll === 'cfp' && !search.season && <CfpProjection mine={mine} />}
        </>
      )}
    </Stack>
  )
}

function PollRow({ row, mine, points, first }: { row: RankingRow; mine: boolean; points: boolean; first: boolean }) {
  return (
    <li className="cc-poll-row" data-mine={mine || undefined}>
      <span className="cc-poll-rank">{row.rank}</span>
      {first ? <span className="cc-move" /> : <Move rank={row.rank} previous={row.previous} />}
      <span className="cc-poll-team">
        <TeamCell team={row.team} rank={null} />
        <span className="cc-poll-record">{row.team.record}</span>
      </span>
      {points && (
        <span className="cc-poll-points">
          {row.points !== null && count(row.points)}
          {row.first_place ? <span className="cc-poll-first"> ({row.first_place})</span> : null}
        </span>
      )}
    </li>
  )
}

/** A team's move since the last poll: up, down, the same, or new to it. (The season's first poll,
 * the preseason's or the committee's first, has nothing to move from: PollRow leaves it blank.) */
function Move({ rank, previous }: { rank: number; previous: number | null }) {
  if (previous === null) {
    return (
      <span className="cc-move" data-move="new" title="Not ranked last week">
        NR
      </span>
    )
  }
  const by = previous - rank
  if (by === 0) {
    return (
      <span className="cc-move" data-move="same" title="The same as last week">
        –
      </span>
    )
  }
  return (
    <span className="cc-move" data-move={by > 0 ? 'up' : 'down'} title={`${by > 0 ? 'Up' : 'Down'} ${Math.abs(by)} from ${previous}`}>
      <span aria-hidden="true">{by > 0 ? '▲' : '▼'}</span>
      {Math.abs(by)}
    </span>
  )
}
