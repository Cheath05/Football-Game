import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useCareer, useHeismanWatch } from '../api/hooks'
import { type LeadersOut, useLeaders, useQuickResults } from '../api/league'
import { useNflLeaders } from '../api/nfl'
import ConferencePicker from '../components/ConferencePicker'
import HonourRow from '../components/HonourRow'
import QueryProblem from '../components/QueryProblem'
import SeasonPicker from '../components/SeasonPicker'
import Segmented from '../components/Segmented'
import { careerTeam } from '../lib/career'
import { shortDate } from '../lib/games'
import { usePageHeader } from '../lib/pageHeader'

type LeadersView = 'heisman'
type LeadersGroup = 'Passing' | 'Rushing' | 'Receiving' | 'Defense'
type GroupParam = Exclude<LeadersGroup, 'Passing'> // Passing is the default: no ?group
const LEADER_GROUPS: readonly LeadersGroup[] = ['Passing', 'Rushing', 'Receiving', 'Defense']

// The national leaders: the FBS's best in each stat, this season's (so far) or a past one's, across
// the FBS or in one conference; and the weekly Heisman watch, scored the way the vote is, with a
// reason for each. The view, group, season and conference are kept in the address.
export default function LeadersPage() {
  usePageHeader('Leaders', '/history')
  const search = useSearch({ from: '/leaders' })
  const navigate = useNavigate({ from: '/leaders' })
  const set = (next: { view?: LeadersView; group?: GroupParam; season?: number; conference?: string; league?: 'nfl' }) => void navigate({ search: (s) => ({ ...s, ...next }), replace: true })
  const view = search.view ?? 'stats'
  const nfl = search.league === 'nfl'
  return (
    <Stack gap="md">
      <div className="cc-section-head">
        <Title order={2}>Leaders</Title>
        {view === 'stats' && !nfl && <SeasonPicker value={search.season} onChange={(season) => set({ season })} />}
      </div>
      <Segmented
        label="League"
        grow
        options={[
          { value: 'college', label: 'College' },
          { value: 'nfl', label: 'NFL' },
        ]}
        value={nfl ? 'nfl' : 'college'}
        onChange={(v) => set(v === 'nfl' ? { league: 'nfl', view: undefined, conference: undefined, season: undefined } : { league: undefined, season: undefined })}
      />
      {!nfl && (
        <Segmented
          label="What to show"
          grow
          options={[
            { value: 'stats', label: 'National leaders' },
            { value: 'heisman', label: 'Heisman watch' },
          ]}
          value={view}
          onChange={(v) => set({ view: v === 'heisman' ? 'heisman' : undefined })}
        />
      )}
      {view === 'heisman' && !nfl ? <HeismanWatch /> : <Stats season={search.season} conference={nfl ? undefined : search.conference} group={search.group ?? 'Passing'} onPick={set} nfl={nfl} />}
    </Stack>
  )
}

function Stats({ season, conference, group, onPick, nfl = false }: { season?: number; conference?: string; group: LeadersGroup; onPick: (next: { group?: GroupParam; conference?: string }) => void; nfl?: boolean }) {
  const college = useLeaders(nfl ? undefined : season, conference)
  const pros = useNflLeaders(season, nfl)
  const leaders = nfl ? pros : college
  const own = useQuickResults().data?.own ?? null
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null
  if (leaders.error) return <QueryProblem error={leaders.error} onRetry={() => void leaders.refetch()} />
  const l = leaders.data
  if (!l) return <Skeleton h={480} radius="lg" />
  return (
    <>
      {!nfl && <ConferencePicker conferences={l.conferences} value={conference ?? null} mine={own} onChange={(c) => onPick({ conference: c ?? undefined })} />}
      <Segmented
        label="Stat group"
        variant="chips"
        options={LEADER_GROUPS.map((g) => ({ value: g, label: g }))}
        value={group}
        onChange={(g) => onPick({ group: g === 'Passing' ? undefined : g })}
      />
      <Text size="sm" c="dimmed">
        {nfl ? `${l.current ? `${l.season} so far` : `The ${l.season} season`}, the NFL’s regular season. Passer rating needs ${l.min_rating_attempts} attempts a team game.` : about(l)}
      </Text>
      {l.categories
        .filter((c) => c.group === group)
        .map((c) => (
          <section key={c.key} className="cc-stat-section" aria-labelledby={`leaders-${c.key}`}>
            <h3 className="cc-stat-title" id={`leaders-${c.key}`}>
              {c.label}
            </h3>
            {c.leaders.length === 0 ? (
              <p className="cc-stat-empty">{c.key === 'pass_rating' ? `No passer has ${l.min_rating_attempts} attempts a game yet.` : 'Nobody yet.'}</p>
            ) : (
              <ol className="cc-honours-list" aria-label={c.label}>
                {c.leaders.map((x) => (
                  <li key={x.player.id}>
                    <HonourRow lead={x.rank} player={x.player} team={x.team} line={x.line} figure={x.shown} mine={x.team.key === mine} />
                  </li>
                ))}
              </ol>
            )}
          </section>
        ))}
    </>
  )
}

function about(l: LeadersOut): string {
  const where = l.conference ? (l.conferences.find((c) => c.key === l.conference)?.short_name ?? l.conference) : 'the FBS'
  return `${l.current ? `${l.season} so far` : `The ${l.season} season`}, ${where}. Passer rating needs ${l.min_rating_attempts} attempts a team game.`
}

/** The Heisman watch: the leading candidates as the vote would score them now, from week 3 on. */
function HeismanWatch() {
  const watch = useHeismanWatch()
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null
  if (watch.error) return <QueryProblem error={watch.error} onRetry={() => void watch.refetch()} />
  const w = watch.data
  if (!w) return <Skeleton h={300} radius="lg" />
  return (
    <section className="cc-stat-section" aria-labelledby="leaders-heisman">
      <h3 className="cc-stat-title" id="leaders-heisman">
        {w.final ? `${w.season} Heisman vote` : `${w.season} Heisman watch`}
      </h3>
      <Text size="sm" c="dimmed">
        {w.final
          ? 'The vote is in: its top ten.'
          : `Scored the way the voters will score them: production at a premium position, winning, and a big stage, over the regular season and the conference title games. It predicts the vote, which still has its own surprises${w.heisman_day ? `; the Heisman is presented ${shortDate(w.heisman_day)}` : ''}.`}
      </Text>
      {w.players.length === 0 ? (
        <p className="cc-stat-empty">The Heisman watch starts once {w.starts_after ?? 2} weeks of the season have been played.</p>
      ) : (
        <ol className="cc-honours-list" aria-label={w.final ? 'Heisman vote' : 'Heisman watch'}>
          {w.players.map((p) => (
            <li key={p.rank}>
              <HonourRow lead={p.rank} player={p.player} team={p.team} line={p.reason ?? p.line} mine={p.team?.key === mine} />
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
