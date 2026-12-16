import { Alert, Button, NativeSelect, Skeleton, Text, Title } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useAssistant, useClassRankings, useProspects, useRecruitClass, useRecruiting, useRecruitingBoard, useRecruitMove, type RecruitMove } from '../api/hooks'
import type { BoardRow, ProspectFilters, RecruitStatus, RecruitingOut } from '../api/types'
import ChanceBadge from '../components/ChanceBadge'
import QueryProblem from '../components/QueryProblem'
import RecruitingHelp from '../components/RecruitingHelp'
import { InterestBar, ProspectLink, Stars, Stepper, VisitPicker } from '../components/RecruitBits'
import Segmented from '../components/Segmented'
import TeamCell from '../components/TeamCell'
import Toggle from '../components/Toggle'
import { usePageHeader } from '../lib/pageHeader'
import { POSITIONS } from '../lib/positions'
import { STATES, STATUS, composite, factorName, hometown, periodText, shortDate } from '../lib/recruiting'

export type RecruitingTab = 'board' | 'prospects' | 'class' | 'rankings'

const TABS: readonly { value: RecruitingTab; label: string }[] = [
  { value: 'board', label: 'Board' },
  { value: 'prospects', label: 'Prospects' },
  { value: 'class', label: 'Class' },
  { value: 'rankings', label: 'Rankings' },
]

// Recruiting (M7): the week's hours, offers, board and scouting; the recruiting assistant; the board
// (interest, where the user stands, the week's calls, texts and in-home visit, offers, visits and
// scouting); the class to search; the user's class as it signs; and every program's class ranked.
export default function RecruitingPage() {
  usePageHeader('Recruiting')
  const search = useSearch({ from: '/recruiting' })
  const navigate = useNavigate({ from: '/recruiting' })
  const overview = useRecruiting()
  const move = useRecruitMove()
  const tab = search.tab ?? 'board'

  if (overview.error) return <QueryProblem error={overview.error} onRetry={() => void overview.refetch()} />
  const r = overview.data
  if (!r) {
    return (
      <div className="cc-manage">
        <Skeleton h={40} w={200} />
        <Skeleton h={90} radius="lg" />
        <Skeleton h={420} radius="lg" />
      </div>
    )
  }
  const act = (m: RecruitMove) => move.mutate(m)
  return (
    <div className="cc-manage">
      <div>
        <Title order={2}>Recruiting: the {r.class_year} class</Title>
        <Text size="sm" c="dimmed">
          {periodText(r)}
        </Text>
      </div>
      {move.error && (
        <Alert color="red" variant="light" role="alert" withCloseButton onClose={() => move.reset()} closeButtonLabel="Dismiss">
          {errorText(move.error)}
        </Alert>
      )}
      <Week r={r} />
      <Assistant r={r} onMove={act} busy={move.isPending} />
      <Segmented label="Recruiting view" options={TABS} value={tab} onChange={(next) => void navigate({ search: (s) => ({ ...s, tab: next === 'board' ? undefined : next }), replace: true })} grow />
      {tab === 'board' && <Board r={r} onMove={act} busy={move.isPending} />}
      {tab === 'prospects' && <Prospects r={r} onMove={act} busy={move.isPending} />}
      {tab === 'class' && <MyClass r={r} />}
      {tab === 'rankings' && <Rankings />}
    </div>
  )
}

/** The week: hours planned against the budget, offers, the board, scouting, the class and needs. */
function Week({ r }: { r: RecruitingOut }) {
  const used = r.hours.budget > 0 ? Math.min(1, r.hours.planned / r.hours.budget) : 1
  const needs = Object.entries(r.needs).filter(([, n]) => n > 0)
  const portal = Object.entries(r.portal_needs).filter(([, n]) => n > 0)
  return (
    <section className="cc-stat-section" aria-label="This week">
      <div className="cc-rec-week">
        <Figure label="Hours" value={`${r.hours.planned}/${r.hours.budget}`} />
        <Figure label="Offers" value={`${r.offers.open}/${r.offers.max}`} />
        <Figure label="Board" value={`${r.board.count}/${r.board.max}`} />
        <Figure label="Scouting" value={String(r.scouting.left)} title={`${r.scouting.cost} points a prospect`} />
        <Figure label="Commits" value={`${r.class.commits + r.class.signed}/${r.class.cap}`} />
        <Figure label="Class rank" value={r.class.rank ? `#${r.class.rank}` : '–'} />
      </div>
      <div className="cc-bar cc-budget-bar" role="img" aria-label={`${Math.round(used * 100)}% of the week's hours planned`}>
        <span className="cc-bar-fill" style={{ width: `${used * 100}%`, background: r.hours.planned > r.hours.budget ? '#fa5252' : 'var(--cc-accent)' }} />
      </div>
      <Text size="sm" c="dimmed">
        {needs.length ? `Needs: ${needs.map(([pos, n]) => `${pos} ${n}`).join(' · ')}` : 'No needs left: the class is full.'}
        {r.next_step && ` · Next week's recruiting ${shortDate(r.next_step)}`}
      </Text>
      <Text size="sm" c="dimmed">
        From the{' '}
        <Link to="/portal" search={{ view: 'plan' }} className="cc-text-link cc-inline-link">
          roster plan
        </Link>
        : returning players less those likely to leave (the draft, the portal), against the ideal depth.
        {portal.length > 0 && ` Starters to find in the portal: ${portal.map(([pos, n]) => `${pos} ${n}`).join(' · ')}.`}
      </Text>
      <RecruitingHelp r={r} />
    </section>
  )
}

