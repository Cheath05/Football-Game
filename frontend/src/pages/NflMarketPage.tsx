import { Button, NativeSelect, Text } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import { useGmMarket, useGmMove, type GmMarket, type GmMover, type MarketView } from '../api/nflGm'
import { AnswerLine, Figures, GmFrame, GmWaiting, PlayerRowButton } from '../components/GmBits'
import GmPlayerSheet from '../components/GmPlayerSheet'
import Segmented from '../components/Segmented'
import { shortDate } from '../lib/games'
import { dollars } from '../lib/nfl'
import { termsText } from '../lib/nflGm'
import { usePageHeader } from '../lib/pageHeader'
import { POSITIONS } from '../lib/positions'

const WAVES = ['first', 'second', 'third', 'fourth', 'fifth', 'sixth']

// Free agency for the user's NFL club (docs/NFL.md, N4b): bids for the next wave beside what the other
// clubs seem ready to pay, how the last one went, and signings at any time; the waiver wire on
// cutdown day (?view=waivers) and men for the practice squad (?view=practice); by ?position=.
export default function NflMarketPage() {
  usePageHeader('Free agency')
  const search = useSearch({ from: '/nfl/market' })
  const navigate = useNavigate({ from: '/nfl/market' })
  const view: MarketView = search.view ?? 'agents'
  const market = useGmMarket(view, search.position)
  const move = useGmMove()
  const [open, setOpen] = useState<{ id: number; name: string } | null>(null)
  const m = market.data
  if (!m) return <GmWaiting title="Free agency" error={market.error} onRetry={() => void market.refetch()} />
  const show = (p: { id: number; name: string }) => {
    move.reset()
    setOpen(p)
  }
  const views = [
    { value: 'agents' as const, label: 'Free agents' },
    ...(m.wire ? [{ value: 'waivers' as const, label: 'Waivers' }] : []),
    { value: 'practice' as const, label: 'Practice squad' },
  ]
  return (
    <GmFrame title="Free agency" about={about(m)} move={move}>
      <section className="cc-stat-section" aria-label="Money">
        <Figures
          items={[
            { label: 'Cap room', value: dollars(m.cap.room), bad: m.cap.room < 0 },
            { label: 'Your bids', value: dollars(m.cap.bids) },
            { label: 'Players', value: `${m.roster.active}/${m.roster.limit}` },
          ]}
        />
        {m.bids.length > 0 && (
          <p className="cc-stat-note" data-over={m.cap.after < 0 || undefined}>
            {m.cap.after >= 0 ? `If every bid is taken you keep ${dollars(m.cap.after)} this year.` : `Your bids are ${dollars(-m.cap.after)} more than your room: the last to sign won’t fit.`}
          </p>
        )}
        {m.assistant && view === 'agents' && m.wave !== null && (
          <Text size="sm" role="note">
            Your assistant runs free agency. Take it back on the Front office page to bid yourself.
          </Text>
        )}
      </section>
      <Segmented label="Free agency" options={views} value={view} onChange={(v) => void navigate({ search: { view: v === 'agents' ? undefined : v }, replace: true })} grow />
      {view === 'agents' && m.bids.length > 0 && <Bids m={m} onOpen={show} />}
      {view === 'agents' && m.results.length > 0 && <Results m={m} />}
      {view === 'waivers' && <Claims m={m} move={move} />}
      {view === 'practice' && m.wire && m.squad.length > 0 && (
        <section className="cc-stat-section" aria-label="Your practice squad list">
          <h3 className="cc-stat-title">Your list ({m.squad.length})</h3>
          <p className="cc-stat-note">Signed in this order when the wire clears, a man a round with the other clubs, up to {m.roster.practice_limit}.</p>
          <div className="cc-gm-chips">
            {m.squad.map((p) => (
              <button key={p.id} type="button" className="cc-gm-chip" disabled={move.isPending} aria-label={`Take ${p.name} off the list`} onClick={() => move.mutate({ do: 'unsquad', player: p.id })}>
                {p.position} {p.name} ×
              </button>
            ))}
          </div>
        </section>
      )}
      <NativeSelect
        className="cc-select cc-season-pick"
        label="Position"
        size="md"
        value={search.position ?? ''}
        onChange={(e) => {
          const position = e.currentTarget.value || undefined
          void navigate({ search: (s) => ({ ...s, position }), replace: true })
        }}
        data={[{ value: '', label: 'Any' }, ...POSITIONS.filter((p) => m.counts[p.key] || p.key === search.position).map((p) => ({ value: p.key, label: `${p.key} (${m.counts[p.key] ?? 0})` }))]}
      />
      {view === 'agents' && (
        <Text size="sm" c="dimmed">
          {m.wave !== null ? `${m.total} players. The good ones hear every club’s offer when the wave signs; the others sign with you at once.` : `${m.total} without a team. They sign at once.`}
        </Text>
      )}
      {view === 'practice' && (
        <Text size="sm" c="dimmed">
          {m.offseason
            ? 'Practice squads are signed after the final cutdown.'
            : m.wire
              ? 'Young players without a club, the most promising first as your staff see them. List the ones you want.'
              : 'Young players without a club, the most promising first as your staff see them.'}
        </Text>
      )}
      {m.players.length === 0 ? (
        <p className="cc-stat-empty">Nobody.</p>
      ) : (
        <ul className="cc-honours-list" aria-label={view === 'waivers' ? 'On waivers' : 'Free agents'}>
          {m.players.map((p) => (
            <li key={p.player.id} className={view === 'practice' && m.wire ? 'cc-gm-with-button' : undefined}>
              <PlayerRowButton
                player={p.player}
                overall={p.overall}
                note={note(p)}
                tags={[p.bid ? 'Your bid' : null, p.claimed ? 'Claimed' : null, p.wanted ? 'On your list' : null].filter((t) => t !== null)}
                figure={view === 'practice' ? p.years_pro : dollars(view === 'waivers' && p.contract ? p.contract.average : p.wants)}
                figureLabel={view === 'waivers' ? 'A YEAR' : view === 'practice' ? 'YEARS PRO' : 'WANTS'}
                onClick={() => show(p.player)}
              />
              {view === 'practice' && m.wire && (
                <Button variant="default" size="sm" disabled={move.isPending} aria-label={`${p.wanted ? 'Take off the list' : 'List'}: ${p.player.name}`} onClick={() => move.mutate({ do: p.wanted ? 'unsquad' : 'squad', player: p.player.id })}>
                  {p.wanted ? 'Listed' : 'List'}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {view === 'agents' && m.signings.length > 0 && (
        <details className="cc-fold">
          <summary>The last wave’s biggest signings</summary>
          <div className="cc-nfl-fold">
            <ul className="cc-nfl-plain">
              {m.signings.map((s) => (
                <li key={s.id}>
                  <b>
                    {s.player?.position} {s.player?.name}
                  </b>{' '}
                  ({s.player?.overall}), {s.team?.nickname}: {s.text}
                </li>
              ))}
            </ul>
          </div>
        </details>
      )}
      {open && <GmPlayerSheet id={open.id} name={open.name} move={move} onClose={() => setOpen(null)} />}
    </GmFrame>
  )
}

function about(m: GmMarket): string {
  if (m.wire) return `The waiver wire clears ${m.next ? shortDate(m.next.date) : 'tomorrow'}.`
  if (m.wave !== null) return `The ${WAVES[m.wave] ?? `${m.wave + 1}th`} of ${m.waves} waves signs ${m.next ? shortDate(m.next.date) : 'soon'}.`
  return m.offseason ? 'The waves are over: whoever is left signs at once.' : `The next free agency opens ${shortDate(m.opens)}.`
}

function note(p: GmMarket['players'][number]): string {
  const parts = [`Age ${p.age}`]
  if (p.last_team) parts.push(`last with ${p.last_team.abbr}`)
  if (p.interest) parts.push(p.interest.clubs === 0 ? 'no other club seems interested' : `${p.interest.clubs} ${p.interest.clubs === 1 ? 'club' : 'clubs'} in for him${p.interest.low !== null && p.interest.high !== null ? `, up to about ${dollars((p.interest.low + p.interest.high) / 2)}` : ''}`)
  else if (p.contract) parts.push(`signed through ${p.contract.end}`)
  return parts.join(' · ')
}

function Bids({ m, onOpen }: { m: GmMarket; onOpen: (p: { id: number; name: string }) => void }) {
  return (
    <section className="cc-stat-section" aria-label="Your bids">
      <h3 className="cc-stat-title">Your bids</h3>
      <ul className="cc-honours-list">
        {m.bids.map((b) => (
          <li key={b.player.id}>
            <PlayerRowButton player={b.player} overall={b.overall} note={termsText(b.terms)} figure={dollars(b.hits[0]?.hit ?? 0)} figureLabel="THIS YEAR" onClick={() => onOpen(b.player)} />
            <AnswerLine answer={b.answer} />
          </li>
        ))}
      </ul>
    </section>
  )
}

function Results({ m }: { m: GmMarket }) {
  const last = Math.max(...m.results.map((r) => r.wave))
  return (
    <section className="cc-stat-section" aria-label="How your bids went">
      <h3 className="cc-stat-title">How your bids went</h3>
      <ul className="cc-gm-log">
        {m.results.map((r) => (
          <li key={`${r.wave}-${r.player}`} data-result={r.result} data-old={r.wave !== last || undefined}>
            <span className="cc-label">
              {WAVES[r.wave]} wave · {r.position} · you bid {dollars(r.bid)}
            </span>
            <span>{r.text}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Claims({ m, move }: { m: GmMarket; move: GmMover }) {
  return (
    <section className="cc-stat-section" aria-label="Your claims">
      <h3 className="cc-stat-title">Your claims ({m.claims.length})</h3>
      {m.claims.length === 0 ? (
        <p className="cc-stat-note">None. Tap a player to claim him; the clubs choose in the order of last season’s records, the worst first.</p>
      ) : (
        <div className="cc-gm-chips">
          {m.claims.map((c) => (
            <button key={c.id} type="button" className="cc-gm-chip" disabled={move.isPending} aria-label={`Take back the claim for ${c.name}`} onClick={() => move.mutate({ do: 'unclaim', player: c.id })}>
              {c.position} {c.name}
              {c.drop && ` for ${c.drop.name}`} ×
            </button>
          ))}
        </div>
      )}
    </section>
  )
}
