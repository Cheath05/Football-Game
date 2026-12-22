import { Button, NativeSelect, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import { useDraft } from '../api/hooks'
import type { DraftOut, DraftPick } from '../api/types'
import HonourRow from '../components/HonourRow'
import PageBack from '../components/PageBack'
import QueryProblem from '../components/QueryProblem'
import Segmented from '../components/Segmented'
import Tag from '../components/game/Tag'
import { clubName } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'

// The NFL Draft (M9): the coming class once the season is over (who declared), then the draft
// itself by round, the user's school's picks in it, and the school's draft history.
export default function DraftPage() {
  usePageHeader('NFL Draft', '/history')
  const search = useSearch({ from: '/draft' })
  const navigate = useNavigate({ from: '/draft' })
  const draft = useDraft(search.year)

  if (draft.error) return <QueryProblem error={draft.error} onRetry={() => void draft.refetch()} />
  const d = draft.data
  if (!d) return <Skeleton h={480} radius="lg" />
  const set = (next: { year?: number; round?: number }) => void navigate({ search: (s) => ({ ...s, ...next }), replace: true })
  const mine = d.team.key
  return (
    <Stack gap="lg" className="cc-honours">
      <PageBack parent="/history" />
      <div className="cc-section-head">
        <Title order={2}>{d.year ? `${d.year} NFL Draft` : 'NFL Draft'}</Title>
        <Link className="cc-nfl-link" to="/nfl/draft">
          By NFL team
        </Link>
        {d.years.length > 1 && (
          <NativeSelect
            className="cc-select cc-season-pick"
            aria-label="Draft year"
            value={String(d.year)}
            onChange={(e) => set({ year: Number(e.currentTarget.value), round: undefined })}
            data={d.years.map((y) => ({ value: String(y), label: String(y) }))}
          />
        )}
      </div>
      {d.upcoming && <Upcoming d={d} />}
      {d.year === null && !d.upcoming && (
        <Text c="dimmed">No draft yet. The class is set at the season’s end, and the draft is in late April.</Text>
      )}
      {d.year !== null && (
        <>
          <Picks title={`${d.team.school} in the ${d.year} draft`} picks={d.mine} empty={`Nobody from ${d.team.school} was drafted.`} mine={mine} id="mine" />
          <Rounds d={d} round={search.round ?? 1} onRound={(round) => set({ round })} />
        </>
      )}
      <History d={d} />
    </Stack>
  )
}

function PickRow({ pick, mine }: { pick: DraftPick; mine: string }) {
  return (
    <HonourRow
      lead={pick.overall}
      player={pick.player}
      team={pick.team}
      line={`Round ${pick.round}, pick ${pick.round_pick}${pick.nfl_team ? ` · ${clubName(pick.nfl_team)}` : ''}`}
      figure={pick.grade.toFixed(1)}
      figureLabel="grade"
      tags={pick.declared ? <Tag tone="plain">Underclassman</Tag> : undefined}
      mine={pick.team?.key === mine}
    />
  )
}

function Picks({ title, picks, empty, mine, id }: { title: string; picks: DraftPick[]; empty: string; mine: string; id: string }) {
  return (
    <section className="cc-stat-section" aria-labelledby={`${id}-title`}>
      <h3 className="cc-stat-title" id={`${id}-title`}>
        {title}
      </h3>
      {picks.length === 0 ? (
        <p className="cc-stat-empty">{empty}</p>
      ) : (
        <ol className="cc-honours-list" aria-label={title}>
          {picks.map((p) => (
            <li key={p.overall}>
              <PickRow pick={p} mine={mine} />
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

function Rounds({ d, round, onRound }: { d: DraftOut; round: number; onRound: (r: number) => void }) {
  const shown = d.rounds.find((r) => r.round === round) ?? d.rounds[0]
  if (!shown) return null
  return (
    <section className="cc-stat-section" aria-labelledby="rounds-title">
      <h3 className="cc-stat-title" id="rounds-title">
        Every pick
      </h3>
      <div className="cc-wrap-chips">
        <Segmented
          label="Round"
          variant="chips"
          options={d.rounds.map((r) => ({ value: String(r.round), label: `Rd ${r.round}` }))}
          value={String(shown.round)}
          onChange={(r) => onRound(Number(r))}
        />
      </div>
      <ol className="cc-honours-list" aria-label={`Round ${shown.round}`}>
        {shown.picks.map((p) => (
          <li key={p.overall}>
            <PickRow pick={p} mine={d.team.key} />
          </li>
        ))}
      </ol>
    </section>
  )
}

function Upcoming({ d }: { d: DraftOut }) {
  const [all, setAll] = useState(false)
  const u = d.upcoming
  if (!u) return null
  const top = all ? u.top : u.top.slice(0, 10)
  return (
    <section className="cc-stat-section" aria-labelledby="class-title">
      <h3 className="cc-stat-title" id="class-title">
        The {u.year} class
      </h3>
      <Text size="sm" c="dimmed">
        {u.entrants.toLocaleString('en-US')} players are eligible, {u.declared} of them underclassmen who declared. The draft is in late April, just before the
        new season: drafted players leave then.
      </Text>
      <ol className="cc-honours-list" aria-label="Top prospects">
        {top.map((p) => (
          <li key={p.player.id}>
            <HonourRow
              lead={p.rank}
              player={p.player}
              team={p.team}
              figure={p.grade.toFixed(1)}
              figureLabel="grade"
              tags={p.declared ? <Tag tone="plain">Declared</Tag> : undefined}
              mine={p.team?.key === d.team.key}
            />
          </li>
        ))}
      </ol>
      {u.top.length > 10 && (
        <Button variant="subtle" color="gray" onClick={() => setAll((x) => !x)} style={{ alignSelf: 'flex-start' }}>
          {all ? 'Show the top 10' : `Show the top ${u.top.length}`}
        </Button>
      )}
    </section>
  )
}

function History({ d }: { d: DraftOut }) {
  return (
    <section className="cc-stat-section" aria-labelledby="draft-history-title">
      <h3 className="cc-stat-title" id="draft-history-title">
        {d.team.school}’s draft history
      </h3>
      {d.history.length === 0 ? (
        <p className="cc-stat-empty">No players drafted yet.</p>
      ) : (
        <div className="cc-history">
          {d.history.map((y) => (
            <details key={y.year} className="cc-fold">
              <summary>
                <span className="cc-history-year">{y.year}</span>
                <span>
                  {y.count} drafted{y.first_round ? ` · ${y.first_round} in the first round` : ''}
                </span>
              </summary>
              <ol className="cc-honours-list cc-fold-list">
                {y.picks.map((p) => (
                  <li key={p.overall}>
                    <PickRow pick={p} mine={d.team.key} />
                  </li>
                ))}
              </ol>
            </details>
          ))}
        </div>
      )}
    </section>
  )
}