function Figure({ label, value, title }: { label: string; value: string; title?: string }) {
  return (
    <div title={title}>
      <div className="cc-label">{label}</div>
      <div className="cc-budget-value">{value}</div>
    </div>
  )
}

/** The recruiting assistant: on, it runs the board each week; off, it suggests prospects. */
function Assistant({ r, onMove, busy }: { r: RecruitingOut; onMove: (m: RecruitMove) => void; busy: boolean }) {
  const assistant = useAssistant()
  const [open, setOpen] = useState(false)
  const list = assistant.data?.suggestions ?? []
  return (
    <section className="cc-stat-section" aria-label="Recruiting assistant">
      <Toggle
        checked={r.auto}
        onChange={(auto) => onMove({ move: 'assistant', auto })}
        label="Recruiting assistant"
        description={r.auto ? 'Runs your board each week: targets, offers, calls and visits.' : 'Off: you run the board. It suggests prospects who fit your needs.'}
      />
      {!r.auto && list.length > 0 && (
        <details className="cc-fold" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
          <summary>Suggestions ({list.length})</summary>
          <ul className="cc-staff cc-rec-list" aria-label="Suggestions">
            {list.slice(0, 12).map((s) => (
              <li key={s.prospect.id} className="cc-staff-row">
                <div className="cc-staff-who">
                  <ProspectLink prospect={s.prospect} />
                  <span className="cc-staff-sub">
                    <Stars stars={s.prospect.stars} /> {s.prospect.position} · #{s.prospect.national_rank} · {hometown(s.prospect)}
                  </span>
                  <span className="cc-staff-sub">{s.reasons.join(' · ')}</span>
                </div>
                <div className="cc-staff-act">
                  <Button variant="light" disabled={busy} onClick={() => onMove({ move: 'board', recruit_id: s.prospect.id, on: true })} aria-label={`Add ${s.prospect.name} to the board`}>
                    Add
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}

/** The user's board: each prospect's interest and standing, and the week's work on him. */
function Board({ r, onMove, busy }: { r: RecruitingOut; onMove: (m: RecruitMove) => void; busy: boolean }) {
  const board = useRecruitingBoard()
  const [hosting, setHosting] = useState<BoardRow | null>(null)
  if (board.error) return <QueryProblem error={board.error} onRetry={() => void board.refetch()} />
  if (!board.data) return <Skeleton h={300} radius="lg" />
  const rows = board.data.rows
  const closed = r.period === 'closed'
  return (
    <section className="cc-stat-section" aria-labelledby="rec-board">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="rec-board">
          Your board
        </h3>
        <Text size="sm" c="dimmed">
          {rows.length} {rows.length === 1 ? 'prospect' : 'prospects'}
        </Text>
      </div>
      {!r.auto && !closed && rows.length > 0 && (
        <div className="cc-rec-top">
          <Button variant="light" disabled={busy} onClick={() => onMove({ move: 'top' })}>
            Contact top targets
          </Button>
          <Text size="sm" c="dimmed">
            Replaces this week’s plan: the most calls and texts for your best chances (offered first, then where you lead), in-home visits for keen offered prospects, a text to each commit.
          </Text>
        </div>
      )}
      {rows.length === 0 ? (
        <p className="cc-stat-empty">Nobody on your board yet: add prospects from the Prospects list or the assistant's suggestions.</p>
      ) : (
        <ul className="cc-staff cc-rec-board" aria-label="Your board">
          {rows.map((row) => (
            <BoardItem key={row.prospect.id} row={row} r={r} onMove={onMove} busy={busy} closed={closed} onHost={() => setHosting(row)} />
          ))}
        </ul>
      )}
      {hosting && (
        <VisitPicker
          name={hosting.prospect.name}
          overview={r}
          opened
          busy={busy}
          onClose={() => setHosting(null)}
          onPick={(kind, gameId) => {
            onMove({ move: 'visit', recruit_id: hosting.prospect.id, kind, game_id: gameId })
            setHosting(null)
          }}
        />
      )}
    </section>
  )
}

function standingText(row: BoardRow): string {
  const p = row.prospect
  if (p.status === 'committed' || p.status === 'signed' || p.status === 'enrolled') return `${STATUS[p.status]}: ${p.team?.school ?? ''}`
  if (p.status === 'gone') return 'Unsigned'
  return row.standing === 1 ? 'You lead' : `You're #${row.standing}`
}

function BoardItem({ row, r, onMove, busy, closed, onHost }: { row: BoardRow; r: RecruitingOut; onMove: (m: RecruitMove) => void; busy: boolean; closed: boolean; onHost: () => void }) {
  const p = row.prospect
  const id = p.id
  const done = p.status !== 'open' && p.status !== 'committed'
  const plan = (change: Partial<BoardRow['plan']>) => onMove({ move: 'plan', recruit_id: id, ...row.plan, ...change })
  const locked = closed || done || r.auto
  const leader = row.top_schools[0]
  return (
    <li className="cc-staff-row cc-rec-row" data-status={p.status}>
      <div className="cc-staff-who">
        <ProspectLink prospect={p} />
        <span className="cc-staff-sub">
          <Stars stars={p.stars} /> {p.position} · #{p.national_rank} · {hometown(p)}
        </span>
        <span className="cc-staff-sub">
          Wants: {p.matters.map(factorName).join(', ')}
        </span>
        {row.chance && (
          <span className="cc-staff-sub">
            <ChanceBadge chance={row.chance} />
          </span>
        )}
      </div>
      <div className="cc-rec-status">
        <InterestBar interest={row.interest} />
        <span className="cc-rec-standing" data-lead={row.standing === 1 || undefined}>
          {standingText(row)}
          {row.offered && ' · Offered'}
          {row.visit && ` · ${row.visit.kind === 'official' ? 'Official' : 'Unofficial'} visit ${shortDate(row.visit.date)}${row.visit.status === 'done' ? ' (done)' : ''}`}
        </span>
        {leader && leader.team.key !== undefined && row.standing !== 1 && <span className="cc-staff-sub">Leader: {leader.team.school}</span>}
      </div>
      <div className="cc-rec-plan">
        <Stepper label="Calls" value={row.plan.calls} max={r.contact.max_calls} disabled={locked || busy} onChange={(calls) => plan({ calls })} />
        <Stepper label="Texts" value={row.plan.texts} max={r.contact.max_texts} disabled={locked || busy} onChange={(texts) => plan({ texts })} />
        <button
          type="button"
          className="cc-rec-chip"
          aria-pressed={row.plan.coach_visit}
          disabled={locked || busy || (!row.plan.coach_visit && row.coach_visits_left <= 0)}
          onClick={() => plan({ coach_visit: !row.plan.coach_visit })}
          title={`${r.contact.visit_hours} hours; ${row.coach_visits_left} left this cycle`}
        >
          In-home visit
        </button>
      </div>
      <div className="cc-rec-actions">
        {row.offered ? (
          <Button variant="default" disabled={locked || busy} onClick={() => onMove({ move: 'pull', recruit_id: id })} aria-label={`Pull the offer to ${p.name}`}>
            Pull offer
          </Button>
        ) : (
          <Button disabled={locked || busy || r.offers.open >= r.offers.max} onClick={() => onMove({ move: 'offer', recruit_id: id })} aria-label={`Offer ${p.name}`}>
            Offer
          </Button>
        )}
        <Button variant="light" disabled={locked || busy || !!row.visit} onClick={onHost} aria-label={`Host ${p.name}`}>
          Visit
        </Button>
        <Button variant="light" disabled={closed || done || busy || r.scouting.left < r.scouting.cost || row.knowledge >= 1} onClick={() => onMove({ move: 'scout', recruit_id: id })} aria-label={`Scout ${p.name}`}>
          Scout {Math.round(row.knowledge * 100)}%
        </Button>
        <Button variant="subtle" color="gray" disabled={busy || r.auto} onClick={() => onMove({ move: 'board', recruit_id: id, on: false })} aria-label={`Take ${p.name} off the board`}>
          Remove
        </Button>
      </div>
    </li>
  )
}

const STAR_OPTIONS = [
  { value: '', label: 'Any' },
  { value: '5', label: '5 stars' },
  { value: '4', label: '4 stars' },
  { value: '3', label: '3 stars' },
  { value: '2', label: '2 stars' },
  { value: '0', label: 'Unrated' },
]
const INTEREST_OPTIONS = [
  { value: '', label: 'Any' },
  { value: '10', label: '10+' },
  { value: '25', label: '25+' },
  { value: '50', label: '50+' },
  { value: '75', label: '75+' },
]
const STATUS_OPTIONS = [{ value: '', label: 'Any' }, ...(Object.keys(STATUS) as RecruitStatus[]).map((s) => ({ value: s, label: STATUS[s] }))]
const PAGE = 40

/** The whole class, filtered, with a way onto the board. The filters and the sort are kept in the
 * address, so Back from a prospect returns to the same list. */
function Prospects({ r, onMove, busy }: { r: RecruitingOut; onMove: (m: RecruitMove) => void; busy: boolean }) {
  const search = useSearch({ from: '/recruiting' })
  const navigate = useNavigate({ from: '/recruiting' })
  const filters: ProspectFilters = { position: search.position, stars: search.stars, state: search.state, min_interest: search.min_interest, status: search.status, sort: search.sort, realistic: search.realistic }
  const [limit, setLimit] = useState(PAGE)
  const list = useProspects(filters, limit)
  const set = (change: Partial<ProspectFilters>) => {
    void navigate({ search: (s) => ({ ...s, ...change }), replace: true })
    setLimit(PAGE)
  }
  const full = r.board.count >= r.board.max
  return (
    <section className="cc-stat-section" aria-labelledby="rec-prospects">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="rec-prospects">
          The {r.class_year} class
        </h3>
        <Text size="sm" c="dimmed">
          {list.data ? `${list.data.total.toLocaleString()} prospects` : ''}
        </Text>
      </div>
      <div className="cc-rec-filters">
        <NativeSelect className="cc-select" label="Position" size="md" value={filters.position ?? ''} onChange={(e) => set({ position: e.currentTarget.value || undefined })} data={[{ value: '', label: 'Any' }, ...POSITIONS.map((p) => ({ value: p.key, label: p.key }))]} />
        <NativeSelect className="cc-select" label="Stars" size="md" value={filters.stars === undefined ? '' : String(filters.stars)} onChange={(e) => set({ stars: e.currentTarget.value === '' ? undefined : Number(e.currentTarget.value) })} data={STAR_OPTIONS} />
        <NativeSelect className="cc-select" label="State" size="md" value={filters.state ?? ''} onChange={(e) => set({ state: e.currentTarget.value || undefined })} data={[{ value: '', label: 'Any' }, ...STATES.map((s) => ({ value: s, label: s }))]} />
        <NativeSelect className="cc-select" label="Interest" size="md" value={filters.min_interest === undefined ? '' : String(filters.min_interest)} onChange={(e) => set({ min_interest: e.currentTarget.value === '' ? undefined : Number(e.currentTarget.value) })} data={INTEREST_OPTIONS} />
        <NativeSelect className="cc-select" label="Status" size="md" value={filters.status ?? ''} onChange={(e) => set({ status: (e.currentTarget.value || undefined) as RecruitStatus | undefined })} data={STATUS_OPTIONS} />
      </div>
      <Toggle label="Realistic for you" description="Only the prospects who are a good fit or a reach for your program" checked={!!filters.realistic} onChange={(on) => set({ realistic: on || undefined })} />
      <Segmented label="Sort" options={[{ value: 'rank', label: 'By rank' }, { value: 'interest', label: 'By interest in you' }]} value={filters.sort ?? 'rank'} onChange={(sort) => set({ sort: sort === 'rank' ? undefined : sort })} grow />
      {list.error ? (
        <QueryProblem error={list.error} onRetry={() => void list.refetch()} />
      ) : !list.data ? (
        <Skeleton h={300} radius="lg" />
      ) : list.data.rows.length === 0 ? (
        <p className="cc-stat-empty">No prospects match.</p>
      ) : (
        <>
          <ul className="cc-staff cc-rec-list" aria-label="Prospects">
            {list.data.rows.map((p) => (
              <li key={p.id} className="cc-staff-row">
                <div className="cc-staff-who">
                  <ProspectLink prospect={p} />
                  <span className="cc-staff-sub">
                    <Stars stars={p.stars} /> {p.position} · #{p.national_rank} · {composite(p.rating)} · {hometown(p)}
                  </span>
                  <span className="cc-staff-sub">
                    <ChanceBadge chance={p.chance} />
                  </span>
                  <span className="cc-staff-sub">
                    {p.team ? `${STATUS[p.status]}: ${p.team.school}` : STATUS[p.status]}
                    {p.offered && ' · Offered'}
                  </span>
                </div>
                <div className="cc-staff-act">
                  {p.interest !== null && <InterestBar interest={p.interest} />}
                  {p.on_board ? (
                    <span className="cc-staff-why">On your board</span>
                  ) : (
                    <Button variant="light" disabled={busy || full || r.auto || p.status === 'signed' || p.status === 'gone'} onClick={() => onMove({ move: 'board', recruit_id: p.id, on: true })} aria-label={`Add ${p.name} to the board`}>
                      Add
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
          {list.data.rows.length < list.data.total && (
            <Button variant="default" onClick={() => setLimit((l) => l + PAGE)} loading={list.isFetching}>
              Show more
            </Button>
          )}
        </>
      )}
    </section>
  )
}

/** The user's class: its rank and points, its stars and positions, and who has committed or signed.
 * After signing day it is the signing-day result. */
function MyClass({ r }: { r: RecruitingOut }) {
  const klass = useRecruitClass()
  if (klass.error) return <QueryProblem error={klass.error} onRetry={() => void klass.refetch()} />
  const c = klass.data
  if (!c) return <Skeleton h={300} radius="lg" />
  const signed = c.recruits.filter((p) => p.status === 'signed' || p.status === 'enrolled').length
  const stars = [5, 4, 3, 2, 0].map((s) => [s, c.stars[String(s)] ?? 0] as const).filter(([, n]) => n > 0)
  return (
    <section className="cc-stat-section" aria-labelledby="rec-class">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="rec-class">
          {r.period === 'closed' ? 'Signing day results' : `Your ${c.class_year} class`}
        </h3>
        <Text size="sm" c="dimmed">
          {c.rank ? `#${c.rank} nationally · ` : ''}
          {c.points.toFixed(1)} points
        </Text>
      </div>
      <div className="cc-rec-week">
        <Figure label="Committed" value={String(c.recruits.length - signed)} />
        <Figure label="Signed" value={String(signed)} />
        <Figure label="Cap" value={String(r.class.cap)} />
      </div>
      {stars.length > 0 && (
        <Text size="sm" c="dimmed">
          {stars.map(([s, n]) => `${n} ${s ? `${s}-star` : 'unrated'}`).join(' · ')}
          {Object.keys(c.positions).length > 0 && ` · ${Object.entries(c.positions).map(([pos, n]) => `${pos} ${n}`).join(', ')}`}
        </Text>
      )}
      {c.recruits.length === 0 ? (
        <p className="cc-stat-empty">No commitments yet.</p>
      ) : (
        <ul className="cc-staff cc-rec-list" aria-label="Your class">
          {c.recruits.map((p) => (
            <li key={p.id} className="cc-staff-row" data-status={p.status}>
              <div className="cc-staff-who">
                <ProspectLink prospect={p} />
                <span className="cc-staff-sub">
                  <Stars stars={p.stars} /> {p.position} · #{p.national_rank} · {hometown(p)}
                </span>
              </div>
              <div className="cc-staff-act">
                <span className="cc-rec-badge" data-status={p.status}>
                  {STATUS[p.status]}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** Every program's class, best first. */
function Rankings() {
  const rankings = useClassRankings()
  if (rankings.error) return <QueryProblem error={rankings.error} onRetry={() => void rankings.refetch()} />
  if (!rankings.data) return <Skeleton h={300} radius="lg" />
  const rows = rankings.data.rows.slice(0, 50)
  return (
    <section className="cc-stat-section" aria-labelledby="rec-rankings">
      <h3 className="cc-stat-title" id="rec-rankings">
        Team class rankings
      </h3>
      {rows.length === 0 ? (
        <p className="cc-stat-empty">No commitments anywhere yet.</p>
      ) : (
        <div className="cc-table-scroll" tabIndex={0} role="region" aria-label="Team class rankings">
          <table className="cc-stat-table cc-rec-table">
            <thead>
              <tr>
                <th>#</th>
                <th className="cc-rec-team-col">Team</th>
                <th title="Commits and signees">Class</th>
                <th>5★</th>
                <th>4★</th>
                <th>3★</th>
                <th title="Average composite">Avg</th>
                <th>Points</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.team.key}>
                  <td>{row.rank}</td>
                  <td className="cc-rec-team-col">
                    <TeamCell team={row.team} />
                  </td>
                  <td>{row.commits}</td>
                  <td>{row.five}</td>
                  <td>{row.four}</td>
                  <td>{row.three}</td>
                  <td>{row.average === null ? '–' : row.average.toFixed(4)}</td>
                  <td>{row.points.toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
