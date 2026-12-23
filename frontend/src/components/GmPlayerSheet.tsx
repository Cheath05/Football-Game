import { Alert, Button, Modal, NativeSelect, NumberInput, Skeleton, Text } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useGmOffice, useGmPlayer, useQuote, type GmAction, type GmMove, type GmMover, type GmPlayer } from '../api/nflGm'
import { clubName, dollars, experienceWords } from '../lib/nfl'
import { capText, fromForm, rowNote, termsText, toForm } from '../lib/nflGm'
import StatTable from './game/StatTable'
import { AnswerLine } from './GmBits'

const SEND: Record<'resign' | 'bid' | 'sign', string> = { resign: 'Re-sign him', bid: 'Put in the bid', sign: 'Sign him' }
const DEAL: Record<'resign' | 'bid' | 'sign', string> = { resign: 'A new deal', bid: 'Your bid for the next wave', sign: 'An offer' }

/** A player as the general manager deals with him: his contract, what he wants, an offer with what it
 * would do as it is put together, and every move with its cost or why it can't be made. It closes
 * once a move is made; the page says what happened. */
export default function GmPlayerSheet({ id, name, move, onClose }: { id: number; name: string; move: GmMover; onClose: () => void }) {
  const loaded = useGmPlayer(id)
  const p = loaded.data
  const send = (m: GmMove) => move.mutate(m, { onSuccess: onClose })
  return (
    <Modal opened onClose={onClose} title={name} centered closeButtonProps={{ 'aria-label': 'Close', size: 44 }}>
      <div className="cc-confirm cc-gm-sheet">
        {move.error && (
          <Alert color="red" variant="light" role="alert">
            {errorText(move.error)}
          </Alert>
        )}
        {loaded.error ? (
          <Text role="alert">{errorText(loaded.error)}</Text>
        ) : !p ? (
          <Skeleton h={260} radius="lg" />
        ) : (
          <Sheet p={p} busy={move.isPending} send={send} />
        )}
      </div>
    </Modal>
  )
}

function Sheet({ p, busy, send }: { p: GmPlayer; busy: boolean; send: (m: GmMove) => void }) {
  const c = p.contract
  const [sure, setSure] = useState<GmAction | null>(null)
  return (
    <>
      <Text size="sm">
        <b>
          {p.player.position} · {p.overall} overall
        </b>{' '}
        · {experienceWords(p.years_pro)} · {rowNote(p)}
        {p.club && !p.mine && ` · ${clubName(p.club)}`}
      </Text>
      <Text size="sm" c="dimmed">
        {c ? `${c.label}: ${dollars(c.average)} a year through ${c.end}. ` : 'A free agent. '}
        The market would pay him about {dollars(p.market)} a year.
      </Text>
      {p.deal && <DealForm key={p.player.id} p={p} deal={p.deal} busy={busy} send={send} />}
      {p.actions.length > 0 && (
        <ul className="cc-gm-actions" aria-label="Moves">
          {p.actions.map((a) =>
            a.kind === 'claim' ? (
              <li key="claim">
                <Claim p={p} busy={busy} send={send} />
              </li>
            ) : (
              <li key={a.kind}>
                <Button variant={sure?.kind === a.kind ? 'filled' : 'default'} disabled={!a.ok || busy} loading={busy && sure?.kind === a.kind} onClick={() => (sure?.kind === a.kind ? send({ do: 'move', player: p.player.id, kind: a.kind as Exclude<GmAction['kind'], 'claim'> }) : setSure(a))}>
                  {sure?.kind === a.kind ? `Confirm: ${a.label.toLowerCase()}` : a.label}
                </Button>
                <span className="cc-gm-effect" data-refused={!a.ok || undefined}>
                  {a.ok ? (
                    <>
                      {a.about}. {effect(a)}
                    </>
                  ) : (
                    a.reason
                  )}
                </span>
              </li>
            ),
          )}
        </ul>
      )}
      {p.years.length > 0 && (
        <details className="cc-fold">
          <summary>His contract by year</summary>
          <div className="cc-nfl-fold">
            <StatTable
              title="By year"
              rows={p.years}
              rowKey={(y) => y.season}
              first={{ label: 'Season', value: (y) => y.season }}
              columns={[
                { label: 'CAP', title: 'Cap hit', value: (y) => dollars(y.hit) },
                { label: 'SALARY', title: 'Salary', value: (y) => dollars(y.base) },
                { label: 'BONUS', title: 'The bonus’s share', value: (y) => dollars(y.bonus) },
                { label: 'IF CUT', title: 'Dead money if he were cut that year', value: (y) => dollars(y.dead) },
              ]}
              empty="None."
            />
          </div>
        </details>
      )}
      <Link className="cc-nfl-link" to="/players/$id" params={{ id: String(p.player.id) }}>
        His page
      </Link>
    </>
  )
}

