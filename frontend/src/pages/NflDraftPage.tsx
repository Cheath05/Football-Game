import { NativeSelect, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'

import { useNflDraft, type NflDraftPick } from '../api/nflFront'
import { NflTabs } from '../components/NflNav'
import QueryProblem from '../components/QueryProblem'
import Segmented from '../components/Segmented'
import TeamCrest from '../components/TeamCrest'
import { briefColors, shortDate } from '../lib/games'
import { clubName } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'

// An NFL Draft by round (?year=&round=): each pick's club, player and college (linked), the user's
// school's players marked; or, once the order is set and before the draft, who picks when.
export default function NflDraftPage() {
  usePageHeader('NFL Draft')
  const search = useSearch({ from: '/nfl/draft' })
  const navigate = useNavigate({ from: '/nfl/draft' })
  const draft = useNflDraft(search.year)
  const d = draft.data
  if (draft.error && !d) return <QueryProblem error={draft.error} onRetry={() => void draft.refetch()} />
  const set = (next: { year?: number; round?: number }) => void navigate({ search: (s) => ({ ...s, ...next }), replace: true })
  const round = d?.rounds.find((r) => r.round === (search.round ?? 1)) ?? d?.rounds[0]
  return (
    <Stack gap="md">
      <div className="cc-section-head">
        <Title order={2}>{d?.year ? `${d.year} NFL Draft` : 'NFL Draft'}</Title>
        {d && d.years.length > 1 && (
          <NativeSelect
            className="cc-select cc-season-pick"
            size="md"
            aria-label="Draft year"
            value={String(d.year)}
            onChange={(e) => set({ year: Number(e.currentTarget.value), round: undefined })}
            data={d.years.map((y) => ({ value: String(y), label: String(y) }))}
          />
        )}
      </div>
      <NflTabs />
      {!d ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          <Text size="sm" c="dimmed">
            {d.held
              ? 'The teams pick in reverse order of the standings, the playoff teams last; trades and compensatory picks move it. Your school’s players are marked.'
              : `The draft is ${shortDate(d.opens)} to ${shortDate(d.closes)}. Its order is set when free agency opens in March.`}
          </Text>
          {round && (
            <>
              <div className="cc-wrap-chips">
                <Segmented label="Round" variant="chips" options={d.rounds.map((r) => ({ value: String(r.round), label: `Rd ${r.round}` }))} value={String(round.round)} onChange={(r) => set({ round: Number(r) })} />
              </div>
              <ol className="cc-honours-list" aria-label={`Round ${round.round}`}>
                {round.picks.map((p) => (
                  <li key={p.overall} className="cc-nfl-pick" data-mine={p.mine || undefined}>
                    <Pick pick={p} />
                  </li>
                ))}
              </ol>
            </>
          )}
          <Link className="cc-nfl-link" to="/draft" search={{}}>
            Your school’s draft history
          </Link>
        </>
      )}
    </Stack>
  )
}

function Pick({ pick: p }: { pick: NflDraftPick }) {
  const how = p.compensatory ? 'compensatory' : p.from ? `from ${p.from}` : null
  return (
    <>
      <span className="cc-honour-lead">{p.overall}</span>
      <TeamCrest abbr={p.team.abbr} colors={briefColors(p.team)} size={30} />
      <span className="cc-honour-who">
        {p.player ? (
          <Link to="/players/$id" params={{ id: String(p.player.id) }} className="cc-nfl-link cc-nfl-pick-name">
            <span>
              {p.player.name} <span className="cc-dim">{p.player.position}</span>
            </span>
          </Link>
        ) : (
          <span className="cc-honour-name">{clubName(p.team)}</span>
        )}
        <span className="cc-honour-sub">{[p.player ? clubName(p.team) : null, how].filter(Boolean).join(' · ')}</span>
        {p.college && (
          <Link to="/teams/$key" params={{ key: p.college.key }} className="cc-nfl-link cc-nfl-pick-college">
            {p.college.school}
          </Link>
        )}
      </span>
      {p.rated !== null && (
        <span className="cc-honour-figure">
          <span className="cc-num">{p.rated}</span>
          <span className="cc-figure-label">now</span>
        </span>
      )}
    </>
  )
}
