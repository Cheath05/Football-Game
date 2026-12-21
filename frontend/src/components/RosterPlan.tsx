import { Button, Skeleton, Text } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { usePortalAssistant, useRosterPlan, useSetPortalAssistant } from '../api/hooks'
import type { AssistantPlayer, KeepAdvice, PlanPosition, TargetAdvice } from '../api/types'
import { money } from '../lib/management'
import { shortDate } from '../lib/recruiting'
import QueryProblem from './QueryProblem'
import Toggle from './Toggle'

// The roster plan for next season (career/rosterplan.py) and the portal assistant
// (career/portal_assistant.py), on the Portal page. The recruiting assistant's needs come from
// the same plan.

const pct = (x: number) => `${Math.round(x * 100)}%`

function Name({ id, first, last }: { id: number; first: string; last: string }) {
  return (
    <Link to="/players/$id" params={{ id: String(id) }} className="cc-rec-name">
      {first} {last}
    </Link>
  )
}

/** Next season by position: who's back, who may leave, who's coming, and the needs. */
export function RosterPlan() {
  const plan = useRosterPlan()
  if (plan.error) return <QueryProblem error={plan.error} onRetry={() => void plan.refetch()} />
  const p = plan.data
  if (!p) return <Skeleton h={300} radius="lg" />
  const short = p.positions.filter((x) => x.need > 0 || x.from_portal > 0)
  return (
    <section className="cc-stat-section" aria-labelledby="portal-plan">
      <div className="cc-section-head cc-plan-top">
        <h3 className="cc-stat-title" id="portal-plan">
          Roster plan: {p.next_season}
        </h3>
        <Text size="sm" c="dimmed">
          {p.leaving} may leave · {p.need} places to fill
        </Text>
      </div>
      <div className="cc-rec-week">
        <div>
          <div className="cc-label">From high school</div>
          <div className="cc-budget-value">{p.from_high_school}</div>
        </div>
        <div>
          <div className="cc-label">From the portal</div>
          <div className="cc-budget-value">{p.from_portal}</div>
        </div>
        <div>
          <div className="cc-label">May leave</div>
          <div className="cc-budget-value">{p.leaving}</div>
        </div>
      </div>
      <Text size="sm" c="dimmed">
        {short.length
          ? `Needs: ${short.map((x) => `${x.position} ${x.need}${x.from_portal ? ` (${x.from_portal} from the portal)` : ''}`).join(' · ')}`
          : 'Every position is at its ideal depth.'}{' '}
        The recruiting assistant recruits toward the high-school places.
      </Text>
      <ul className="cc-plan" aria-label="Roster plan by position">
        {p.positions.map((x) => (
          <PlanRow key={x.position} x={x} />
        ))}
      </ul>
    </section>
  )
}

function PlanRow({ x }: { x: PlanPosition }) {
  const leaving = x.returning.filter((r) => !r.counted).length
  return (
    <li>
      <details className="cc-fold cc-plan-pos" data-short={x.need > 0 || x.from_portal > 0 || undefined}>
        <summary>
          <span className="cc-plan-key">{x.position}</span>
          <span className="cc-plan-counts">
            {x.counted} back{leaving > 0 && ` (${leaving} may leave)`} · {x.commits.length} {x.commits.length === 1 ? 'commit' : 'commits'} · ideal {x.ideal}
          </span>
          <span className="cc-plan-need">{x.need > 0 || x.from_portal > 0 ? `Need ${x.need}${x.from_portal ? `, ${x.from_portal} portal` : ''}` : 'Set'}</span>
        </summary>
        <ul className="cc-plan-players" aria-label={`${x.position} next season`}>
          {x.returning.map((r) => (
            <li key={r.id} data-leaving={!r.counted || undefined}>
              <Name id={r.id} first={r.first_name} last={r.last_name} />
              <span className="cc-staff-sub">
                {r.overall} OVR · {r.class_label} · {r.seasons_left} {r.seasons_left === 1 ? 'season' : 'seasons'} left
                {r.starter && ' · starter'}
                {r.leave > 0.05 && ` · ${pct(r.leave)} to leave (${r.reason})`}
              </span>
            </li>
          ))}
          {x.transfers.map((t) => (
            <li key={`t${t.id}`}>
              <Name id={t.id} first={t.first_name} last={t.last_name} />
              <span className="cc-staff-sub">{t.overall} OVR · transfer in{t.starter && ' · starter'}</span>
            </li>
          ))}
          {x.commits.map((c) => (
            <li key={`c${c.id}`}>
              <Link to="/recruiting/$id" params={{ id: String(c.id) }} className="cc-rec-name">
                {c.name}
              </Link>
              <span className="cc-staff-sub">
                {c.stars ? `${c.stars}-star` : 'Unrated'} · {c.signed ? 'signed' : 'committed'}
              </span>
            </li>
          ))}
          {x.returning.length + x.transfers.length + x.commits.length === 0 && <li className="cc-dim">Nobody yet.</li>}
        </ul>
        <p className="cc-plan-note">
          {x.starters} {x.starters === 1 ? 'starter' : 'starters'}
          {x.level !== null && `; FBS starters average ${x.level.toFixed(0)} OVR`}.{' '}
          {x.from_portal > 0 && `${x.from_portal} starting ${x.from_portal === 1 ? 'place' : 'places'} nobody back can fill: the portal. `}
          {x.from_high_school > 0 && `${x.from_high_school} from high school.`}
        </p>
      </details>
    </li>
  )
}

