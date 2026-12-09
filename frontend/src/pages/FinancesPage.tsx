import { Alert, Button, Modal, NumberInput, Skeleton, Text, Title } from '@mantine/core'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useFinances, useLedger, useRevenueShare, useSetRevenueShare, useUpgradeFacility } from '../api/hooks'
import type { Facility, FinancesOut, RevenueShareOut } from '../api/types'
import { BudgetHelp, FacilityHelp, MoneyHelp, NilHelp, ShareHelp } from '../components/FinanceHelp'
import QueryProblem from '../components/QueryProblem'
import { money } from '../lib/management'
import { usePageHeader } from '../lib/pageHeader'
import { shortDate } from '../lib/recruiting'

const KINDS: Record<string, string> = {
  opening: 'Opening reserves',
  tickets: 'Tickets',
  tv: 'TV',
  donors: 'Donors',
  support: 'Institutional support',
  cfp: 'Playoff',
  bowl: 'Bowl',
  staff: 'Staff salaries',
  revenue_share: 'Revenue share',
  facilities: 'Facility upkeep',
  recruiting: 'Recruiting travel',
  operations: 'Operations',
  upgrade: 'Facility upgrades',
}
const kindName = (kind: string) => KINDS[kind] ?? kind
const GOALS: Record<string, string> = { playoff: 'Make the playoff', 'conference title contender': 'Contend for the conference title', 'bowl game': 'Reach a bowl game', improvement: 'Improve on last season' }

// The program's money (M8): the AD's budget and goal, the season's revenue and costs and the
// reserves; the NIL collective; facilities and their upgrades; the revenue-share split (edited in
// the preseason, or set back to the automatic one); and the ledger.
export default function FinancesPage() {
  usePageHeader('Finances')
  const finances = useFinances()
  if (finances.error) return <QueryProblem error={finances.error} onRetry={() => void finances.refetch()} />
  const f = finances.data
  if (!f) {
    return (
      <div className="cc-manage">
        <Skeleton h={40} w={180} />
        <Skeleton h={120} radius="lg" />
        <Skeleton h={420} radius="lg" />
      </div>
    )
  }
  return (
    <div className="cc-manage">
      <Title order={2}>Finances: {f.season}</Title>
      <Budget f={f} />
      <div className="cc-manage-cols">
        <Collective f={f} />
        <Breakdown f={f} />
      </div>
      <Facilities f={f} />
      <RevenueShare f={f} />
      <Ledger season={f.season} />
    </div>
  )
}

function Figure({ label, value, tone }: { label: string; value: string; tone?: 'good' | 'bad' }) {
  return (
    <div>
      <div className="cc-label">{label}</div>
      <div className="cc-budget-value" style={tone ? { color: tone === 'good' ? 'var(--cc-good)' : '#fa5252' } : undefined}>
        {value}
      </div>
    </div>
  )
}

function Budget({ f }: { f: FinancesOut }) {
  const spent = f.budget > 0 ? Math.min(1, f.costs / f.budget) : 0
  return (
    <section className="cc-stat-section" aria-labelledby="fin-budget">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="fin-budget">
          Budget
        </h3>
        <Text size="sm" c="dimmed">
          Goal: {GOALS[f.goal] ?? f.goal} · {f.expected_wins.toFixed(1)} wins expected
        </Text>
      </div>
      <div className="cc-rec-week">
        <Figure label="Budget" value={money(f.budget)} />
        <Figure label="Left" value={money(f.budget_left)} tone={f.budget_left < 0 ? 'bad' : undefined} />
        <Figure label="Reserves" value={money(f.reserves)} tone={f.reserves < 0 ? 'bad' : undefined} />
        <Figure label="Revenue" value={money(f.revenue)} />
        <Figure label="Costs" value={money(f.costs)} />
        <Figure label="Net" value={money(f.net)} tone={f.net < 0 ? 'bad' : f.net > 0 ? 'good' : undefined} />
      </div>
      <div className="cc-bar cc-budget-bar" role="img" aria-label={`${Math.round(spent * 100)}% of the budget spent`}>
        <span className="cc-bar-fill" style={{ width: `${spent * 100}%`, background: spent >= 1 ? '#fa5252' : 'var(--cc-accent)' }} />
      </div>
      <BudgetHelp f={f} />
    </section>
  )
}

function Collective({ f }: { f: FinancesOut }) {
  const available = Math.max(0, f.nil_collective - f.nil_spent)
  const used = f.nil_collective > 0 ? Math.min(1, f.nil_spent / f.nil_collective) : 0
  return (
    <section className="cc-stat-section" aria-labelledby="fin-nil">
      <h3 className="cc-stat-title" id="fin-nil">
        NIL collective
      </h3>
      <div className="cc-rec-card">
        <div className="cc-rec-week">
          <Figure label="Collective" value={money(f.nil_collective)} />
          <Figure label="Spent" value={money(f.nil_spent)} />
          <Figure label="Available" value={money(available)} />
        </div>
        <div className="cc-bar cc-budget-bar" role="img" aria-label={`${Math.round(used * 100)}% of the collective spent`}>
          <span className="cc-bar-fill" style={{ width: `${used * 100}%`, background: 'var(--cc-accent)' }} />
        </div>
        <Text size="sm" c="dimmed">
          Paid to transfers when they commit; it grows with wins, titles and the playoff.
        </Text>
      </div>
      <NilHelp rules={f.rules} />
    </section>
  )
}

