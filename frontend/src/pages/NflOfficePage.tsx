import { Button, NativeSelect, Text } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import { useGmMove, useGmOffice, type GmArea, type GmMover, type GmNeed, type GmOffice } from '../api/nflGm'
import StatTable from '../components/game/StatTable'
import { Figures, GmFrame, GmTodoList, GmWaiting, PlayerRowButton } from '../components/GmBits'
import GmPlayerSheet from '../components/GmPlayerSheet'
import Segmented from '../components/Segmented'
import Toggle from '../components/Toggle'
import { shortDate } from '../lib/games'
import { clubName, dollars } from '../lib/nfl'
import { contractRows, rowNote, type ContractFilter, type ContractSort } from '../lib/nflGm'
import { usePageHeader } from '../lib/pageHeader'
import { POSITIONS } from '../lib/positions'

export type OfficeTab = 'contracts' | 'assistant'

const TABS = [
  { value: 'overview', label: 'Overview' },
  { value: 'contracts', label: 'Contracts' },
  { value: 'assistant', label: 'Assistant' },
] as const

// The user's NFL front office (docs/NFL.md, N4b): what needs a decision, the cap this year and the next
// three, needs, every contract with its moves (?tab=contracts&show=expiring), and the assistant GM
// (?tab=assistant).
export default function NflOfficePage() {
  usePageHeader('Front office')
  const search = useSearch({ from: '/nfl/office' })
  const navigate = useNavigate({ from: '/nfl/office' })
  const office = useGmOffice()
  const move = useGmMove()
  const [open, setOpen] = useState<{ id: number; name: string } | null>(null)
  const o = office.data
  if (!o) return <GmWaiting title="Front office" error={office.error} onRetry={() => void office.refetch()} />
  const tab = search.tab ?? 'overview'
  const show = (p: { id: number; name: string }) => {
    move.reset()
    setOpen(p)
  }
  return (
    <GmFrame title="Front office" about={`${clubName(o.team)} · ${o.phase}`} move={move}>
      <GmTodoList items={o.todo} move={move} />
      <Segmented label="Front office" options={TABS} value={tab} onChange={(next) => void navigate({ search: (s) => ({ ...s, tab: next === 'overview' ? undefined : next }), replace: true })} grow />
      {tab === 'overview' && <Overview o={o} onOpen={show} />}
      {tab === 'contracts' && (
        <Contracts o={o} filter={search.show ?? 'all'} sort={search.sort ?? 'hit'} onSet={(next) => void navigate({ search: (s) => ({ ...s, ...next }), replace: true })} onOpen={show} />
      )}
      {tab === 'assistant' && <Assistant o={o} move={move} />}
      {open && <GmPlayerSheet id={open.id} name={open.name} move={move} onClose={() => setOpen(null)} />}
    </GmFrame>
  )
}