type Pick = { kind: 'retain' | 'offer'; id: number; name: string; worth: number; revenue_share: number; nil: number; role: string | null; about: string }

/** The portal assistant: on, it acts; off, it suggests with its reasons. */
export function PortalAssistant({ busy, onPick }: { busy: boolean; onPick: (p: Pick) => void }) {
  const advice = usePortalAssistant()
  const set = useSetPortalAssistant()
  if (advice.error) return <QueryProblem error={advice.error} onRetry={() => void advice.refetch()} />
  const a = advice.data
  if (!a) return <Skeleton h={120} radius="lg" />
  const doing = a.auto
  return (
    <section className="cc-stat-section" aria-label="Portal assistant">
      <Toggle
        checked={a.auto}
        onChange={(auto) => set.mutate(auto)}
        label="Portal assistant"
        description={
          a.auto
            ? 'Acts on the roster plan: retention offers as the window opens, offers to the entrants it wants at each round.'
            : 'Off: it suggests whom to keep, let go and chase, with its reasons. You make the offers.'
        }
      />
      {a.window === 'before' && (
        <>
          <Text size="sm" c="dimmed">
            Retention budget: {money(a.retention_used)} of {money(a.retention_budget)} {doing ? 'planned' : 'suggested'}.
          </Text>
          <AdviceList
            title={doing ? 'It will keep' : 'Keep'}
            label="Keep"
            rows={a.keep}
            empty="Nobody the plan needs is at risk."
            render={(k: KeepAdvice) => (
              <>
                <span className="cc-staff-sub">
                  {money(k.revenue_share + k.nil)}
                  {k.role && `, ${k.role}`} · worth {money(k.worth)} · {pct(k.chance)} to enter{k.offered && ' · offered'}
                </span>
              </>
            )}
            action={(k: KeepAdvice) =>
              doing || k.offered ? null : (
                <Button
                  variant="light"
                  disabled={busy}
                  aria-label={`Keep ${k.first_name} ${k.last_name}`}
                  onClick={() =>
                    onPick({ kind: 'retain', id: k.id, name: `${k.first_name} ${k.last_name}`, worth: k.worth, revenue_share: k.revenue_share, nil: k.nil, role: k.role, about: k.reason })
                  }
                >
                  Keep
                </Button>
              )
            }
          />
          <AdviceList title={doing ? 'It will let go' : 'Let go'} label="Let go" rows={a.let_go} empty="Nobody to let go." render={(p: AssistantPlayer) => <span className="cc-staff-sub">{pct(p.chance)} to enter</span>} />
        </>
      )}
      {a.window === 'open' && (
        <AdviceList
          title={doing ? 'It is chasing' : 'Chase'}
          label="Chase"
          rows={a.targets}
          empty="No entrant fits a place the plan fills from the portal."
          render={(t: TargetAdvice) => (
            <span className="cc-staff-sub">
              {money(t.revenue_share)} + {money(t.nil)} NIL, starter · decides {shortDate(t.decides)}
              {t.offered && ' · offered'}
            </span>
          )}
          action={(t: TargetAdvice) =>
            doing || t.offered ? null : (
              <Button
                variant="light"
                disabled={busy}
                aria-label={`Offer ${t.first_name} ${t.last_name}`}
                onClick={() =>
                  onPick({ kind: 'offer', id: t.id, name: `${t.first_name} ${t.last_name}`, worth: t.worth, revenue_share: t.revenue_share, nil: t.nil, role: t.role, about: t.reason })
                }
              >
                Offer
              </Button>
            )
          }
        />
      )}
      {a.window === 'deciding' && (
        <Text size="sm">
          The window has closed to new entrants. Those still undecided choose at each round: you can still make offers from Entrants (the assistant chases only while the window is open).
        </Text>
      )}
      {a.window === 'closed' && <Text size="sm">The window has closed: the plan shows who's coming and what's left for high school.</Text>}
    </section>
  )
}

function AdviceList<T extends { id: number; first_name: string; last_name: string; position: string; overall: number; reason: string }>({
  title,
  label,
  rows,
  empty,
  render,
  action,
}: {
  title: string
  label: string
  rows: T[]
  empty: string
  render: (row: T) => React.ReactNode
  action?: (row: T) => React.ReactNode
}) {
  return (
    <div>
      <h4 className="cc-plan-head">
        {title} ({rows.length})
      </h4>
      {rows.length === 0 ? (
        <p className="cc-stat-empty">{empty}</p>
      ) : (
        <ul className="cc-staff cc-rec-list" aria-label={label}>
          {rows.map((r) => (
            <li key={r.id} className="cc-staff-row">
              <div className="cc-staff-who">
                <Name id={r.id} first={r.first_name} last={r.last_name} />
                <span className="cc-staff-sub">
                  {r.position} · {r.overall} OVR
                </span>
                <span className="cc-staff-sub cc-plan-why">{r.reason}</span>
                {render(r)}
              </div>
              <div className="cc-staff-act">{action?.(r)}</div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