function Breakdown({ f }: { f: FinancesOut }) {
  return (
    <section className="cc-stat-section" aria-labelledby="fin-kinds">
      <h3 className="cc-stat-title" id="fin-kinds">
        Money in and out
      </h3>
      {f.by_kind.length === 0 ? (
        <p className="cc-stat-empty">Nothing posted yet.</p>
      ) : (
        <ul className="cc-rec-kinds" aria-label="Money by kind">
          {f.by_kind.map((k) => (
            <li key={k.kind}>
              <span>{kindName(k.kind)}</span>
              <span className="cc-num" style={{ color: k.amount < 0 ? '#fa5252' : 'var(--cc-good)' }}>
                {money(k.amount)}
              </span>
            </li>
          ))}
        </ul>
      )}
      <MoneyHelp rules={f.rules} />
    </section>
  )
}

function Facilities({ f }: { f: FinancesOut }) {
  const upgrade = useUpgradeFacility()
  const [confirm, setConfirm] = useState<Facility | null>(null)
  return (
    <section className="cc-stat-section" aria-labelledby="fin-facilities">
      <h3 className="cc-stat-title" id="fin-facilities">
        Facilities
      </h3>
      {upgrade.error && (
        <Alert color="red" variant="light" role="alert" withCloseButton onClose={() => upgrade.reset()} closeButtonLabel="Dismiss">
          {errorText(upgrade.error)}
        </Alert>
      )}
      <FacilityHelp rules={f.rules} />
      <ul className="cc-staff" aria-label="Facilities">
        {f.facilities.map((x) => {
          const why = x.upgrading_to ? `Level ${x.upgrading_to} ready ${x.ready ? shortDate(x.ready) : 'soon'}` : x.upgrade_cost === null ? 'At the top level' : x.upgrade_cost > f.reserves ? `Needs ${money(x.upgrade_cost - f.reserves)} more in reserves` : null
          return (
            <li key={x.kind} className="cc-staff-row">
              <div className="cc-staff-who">
                <span className="cc-staff-name">{x.name}</span>
                <span className="cc-rec-pips" role="img" aria-label={`Level ${x.level} of 10`}>
                  {Array.from({ length: 10 }, (_, i) => (
                    <span key={i} data-on={i < x.level || undefined} data-next={(x.upgrading_to !== null && i >= x.level && i < x.upgrading_to) || undefined} />
                  ))}
                </span>
                <span className="cc-staff-sub">
                  Level {x.level} · upkeep {money(x.upkeep)} a year
                  {x.upgrade_cost !== null && !x.upgrading_to && ` · next level ${money(x.upgrade_cost)}, ${x.months} months`}
                </span>
                <ul className="cc-fac-helps" aria-label={`What the ${x.name.toLowerCase()} does`}>
                  {x.helps.map((h) => (
                    <li key={h}>
                      <b>Helps:</b> {h}
                    </li>
                  ))}
                  {x.next_level.length > 0 && (
                    <li className="cc-dim">
                      <b>Level {x.level + 1}:</b> {x.next_level.join('; ')}
                    </li>
                  )}
                </ul>
              </div>
              <div className="cc-staff-act">
                <Button variant="light" disabled={!!why || upgrade.isPending} onClick={() => setConfirm(x)} aria-label={`Upgrade the ${x.name.toLowerCase()}`}>
                  Upgrade
                </Button>
                {why && <span className="cc-staff-why">{why}</span>}
              </div>
            </li>
          )
        })}
      </ul>
      <Modal opened={!!confirm} onClose={() => setConfirm(null)} title={confirm ? `Upgrade the ${confirm.name.toLowerCase()}?` : ''} centered>
        {confirm && (
          <div className="cc-confirm">
            <Text size="sm">
              Level {confirm.level + 1} costs {money(confirm.upgrade_cost ?? 0)} from reserves ({money(f.reserves)}) and takes {confirm.months} months. Upkeep rises by{' '}
              {money(f.rules.upkeep_per_level)} a year.
            </Text>
            {confirm.next_level.length > 0 && (
              <Text size="sm" c="dimmed">
                It adds: {confirm.next_level.join('; ')}.
              </Text>
            )}
            <div className="cc-game-buttons">
              <Button loading={upgrade.isPending} onClick={() => upgrade.mutate(confirm.kind, { onSettled: () => setConfirm(null) })}>
                Upgrade
              </Button>
              <Button variant="default" onClick={() => setConfirm(null)}>
                Not now
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </section>
  )
}

/** The revenue-share split: each player's share against his worth, under the cap. In the preseason
 * the user can change it, or put it back to the automatic split. */
function RevenueShare({ f }: { f: FinancesOut }) {
  const share = useRevenueShare()
  const set = useSetRevenueShare()
  const [draft, setDraft] = useState<Record<number, number>>({}) // $K, by player
  if (share.error) return <QueryProblem error={share.error} onRetry={() => void share.refetch()} />
  const s = share.data
  if (!s) return <Skeleton h={300} radius="lg" />
  const changed = Object.entries(draft).filter(([id, k]) => s.players.find((p) => p.id === Number(id))?.revenue_share !== k * 100_000)
  const total = s.total + changed.reduce((sum, [id, k]) => sum + k * 100_000 - (s.players.find((p) => p.id === Number(id))?.revenue_share ?? 0), 0)
  const used = s.cap > 0 ? Math.min(1, total / s.cap) : 1
  const save = () =>
    set.mutate({ amounts: Object.fromEntries(changed.map(([id, k]) => [Number(id), k * 100_000])) }, { onSuccess: () => setDraft({}) })
  return (
    <section className="cc-stat-section" aria-labelledby="fin-share">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="fin-share">
          Revenue share
        </h3>
        <Text size="sm" c="dimmed">
          {s.editable ? 'Set before the season starts' : 'Set for the season'}
        </Text>
      </div>
      {set.error && (
        <Alert color="red" variant="light" role="alert" withCloseButton onClose={() => set.reset()} closeButtonLabel="Dismiss">
          {errorText(set.error)}
        </Alert>
      )}
      <ShareTotals s={s} total={total} used={used} />
      <ShareHelp rules={f.rules} />
      {s.editable && (
        <div className="cc-game-buttons">
          <Button disabled={changed.length === 0 || total > s.cap} loading={set.isPending} onClick={save}>
            Save {changed.length > 0 ? `${changed.length} ${changed.length === 1 ? 'change' : 'changes'}` : 'changes'}
          </Button>
          <Button variant="default" disabled={set.isPending} onClick={() => set.mutate('auto', { onSuccess: () => setDraft({}) })}>
            Auto split
          </Button>
        </div>
      )}
      <ul className="cc-staff cc-rec-list" aria-label="Players' revenue share">
        {s.players.map((p) => {
          const k = draft[p.id] ?? Math.round(p.revenue_share / 100_000)
          return (
            <li key={p.id} className="cc-staff-row cc-share-row">
              <div className="cc-staff-who">
                <span className="cc-staff-name">
                  {p.first_name} {p.last_name}
                </span>
                <span className="cc-staff-sub">
                  {p.position} · {p.overall} OVR · worth {money(p.worth)}
                  {p.nil > 0 && ` · NIL ${money(p.nil)}`}
                  {p.role && ` · promised ${p.role}`}
                </span>
                {p.underpaid && <span className="cc-staff-sub cc-share-under">Underpaid</span>}
              </div>
              <div className="cc-staff-act">
                {s.editable ? (
                  <NumberInput
                    className="cc-input cc-share-input"
                    aria-label={`${p.first_name} ${p.last_name}'s revenue share ($K)`}
                    value={k}
                    onChange={(v) => setDraft((d) => ({ ...d, [p.id]: Math.max(0, Math.round(Number(v) || 0)) }))}
                    min={0}
                    step={10}
                    prefix="$"
                    suffix="K"
                    hideControls
                    size="md"
                  />
                ) : (
                  <span className="cc-num">{money(p.revenue_share)}</span>
                )}
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function ShareTotals({ s, total, used }: { s: RevenueShareOut; total: number; used: number }) {
  return (
    <>
      <div className="cc-rec-week">
        <Figure label="Cap" value={money(s.cap)} />
        <Figure label="Paid" value={money(total)} />
        <Figure label="Room" value={money(s.cap - total)} tone={s.cap - total < 0 ? 'bad' : undefined} />
      </div>
      <div className="cc-bar cc-budget-bar" role="img" aria-label={`${Math.round(used * 100)}% of the cap paid`}>
        <span className="cc-bar-fill" style={{ width: `${used * 100}%`, background: total > s.cap ? '#fa5252' : 'var(--cc-accent)' }} />
      </div>
    </>
  )
}

/** The season's ledger, read when opened. */
function Ledger({ season }: { season: number }) {
  const [open, setOpen] = useState(false)
  const ledger = useLedger(season, open)
  return (
    <details className="cc-fold" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Ledger</summary>
      {open &&
        (!ledger.data ? (
          <Skeleton h={120} m="sm" />
        ) : (
          <ul className="cc-rec-kinds cc-ledger" aria-label="Ledger">
            {ledger.data.entries.map((e, i) => (
              <li key={i}>
                <span>
                  <span className="cc-dim">{shortDate(e.date)}</span> {e.note ?? kindName(e.kind)}
                </span>
                <span className="cc-num" style={{ color: e.amount < 0 ? '#fa5252' : 'var(--cc-good)' }}>
                  {money(e.amount)}
                </span>
              </li>
            ))}
            <li className="cc-ledger-total">
              <span>Total</span>
              <span className="cc-num">{money(ledger.data.total)}</span>
            </li>
          </ul>
        ))}
    </details>
  )
}