function Overview({ o, onOpen }: { o: GmOffice; onOpen: (p: { id: number; name: string }) => void }) {
  const now = o.years[0]
  return (
    <>
      <section className="cc-stat-section" aria-label="Salary cap">
        <h3 className="cc-stat-title">Salary cap, {o.season}</h3>
        <Figures
          items={[
            { label: 'Room', value: dollars(now.room), bad: now.room < 0 },
            { label: 'Used', value: dollars(now.committed) },
            { label: 'Limit', value: dollars(now.limit) },
          ]}
        />
        <p className="cc-stat-note">
          {o.roster.active} players (limit {o.roster.limit})
          {o.roster.practice > 0 && `, ${o.roster.practice} of ${o.roster.practice_limit} on the practice squad`}
          {o.roster.reserve > 0 && `, ${o.roster.reserve} on injured reserve`}.{now.rollover > 0 && ` ${dollars(now.rollover)} carried over from last year.`}
          {o.rookies && ` Your ${o.rookies.picks} draft ${o.rookies.picks === 1 ? 'pick adds' : 'picks add'} about ${dollars(o.rookies.cost)} on July 1.`}
          {now.top !== null && ` Until the season only the ${now.top} biggest cap hits count.`}
        </p>
      </section>
      <StatTable
        title="This year and the next three"
        note={`Next year’s limit counts the room this one would carry over.`}
        rows={o.years}
        rowKey={(y) => y.season}
        first={{ label: 'Season', value: (y) => y.season }}
        columns={[
          { label: 'ROOM', title: 'Room left', value: (y) => <span className={y.room < 0 ? 'cc-gm-bad' : undefined}>{dollars(y.room)}</span> },
          { label: 'OWED', title: 'Owed so far', value: (y) => dollars(y.committed) },
          { label: 'DEAD', title: 'Dead money in it', value: (y) => dollars(y.dead) },
          { label: 'LIMIT', title: 'The cap and what carried over', value: (y) => dollars(y.limit) },
          { label: 'MEN', title: 'Players signed', value: (y) => y.players },
        ]}
        empty="Nothing yet."
      />
      <Needs needs={o.needs} season={o.season} onOpen={onOpen} />
      <section className="cc-stat-section" aria-label="Coming up">
        <h3 className="cc-stat-title">Coming up</h3>
        <ul className="cc-nfl-plain">
          {o.coming.map((c) => (
            <li key={c.date + c.text}>
              <b>{shortDate(c.date)}</b> {c.text}
            </li>
          ))}
        </ul>
      </section>
      <details className="cc-fold">
        <summary>Draft picks ({o.picks.length})</summary>
        <div className="cc-nfl-fold">
          <ul className="cc-nfl-plain">
            {[...new Set(o.picks.map((p) => p.year))].map((year) => (
              <li key={year}>
                <b>{year}:</b>{' '}
                {o.picks
                  .filter((p) => p.year === year)
                  .map((p) => `Rd ${p.round}${p.overall ? ` (${p.overall})` : ''}${p.compensatory ? ' comp' : p.from ? ` from ${p.from}` : ''}`)
                  .join(', ')}
              </li>
            ))}
          </ul>
        </div>
      </details>
      <details className="cc-fold">
        <summary>Dead money</summary>
        <div className="cc-nfl-fold">
          <StatTable
            title="Dead money"
            rows={o.dead}
            rowKey={(_, i) => i}
            first={{ label: 'Player', value: (d) => (d.player ? `${d.player.position} ${d.player.name}` : 'Before the career') }}
            columns={[
              { label: 'YEAR', title: 'On which cap', value: (d) => d.season },
              { label: 'CAP', title: 'Counts on the cap', value: (d) => dollars(d.amount) },
              { label: 'WHY', title: 'Why', value: (d) => d.reason, align: 'left' },
            ]}
            empty="None."
          />
        </div>
      </details>
      <div className="cc-gm-now">
        <Link className="cc-nfl-link" to="/nfl/transactions" search={{ team: o.team.key }}>
          Your moves
        </Link>
        <Link className="cc-nfl-link" to="/nfl/transactions" search={{}}>
          The league’s moves
        </Link>
      </div>
    </>
  )
}

const GRADES: Record<GmNeed['grade'], string> = { need: 'Need', thin: 'Thin', fine: 'Fine', strong: 'Strong' }