/** A move's cost in words; a cut before June 1 beside the same cut after it. */
function effect(a: GmAction): string {
  const cap = capText(a.cap_now, a.cap_next)
  const parts = [`${cap.charAt(0).toUpperCase()}${cap.slice(1)}${a.dead ? `, with ${dollars(a.dead)} of dead money` : ''}.`]
  if (a.june) parts.push(`Before June 1 all ${dollars(a.june.before.now)} counts now; after it ${dollars(a.june.after.now)} now and ${dollars(a.june.after.next)} next year.`)
  return parts.join(' ')
}

function DealForm({ p, deal, busy, send }: { p: GmPlayer; deal: NonNullable<GmPlayer['deal']>; busy: boolean; send: (m: GmMove) => void }) {
  const [form, setForm] = useState(() => toForm(p.bid ?? deal.terms))
  const terms = fromForm(form)
  const [still] = useDebouncedValue(JSON.stringify(terms), 250)
  const quote = useQuote(p.player.id, JSON.parse(still) as typeof terms)
  const q = quote.data
  const fresh = still === JSON.stringify(terms) && !quote.isPlaceholderData
  const set = (next: Partial<typeof form>) => setForm((f) => ({ ...f, ...next }))
  return (
    <section className="cc-stat-section" aria-label={DEAL[deal.kind]}>
      <h3 className="cc-stat-title">{DEAL[deal.kind]}</h3>
      <p className="cc-stat-note">
        {p.player.name} wants {termsText(deal.terms)}.{deal.note && ` ${deal.note}`}
      </p>
      <div className="cc-rec-filters">
        <NativeSelect className="cc-select" label="Years" size="md" value={String(form.years)} onChange={(e) => set({ years: Number(e.currentTarget.value) })} data={Array.from({ length: deal.max_years }, (_, i) => ({ value: String(i + 1), label: String(i + 1) }))} />
        <NumberInput className="cc-input" label="A year ($M)" size="md" value={form.millions} onChange={(v) => set({ millions: Number(v) || 0 })} min={0} step={0.25} decimalScale={2} hideControls inputMode="decimal" />
        <NumberInput className="cc-input" label="Bonus (%)" size="md" value={form.bonus} onChange={(v) => set({ bonus: Number(v) || 0 })} min={0} max={100} step={5} hideControls inputMode="numeric" />
        <NumberInput className="cc-input" label="Guaranteed (%)" size="md" value={form.guaranteed} onChange={(v) => set({ guaranteed: Number(v) || 0 })} min={0} max={100} step={5} hideControls inputMode="numeric" />
      </div>
      <div className="cc-gm-quote" aria-live="polite" data-waiting={!fresh || undefined}>
        {quote.error ? (
          <p className="cc-gm-answer" data-level="no">
            {errorText(quote.error)}
          </p>
        ) : q ? (
          <>
            {q.ok ? <AnswerLine answer={q.answer} /> : <AnswerLine answer={{ level: 'no', text: q.reason ?? 'That can’t be done.' }} />}
            <ul className="cc-gm-hits" aria-label="Cap hits">
              {q.hits.map((h) => (
                <li key={h.season}>
                  <span className="cc-label">{h.season}</span>
                  <span className="cc-num">{dollars(h.hit)}</span>
                </li>
              ))}
            </ul>
            {q.room_after !== null && q.ok && deal.kind !== 'resign' && <p className="cc-stat-note">Leaves {dollars(q.room_after)} of cap room.</p>}
          </>
        ) : (
          <Skeleton h={60} radius="md" />
        )}
      </div>
      <div className="cc-game-buttons">
        <Button loading={busy} disabled={!q?.ok || !fresh} onClick={() => send({ do: deal.kind === 'resign' ? 'resign' : 'offer', player: p.player.id, terms })}>
          {p.bid ? 'Change the bid' : SEND[deal.kind]}
        </Button>
        {p.bid && (
          <Button variant="default" disabled={busy} onClick={() => send({ do: 'withdraw', player: p.player.id })}>
            Withdraw it
          </Button>
        )}
      </div>
    </section>
  )
}

/** A waiver claim: with a full roster somebody has to go for him. */
function Claim({ p, busy, send }: { p: GmPlayer; busy: boolean; send: (m: GmMove) => void }) {
  const office = useGmOffice()
  const [drop, setDrop] = useState('')
  const men = (office.data?.players ?? []).filter((r) => r.slot === 'active').sort((a, b) => a.overall - b.overall)
  const full = office.data !== undefined && office.data.roster.active >= office.data.roster.limit
  return (
    <div className="cc-confirm">
      <NativeSelect
        className="cc-select"
        label={full ? 'Your roster is full: let go' : 'If your roster is full, let go'}
        size="md"
        value={drop}
        onChange={(e) => setDrop(e.currentTarget.value)}
        data={[{ value: '', label: 'Nobody' }, ...men.map((m) => ({ value: String(m.player.id), label: `${m.player.position} ${m.player.name} (${m.overall})` }))]}
      />
      <Button loading={busy} disabled={full && !drop} onClick={() => send({ do: 'claim', player: p.player.id, drop: drop ? Number(drop) : null })}>
        Put in a claim
      </Button>
      <span className="cc-gm-effect">He comes with his contract, if no club ahead of you in line wants him. The worst records choose first.</span>
    </div>
  )
}
