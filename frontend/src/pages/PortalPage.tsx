import { Alert, Button, NativeSelect, Skeleton, Text, Title } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useAtRisk, usePortal, usePortalMove, usePortalOffers, type PortalMove } from '../api/hooks'
import type { AtRiskPlayer, Entrant, PayRole, PortalOffersOut, PortalWindow } from '../api/types'
import CompareLink from '../components/CompareLink'
import PayOffer, { type PayTerms } from '../components/PayOffer'
import QueryProblem from '../components/QueryProblem'
import { PortalAssistant, RosterPlan } from '../components/RosterPlan'
import Segmented from '../components/Segmented'
import { playerRef } from '../lib/compare'
import { money } from '../lib/management'
import { usePageHeader } from '../lib/pageHeader'
import { POSITIONS } from '../lib/positions'
import { shortDate } from '../lib/recruiting'

export type PortalView = 'plan' | 'at-risk' | 'entrants' | 'offers'

const VIEWS: readonly { value: PortalView; label: string }[] = [
  { value: 'plan', label: 'Plan' },
  { value: 'at-risk', label: 'At risk' },
  { value: 'entrants', label: 'Entrants' },
  { value: 'offers', label: 'Your offers' },
]

const STATE: Record<PortalWindow['state'], string> = { before: 'Not open yet', open: 'Open', deciding: 'Players deciding', closed: 'Closed' }

// The transfer portal (M8): the window and its rounds; before it, the user's players likely to leave
// and retention offers to keep them; in it, the entrants (filtered) and offers to them; and the
// user's offers, with next season's cap and the NIL the collective has.
export default function PortalPage() {
  usePageHeader('Transfer portal')
  const search = useSearch({ from: '/portal' })
  const navigate = useNavigate({ from: '/portal' })
  const atRisk = useAtRisk()
  const offers = usePortalOffers()
  const move = usePortalMove()
  const [offering, setOffering] = useState<{ kind: 'retain' | 'offer'; id: number; name: string; worth: number; start: PayTerms; about: string } | null>(null)

  const win = atRisk.data?.window
  if (atRisk.error) return <QueryProblem error={atRisk.error} onRetry={() => void atRisk.refetch()} />
  if (!win || !offers.data) {
    return (
      <div className="cc-manage">
        <Skeleton h={40} w={220} />
        <Skeleton h={90} radius="lg" />
        <Skeleton h={420} radius="lg" />
      </div>
    )
  }
  const view = search.view ?? 'plan'
  const o = offers.data
  const send = (m: PortalMove) => move.mutate(m, { onSuccess: () => setOffering(null) })
  return (
    <div className="cc-manage">
      <div>
        <Title order={2}>Transfer portal</Title>
        <Text size="sm" c="dimmed">
          The {win.season} window: {shortDate(win.opens)}-{shortDate(win.closes)} · {STATE[win.state]}
          {win.state !== 'before' && ` · ${win.entrants} entrants, ${win.undecided} undecided`}
        </Text>
      </div>
      {move.error && (
        <Alert color="red" variant="light" role="alert" withCloseButton onClose={() => move.reset()} closeButtonLabel="Dismiss">
          {errorText(move.error)}
        </Alert>
      )}
      <section className="cc-stat-section" aria-label="Money for offers">
        <div className="cc-rec-week">
          <div>
            <div className="cc-label">Next season's cap</div>
            <div className="cc-budget-value">{money(o.next_season_cap)}</div>
          </div>
          <div>
            <div className="cc-label">NIL available</div>
            <div className="cc-budget-value">{money(o.nil_available)}</div>
          </div>
          <div>
            <div className="cc-label">Your offers</div>
            <div className="cc-budget-value">{o.offers.filter((x) => x.status === 'open').length}</div>
          </div>
        </div>
        <Text size="sm" c="dimmed">
          Rounds: {win.rounds.map(shortDate).join(', ')}
        </Text>
      </section>
      <PortalAssistant
        busy={move.isPending}
        onPick={(p) =>
          setOffering({ kind: p.kind, id: p.id, name: p.name, worth: p.worth, start: { revenue_share: p.revenue_share, nil: p.nil, role: (p.role as PayRole | null) ?? null }, about: p.about })
        }
      />
      <Segmented label="Portal view" options={VIEWS} value={view} onChange={(next) => void navigate({ search: (s) => ({ ...s, view: next }), replace: true })} grow />
      {view === 'plan' && <RosterPlan />}
      {view === 'at-risk' && (
        <AtRisk
          players={atRisk.data?.players ?? []}
          canRetain={win.state === 'before'}
          busy={move.isPending}
          onRetain={(p) =>
            setOffering({
              kind: 'retain',
              id: p.id,
              name: `${p.first_name} ${p.last_name}`,
              worth: p.worth,
              start: { revenue_share: p.retention?.revenue_share ?? p.revenue_share, nil: p.retention?.nil ?? 0, role: (p.retention?.role as PayRole | null) ?? null },
              about: `${Math.round(p.chance * 100)}% likely to enter the portal (${p.reason}). A retention offer is next season's pay: kept, it lowers his chance.`,
            })
          }
        />
      )}
      {view === 'entrants' && (
        <Entrants
          busy={move.isPending}
          onOffer={(e) =>
            setOffering({
              kind: 'offer',
              id: e.id,
              name: `${e.first_name} ${e.last_name}`,
              worth: e.worth,
              start: { revenue_share: e.my_offer?.revenue_share ?? Math.round(e.worth * 0.7), nil: e.my_offer?.nil ?? Math.round(e.worth * 0.3), role: (e.my_offer?.role as PayRole | null) ?? null },
              about: `From ${e.from} (${e.reason}). He decides ${shortDate(e.decides)} and has ${e.offers} ${e.offers === 1 ? 'offer' : 'offers'}.`,
            })
          }
          onWithdraw={(e) => send({ move: 'withdraw', player_id: e.id })}
        />
      )}
      {view === 'offers' && <Offers offers={o} busy={move.isPending} onWithdraw={(id) => send({ move: 'withdraw', player_id: id })} />}
      {offering && (
        <PayOffer
          opened
          title={`${offering.kind === 'retain' ? 'Keep' : 'Offer'} ${offering.name}`}
          about={offering.about}
          worth={offering.worth}
          start={offering.start}
          cap={o.next_season_cap}
          nil={o.nil_available}
          busy={move.isPending}
          onClose={() => setOffering(null)}
          send={offering.kind === 'retain' ? 'Make retention offer' : 'Send offer'}
          onSend={(t) => send({ move: offering.kind, player_id: offering.id, ...t })}
        />
      )}
    </div>
  )
}