/** The positions, the biggest needs first: the starters against the league's. */
export function Needs({ needs, season, onOpen }: { needs: readonly GmNeed[]; season: number; onOpen?: (p: { id: number; name: string }) => void }) {
  return (
    <section className="cc-stat-section" aria-label="Needs">
      <h3 className="cc-stat-title">Needs</h3>
      <p className="cc-stat-note">Your starters against the league’s (32 clubs), and how many are signed past {season}.</p>
      <ul className="cc-gm-needs">
        {needs.map((n) => (
          <li key={n.position} data-grade={n.grade}>
            <span className="cc-honour-lead">{n.position}</span>
            <span className="cc-gm-grade">{GRADES[n.grade]}</span>
            <span className="cc-gm-need-note">
              {n.level} ({ordinal(n.rank)}) · {n.count} {n.count === 1 ? 'player' : 'players'}, {n.signed_next} signed on
            </span>
            {n.best && onOpen && (
              <button type="button" className="cc-gm-link" onClick={() => n.best && onOpen(n.best)}>
                {n.best.name}
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

const ordinal = (n: number) => `${n}${n % 100 >= 11 && n % 100 <= 13 ? 'th' : (({ 1: 'st', 2: 'nd', 3: 'rd' }) as Record<number, string>)[n % 10] ?? 'th'}`

function Contracts({ o, filter, sort, onSet, onOpen }: {
  o: GmOffice
  filter: ContractFilter
  sort: ContractSort
  onSet: (next: { show?: 'expiring' | 'off'; sort?: Exclude<ContractSort, 'hit'> }) => void
  onOpen: (p: { id: number; name: string }) => void
}) {
  const rows = contractRows(
    o.players,
    filter,
    sort,
    POSITIONS.map((p) => p.key),
  )
  const up = o.players.filter((p) => p.expiring || p.option).length
  const off = o.players.filter((p) => p.slot !== 'active' || p.injury_weeks > 0).length
  return (
    <section className="cc-stat-section" aria-label="Contracts">
      <div className="cc-wrap-chips">
        <Segmented
          label="Which contracts"
          variant="chips"
          options={[
            { value: 'all', label: `All (${o.players.length})` },
            { value: 'expiring', label: `Expiring (${up})` },
            { value: 'off', label: `Squad and hurt (${off})` },
          ]}
          value={filter}
          onChange={(v) => onSet({ show: v === 'all' ? undefined : v })}
        />
      </div>
      <NativeSelect
        className="cc-select cc-gm-sort"
        label="Sort by"
        size="md"
        value={sort}
        onChange={(e) => onSet({ sort: e.currentTarget.value === 'hit' ? undefined : (e.currentTarget.value as Exclude<ContractSort, 'hit'>) })}
        data={[
          { value: 'hit', label: 'Cap hit' },
          { value: 'overall', label: 'Overall' },
          { value: 'position', label: 'Position' },
          { value: 'age', label: 'Age' },
        ]}
      />
      {filter === 'expiring' && (
        <Text size="sm" c="dimmed">
          Deals that run out after this season, and fifth-year options to decide. Unsigned, they are free agents in March.
          {o.tag.open && !o.tag.used && ' You can put the franchise tag on one of them.'}
        </Text>
      )}
      {rows.length === 0 ? (
        <p className="cc-stat-empty">Nobody.</p>
      ) : (
        <ul className="cc-honours-list" aria-label="Players">
          {rows.map((p) => (
            <li key={p.player.id}>
              <PlayerRowButton
                player={p.player}
                overall={p.overall}
                note={rowNote(p)}
                tags={[p.option ? 'Option' : null, p.expiring ? 'Expiring' : null].filter((t) => t !== null)}
                figure={dollars(p.contract?.hit ?? 0)}
                figureLabel="CAP HIT"
                onClick={() => onOpen(p.player)}
              />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

const DO_NOW: Partial<Record<GmArea, string>> = { contracts: 'Do the contracts now', free_agency: 'Put in the bids now', squads: 'Sort the squad now' }

function Assistant({ o, move }: { o: GmOffice; move: GmMover }) {
  const all = o.assistant.areas.every((a) => a.on)
  return (
    <>
      <section className="cc-stat-section" aria-label="What your assistant runs">
        <h3 className="cc-stat-title">Your assistant GM</h3>
        <p className="cc-stat-note">
          What you switch on, he decides as the league’s other front offices do. The rest is yours: when a deadline comes he does only what the rules demand, and says so here.
        </p>
        {o.assistant.areas.map((a) => (
          <Toggle key={a.key} checked={a.on} onChange={(on) => move.mutate({ do: 'switch', area: a.key, on })} label={a.label} description={a.about} />
        ))}
        {!all && (
          <div className="cc-gm-now">
            {o.assistant.areas
              .filter((a) => !a.on && DO_NOW[a.key] && (a.key !== 'free_agency' || o.todo.some((t) => t.area === 'free_agency')))
              .map((a) => (
                <Button key={a.key} variant="default" disabled={move.isPending} onClick={() => move.mutate({ do: 'assist', area: a.key })}>
                  {DO_NOW[a.key]}
                </Button>
              ))}
          </div>
        )}
      </section>
      <section className="cc-stat-section" aria-label="What he has done">
        <h3 className="cc-stat-title">What he has done</h3>
        {o.assistant.log.length === 0 ? (
          <p className="cc-stat-empty">Nothing yet.</p>
        ) : (
          <ol className="cc-gm-log">
            {o.assistant.log.map((l, i) => (
              <li key={i} data-forced={l.forced || undefined}>
                <span className="cc-label">
                  {shortDate(l.date)}
                  {l.forced && ' · had to'}
                </span>
                <span>{l.text}</span>
              </li>
            ))}
          </ol>
        )}
      </section>
    </>
  )
}
