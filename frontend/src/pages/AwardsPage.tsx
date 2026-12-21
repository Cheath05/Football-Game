import { NativeSelect, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'

import { useAwards, useCareer, useHeismanWatch } from '../api/hooks'
import type { AllTeam, AwardEntry, AwardsOut } from '../api/types'
import HonourRow from '../components/HonourRow'
import PageBack from '../components/PageBack'
import QueryProblem from '../components/QueryProblem'
import Segmented from '../components/Segmented'
import Tag from '../components/game/Tag'
import { careerTeam } from '../lib/career'
import { shortDate } from '../lib/games'
import { usePageHeader } from '../lib/pageHeader'

// The season's awards (M9): the Heisman and its vote, every national award with its finalists, the
// All-America teams, and a conference's players of the year and all-conference teams. Until the
// Heisman is presented (mid-December, after the other awards): the Heisman watch.
export default function AwardsPage() {
  usePageHeader('Awards', '/history')
  const search = useSearch({ from: '/awards' })
  const navigate = useNavigate({ from: '/awards' })
  const awards = useAwards(search.season, search.conference)
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null

  if (awards.error) return <QueryProblem error={awards.error} onRetry={() => void awards.refetch()} />
  const a = awards.data
  if (!a) return <Skeleton h={480} radius="lg" />
  const set = (next: { season?: number; conference?: string; aa?: number; ac?: number }) => void navigate({ search: (s) => ({ ...s, ...next }), replace: true })
  return (
    <Stack gap="lg" className="cc-honours">
      <PageBack parent="/history" />
      <div className="cc-section-head">
        <Title order={2}>{a.seasons.length ? `${a.season} awards` : 'Awards'}</Title>
        {a.seasons.length > 1 && (
          <NativeSelect
            className="cc-select cc-season-pick"
            aria-label="Season"
            value={String(a.season)}
            onChange={(e) => set({ season: Number(e.currentTarget.value) })}
            data={a.seasons.map((s) => ({ value: String(s), label: String(s) }))}
          />
        )}
      </div>
      {a.heisman.length === 0 ? <Watch /> : <Heisman a={a} mine={mine} />}
      {(a.all_america.length > 0 || a.awards.some((x) => x.key !== 'heisman' && x.winner)) && (
        <>
          <National a={a} mine={mine} />
          <Teams title="All-America teams" teams={a.all_america} mine={mine} id="aa" no={search.aa} onNo={(aa) => set({ aa })} />
          <Conference a={a} mine={mine} onConference={(conference) => set({ conference, ac: undefined })} no={search.ac} onNo={(ac) => set({ ac })} />
        </>
      )}
    </Stack>
  )
}

const points = (n: number | null) => (n === null ? '' : n.toLocaleString('en-US'))

function Heisman({ a, mine }: { a: AwardsOut; mine: string | null }) {
  const winner = a.heisman[0]
  return (
    <section className="cc-stat-section" aria-labelledby="heisman-title">
      <h3 className="cc-stat-title" id="heisman-title">
        Heisman Trophy
      </h3>
      <div className="cc-heisman-winner">
        <span className="cc-label">{a.season} winner</span>
        <span className="cc-heisman-name">{winner.player?.name}</span>
        <span className="cc-honour-sub">
          {[winner.player?.position, winner.team?.school].filter(Boolean).join(' · ')}
          {winner.line && ` · ${winner.line}`}
        </span>
      </div>
      <ol className="cc-honours-list" aria-label="The Heisman vote">
        {a.heisman.map((e) => (
          <li key={e.rank}>
            <HonourRow
              lead={e.rank}
              player={e.player}
              team={e.team}
              line={e.line}
              figure={points(e.points)}
              figureLabel={e.first_place ? `pts · ${e.first_place} 1st` : 'pts'}
              tags={e.finalist ? <Tag tone="score">Finalist</Tag> : undefined}
              mine={e.team?.key === mine}
            />
          </li>
        ))}
      </ol>
    </section>
  )
}

function Winner({ entry, mine }: { entry: AwardEntry; mine: string | null }) {
  return (
    <HonourRow
      player={entry.player}
      name={entry.coach ? `${entry.coach.name}${entry.coach.is_user ? ' (you)' : ''}` : undefined}
      team={entry.team}
      line={entry.coach?.role === 'HC' ? ['Head coach', entry.line].filter(Boolean).join(' · ') : entry.line}
      mine={entry.team?.key === mine}
    />
  )
}

function National({ a, mine }: { a: AwardsOut; mine: string | null }) {
  const list = a.awards.filter((x) => x.key !== 'heisman')
  return (
    <section className="cc-stat-section" aria-labelledby="awards-title">
      <h3 className="cc-stat-title" id="awards-title">
        National awards
      </h3>
      <div className="cc-award-grid">
        {list.map((x) => (
          <article key={x.key} className="cc-award" data-award={x.key} aria-labelledby={`award-${x.key}`}>
            <div className="cc-award-head">
              <h4 id={`award-${x.key}`}>{x.name}</h4>
              <span className="cc-dim">{x.about}</span>
            </div>
            {x.winner ? <Winner entry={x.winner} mine={mine} /> : <p className="cc-stat-empty">Not awarded.</p>}
            {x.finalists.length > 0 && (
              <details className="cc-award-finalists">
                <summary>Finalists</summary>
                {x.finalists.map((f) => (
                  <Winner key={f.rank} entry={f} mine={mine} />
                ))}
              </details>
            )}
          </article>
        ))}
      </div>
    </section>
  )
}

/** First, second and third teams; which one is shown is the page's (kept in its address). */
function Teams({ title, teams, mine, id, no, onNo }: { title: string; teams: AllTeam[]; mine: string | null; id: string; no?: number; onNo: (no: number | undefined) => void }) {
  const shown = teams.find((t) => t.team_no === (no ?? 1)) ?? teams[0]
  if (!shown) return null
  const words = ['First', 'Second', 'Third']
  const short = ['1st', '2nd', '3rd']
  return (
    <section className="cc-stat-section" aria-labelledby={`${id}-title`}>
      <h3 className="cc-stat-title" id={`${id}-title`}>
        {title}
      </h3>
      <Segmented
        label={`${title}: which team`}
        grow
        options={teams.map((t) => ({ value: String(t.team_no), label: `${short[t.team_no - 1] ?? t.team_no} team` }))}
        value={String(shown.team_no)}
        onChange={(picked) => onNo(picked === '1' ? undefined : Number(picked))}
      />
      <ul className="cc-honours-list" aria-label={`${title}: ${words[shown.team_no - 1]?.toLowerCase() ?? ''} team`}>
        {shown.players.map((p) => (
          <li key={`${p.slot}-${p.player.id}`}>
            <HonourRow lead={p.slot} player={p.player} team={p.team} line={p.line} mine={p.team?.key === mine} />
          </li>
        ))}
      </ul>
    </section>
  )
}

function Conference({ a, mine, onConference, no, onNo }: { a: AwardsOut; mine: string | null; onConference: (c: string) => void; no?: number; onNo: (no: number | undefined) => void }) {
  const c = a.conferences.find((x) => x.conference === a.all_conference.conference)
  return (
    <section className="cc-stat-section" aria-labelledby="conf-title">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="conf-title">
          Conference honours
        </h3>
      </div>
      <NativeSelect
        className="cc-select"
        label="Conference"
        value={a.all_conference.conference}
        onChange={(e) => onConference(e.currentTarget.value)}
        data={a.conferences.map((x) => ({ value: x.conference, label: x.name }))}
      />
      {c && (
        <ul className="cc-honours-list" aria-label={`${c.name}: players of the year`}>
          {c.offense && (
            <li>
              <HonourRow lead="Off. POY" player={c.offense.player} team={c.offense.team} line={c.offense.line} mine={c.offense.team?.key === mine} />
            </li>
          )}
          {c.defense && (
            <li>
              <HonourRow lead="Def. POY" player={c.defense.player} team={c.defense.team} line={c.defense.line} mine={c.defense.team?.key === mine} />
            </li>
          )}
        </ul>
      )}
      <Teams key={a.all_conference.conference} title={`All-${a.all_conference.name}`} teams={a.all_conference.teams} mine={mine} id="allconf" no={no} onNo={onNo} />
    </section>
  )
}

/** Before the season's awards: the Heisman watch. */
function Watch() {
  const watch = useHeismanWatch()
  const w = watch.data
  return (
    <section className="cc-stat-section" aria-labelledby="watch-title">
      <h3 className="cc-stat-title" id="watch-title">
        Heisman watch
      </h3>
      <Text size="sm" c="dimmed">
        {w?.heisman_day && w.awards_day
          ? `The national awards and All-America teams come on ${shortDate(w.awards_day)}, the Heisman on ${shortDate(w.heisman_day)}, voted on the regular season and the conference title games. These are the leading candidates so far.`
          : 'These are the leading candidates so far.'}{' '}
        <Link to="/leaders" className="cc-text-link">
          National leaders ›
        </Link>
      </Text>
      {!w ? (
        <Skeleton h={200} />
      ) : w.players.length === 0 ? (
        <p className="cc-stat-empty">The Heisman watch starts once {w.starts_after ?? 2} weeks of the season have been played.</p>
      ) : (
        <ol className="cc-honours-list" aria-label="Heisman watch">
          {w.players.map((p) => (
            <li key={p.rank}>
              <HonourRow lead={p.rank} player={p.player} team={p.team} line={p.reason ?? p.line} />
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