/** A team key as a name: "ohio-state" → "Ohio State". */
const school = (key: string) => key.split('-').map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(' ')

function PlayerName({ id, first, last }: { id: number; first: string; last: string }) {
  return (
    <Link to="/players/$id" params={{ id: String(id) }} className="cc-rec-name">
      {first} {last}
    </Link>
  )
}

function AtRisk({ players, canRetain, busy, onRetain }: { players: AtRiskPlayer[]; canRetain: boolean; busy: boolean; onRetain: (p: AtRiskPlayer) => void }) {
  return (
    <section className="cc-stat-section" aria-labelledby="portal-risk">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="portal-risk">
          Likely to leave
        </h3>
        <Text size="sm" c="dimmed">
          {canRetain ? 'Retention offers close when the window opens' : 'The window is open: retention is over'}
        </Text>
      </div>
      {players.length === 0 ? (
        <p className="cc-stat-empty">Nobody looks likely to leave.</p>
      ) : (
        <ul className="cc-staff cc-rec-list" aria-label="Players at risk">
          {players.slice(0, 40).map((p) => (
            <li key={p.id} className="cc-staff-row">
              <div className="cc-staff-who">
                <PlayerName id={p.id} first={p.first_name} last={p.last_name} />
                <span className="cc-staff-sub">
                  {p.position} · {p.overall} OVR · {p.reason}
                </span>
                <span className="cc-staff-sub">
                  Paid {money(p.revenue_share)} of {money(p.worth)} worth
                  {p.retention && ` · retention: ${money(p.retention.revenue_share + p.retention.nil)}${p.retention.role ? `, ${p.retention.role}` : ''}`}
                </span>
              </div>
              <div className="cc-staff-act">
                <span className="cc-num cc-portal-chance" style={{ color: p.chance >= 0.3 ? '#fa5252' : p.chance >= 0.15 ? '#f59f00' : 'var(--cc-dim)' }}>
                  {Math.round(p.chance * 100)}%
                </span>
                <Button variant="light" disabled={!canRetain || busy} onClick={() => onRetain(p)} aria-label={`Retention offer to ${p.first_name} ${p.last_name}`}>
                  {p.retention ? 'Change' : 'Retain'}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

const STATUSES = [
  { value: '', label: 'Any' },
  { value: 'open', label: 'Undecided' },
  { value: 'committed', label: 'Committed' },
  { value: 'signed', label: 'Signed' },
  { value: 'unsigned', label: 'Unsigned' },
]
const OVERALLS = [
  { value: '', label: 'Any' },
  { value: '70', label: '70+' },
  { value: '75', label: '75+' },
  { value: '80', label: '80+' },
  { value: '85', label: '85+' },
]

/** The entrants, filtered. The filters are kept in the address, so Back from a player returns to
 * the same list. */
function Entrants({ busy, onOffer, onWithdraw }: { busy: boolean; onOffer: (e: Entrant) => void; onWithdraw: (e: Entrant) => void }) {
  const search = useSearch({ from: '/portal' })
  const navigate = useNavigate({ from: '/portal' })
  const filters = { position: search.position, status: search.status, min_overall: search.min_overall }
  const portal = usePortal(filters)
  const set = (change: Partial<typeof filters>) => void navigate({ search: (s) => ({ ...s, ...change }), replace: true })
  return (
    <section className="cc-stat-section" aria-labelledby="portal-entrants">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="portal-entrants">
          Entrants
        </h3>
        <Text size="sm" c="dimmed">
          {portal.data ? `${portal.data.entrants.length} shown` : ''}
        </Text>
      </div>
      <div className="cc-rec-filters">
        <NativeSelect className="cc-select" label="Position" size="md" value={filters.position ?? ''} onChange={(e) => set({ position: e.currentTarget.value || undefined })} data={[{ value: '', label: 'Any' }, ...POSITIONS.map((p) => ({ value: p.key, label: p.key }))]} />
        <NativeSelect className="cc-select" label="Status" size="md" value={filters.status ?? ''} onChange={(e) => set({ status: e.currentTarget.value || undefined })} data={STATUSES} />
        <NativeSelect className="cc-select" label="Overall" size="md" value={filters.min_overall === undefined ? '' : String(filters.min_overall)} onChange={(e) => set({ min_overall: e.currentTarget.value ? Number(e.currentTarget.value) : undefined })} data={OVERALLS} />
      </div>
      {portal.error ? (
        <QueryProblem error={portal.error} onRetry={() => void portal.refetch()} />
      ) : !portal.data ? (
        <Skeleton h={300} radius="lg" />
      ) : portal.data.entrants.length === 0 ? (
        <p className="cc-stat-empty">{portal.data.window.state === 'before' ? `Nobody yet: the window opens ${shortDate(portal.data.window.opens)}.` : 'No entrants match.'}</p>
      ) : (
        <ul className="cc-staff cc-rec-list" aria-label="Entrants">
          {portal.data.entrants.map((e) => {
            const open = e.status === 'open'
            const mine = e.my_offer && e.my_offer.status === 'open' ? e.my_offer : null
            return (
              <li key={e.id} className="cc-staff-row" data-status={e.status}>
                <div className="cc-staff-who">
                  <PlayerName id={e.id} first={e.first_name} last={e.last_name} />
                  <span className="cc-staff-sub">
                    {e.position} · {e.overall} OVR · {e.seasons_left} {e.seasons_left === 1 ? 'season' : 'seasons'} left · {school(e.from)}
                    {e.to && ` → ${school(e.to)}`}
                  </span>
                  <span className="cc-staff-sub">
                    {e.reason} · worth {money(e.worth)} · {e.offers} {e.offers === 1 ? 'offer' : 'offers'}
                    {open ? ` · decides ${shortDate(e.decides)}` : ` · ${e.status}`}
                    {mine && ` · your offer ${money(mine.revenue_share + mine.nil)}`}
                  </span>
                </div>
                <div className="cc-staff-act">
                  {open && (
                    <Button variant={mine ? 'light' : 'filled'} disabled={busy} onClick={() => onOffer(e)} aria-label={`${mine ? 'Change your offer to' : 'Offer'} ${e.first_name} ${e.last_name}`}>
                      {mine ? 'Change' : 'Offer'}
                    </Button>
                  )}
                  {open && mine && (
                    <Button variant="subtle" color="gray" disabled={busy} onClick={() => onWithdraw(e)} aria-label={`Withdraw your offer to ${e.first_name} ${e.last_name}`}>
                      Withdraw
                    </Button>
                  )}
                  <CompareLink person={playerRef(e.id)} name={`${e.first_name} ${e.last_name}`} variant="subtle" />
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

function Offers({ offers, busy, onWithdraw }: { offers: PortalOffersOut; busy: boolean; onWithdraw: (id: number) => void }) {
  return (
    <section className="cc-stat-section" aria-labelledby="portal-offers">
      <h3 className="cc-stat-title" id="portal-offers">
        Your offers
      </h3>
      {offers.offers.length === 0 ? (
        <p className="cc-stat-empty">No offers made.</p>
      ) : (
        <ul className="cc-staff cc-rec-list" aria-label="Your offers">
          {offers.offers.map((x) => (
            <li key={`${x.kind}-${x.player_id}`} className="cc-staff-row">
              <div className="cc-staff-who">
                <PlayerName id={x.player_id} first={x.first_name} last={x.last_name} />
                <span className="cc-staff-sub">
                  {x.position} · {x.overall} OVR · {x.kind === 'retention' ? 'Retention' : 'Transfer'} · {shortDate(x.date)}
                </span>
                <span className="cc-staff-sub">
                  {money(x.revenue_share)} revenue share + {money(x.nil)} NIL{x.role && ` · ${x.role}`} · {x.status}
                </span>
              </div>
              <div className="cc-staff-act">
                {x.kind === 'transfer' && x.status === 'open' && (
                  <Button variant="subtle" color="gray" disabled={busy} onClick={() => onWithdraw(x.player_id)} aria-label={`Withdraw your offer to ${x.first_name} ${x.last_name}`}>
                    Withdraw
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
