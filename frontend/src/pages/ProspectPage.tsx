import { Alert, Button, Skeleton, Text, Title } from '@mantine/core'
import { useParams } from '@tanstack/react-router'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useProspect, useRecruiting, useRecruitMove, type RecruitMove } from '../api/hooks'
import type { ProspectOut, RecruitingOut } from '../api/types'
import ChanceBadge from '../components/ChanceBadge'
import CompareLink from '../components/CompareLink'
import PageBack from '../components/PageBack'
import QueryProblem from '../components/QueryProblem'
import { InterestBar, Stars, Stepper, VisitPicker } from '../components/RecruitBits'
import TeamCell from '../components/TeamCell'
import { CHANCE, chanceWhy } from '../lib/chances'
import { recruitRef } from '../lib/compare'
import { usePageHeader } from '../lib/pageHeader'
import { FACTORS, STATUS, composite, factorName, hometown, range, ranks, shortDate, size } from '../lib/recruiting'

const EVENTS: Record<string, string> = { commit: 'Committed', flip: 'Flipped', decommit: 'Decommitted', sign: 'Signed' }

// A prospect (M7): who he is and his ranks; what the user's staff has scouted; what matters to him
// and how the user's program scores on each of the ten factors; the schools he's keenest on; and the
// user's work on him: the board, the week's contact, an offer, a visit and scouting.
export default function ProspectPage() {
  const { id } = useParams({ from: '/recruiting/$id' })
  const prospect = useProspect(Number(id))
  const overview = useRecruiting()
  const move = useRecruitMove()
  const [hosting, setHosting] = useState(false)
  usePageHeader(prospect.data?.name ?? 'Prospect', '/recruiting')

  if (prospect.error) return <QueryProblem error={prospect.error} onRetry={() => void prospect.refetch()} />
  const p = prospect.data
  const r = overview.data
  if (!p || !r) {
    return (
      <div className="cc-manage">
        <Skeleton h={40} w={220} />
        <Skeleton h={160} radius="lg" />
        <Skeleton h={300} radius="lg" />
      </div>
    )
  }
  const act = (m: RecruitMove) => move.mutate(m)
  return (
    <div className="cc-manage">
      <div>
        <PageBack parent="/recruiting" />
      </div>
      <header className="cc-rec-head">
        <Title order={2}>{p.name}</Title>
        <Text size="sm">
          <Stars stars={p.stars} /> {p.position} · {composite(p.rating)} · {ranks(p)}
        </Text>
        <Text size="sm" c="dimmed">
          {hometown(p)} · {size(p)} · Class of {p.class_year}
        </Text>
        <Text size="sm" fw={700} className="cc-rec-head-status" data-status={p.status}>
          {p.team ? `${STATUS[p.status]}: ${p.team.school}` : STATUS[p.status]}
        </Text>
        <div>
          <CompareLink person={recruitRef(p.id)} name={p.name} />
        </div>
      </header>
      {move.error && (
        <Alert color="red" variant="light" role="alert" withCloseButton onClose={() => move.reset()} closeButtonLabel="Dismiss">
          {errorText(move.error)}
        </Alert>
      )}
      <div className="cc-manage-cols">
        <Work p={p} r={r} onMove={act} busy={move.isPending} onHost={() => setHosting(true)} />
        <Scouting p={p} />
      </div>
      <div className="cc-manage-cols">
        {(p.matters.length > 0 || p.factors) && <Matters p={p} />}
        <Schools p={p} />
      </div>
      <Timeline p={p} />
      {hosting && (
        <VisitPicker
          name={p.name}
          overview={r}
          opened
          busy={move.isPending}
          onClose={() => setHosting(false)}
          onPick={(kind, gameId) => {
            act({ move: 'visit', recruit_id: p.id, kind, game_id: gameId })
            setHosting(false)
          }}
        />
      )}
    </div>
  )
}

/** The user's work on him: the board, interest, the week's contact, the offer, a visit, scouting. */
function Work({ p, r, onMove, busy, onHost }: { p: ProspectOut; r: RecruitingOut; onMove: (m: RecruitMove) => void; busy: boolean; onHost: () => void }) {
  const open = (p.status === 'open' || p.status === 'committed') && r.period !== 'closed'
  const plan = p.plan
  const locked = !open || r.auto || busy
  const setPlan = (change: Partial<NonNullable<ProspectOut['plan']>>) => plan && onMove({ move: 'plan', recruit_id: p.id, ...plan, ...change })
  const visit = p.visits.find((v) => v.status === 'scheduled')
  return (
    <section className="cc-stat-section" aria-labelledby="pros-work">
      <h3 className="cc-stat-title" id="pros-work">
        Your recruitment
      </h3>
      <div className="cc-rec-card">
        {p.chance && (
          <div className="cc-rec-line cc-chance-line">
            <span className="cc-label">Your chances</span>
            <ChanceBadge chance={p.chance} />
            <span className="cc-staff-sub">
              {CHANCE[p.chance.label].about} {chanceWhy(p.chance)}.
            </span>
          </div>
        )}
        {p.interest !== null && (
          <div className="cc-rec-line">
            <span className="cc-label">Interest in you</span>
            <InterestBar interest={p.interest} />
          </div>
        )}
        {p.appeal !== null && (
          <Text size="sm" c="dimmed">
            Your appeal to him: {Math.round(p.appeal * 100)}%{p.fit !== null && ` · scheme fit ${p.fit}`}
          </Text>
        )}
        {visit && (
          <Text size="sm">
            {visit.kind === 'official' ? 'Official' : 'Unofficial'} visit to {visit.team.school}: {shortDate(visit.date)}
          </Text>
        )}
        {p.on_board && plan && (
          <div className="cc-rec-plan">
            <Stepper label="Calls" value={plan.calls} max={r.contact.max_calls} disabled={locked} onChange={(calls) => setPlan({ calls })} />
            <Stepper label="Texts" value={plan.texts} max={r.contact.max_texts} disabled={locked} onChange={(texts) => setPlan({ texts })} />
            <button type="button" className="cc-rec-chip" aria-pressed={plan.coach_visit} disabled={locked} onClick={() => setPlan({ coach_visit: !plan.coach_visit })}>
              In-home visit
            </button>
          </div>
        )}
        <div className="cc-rec-actions">
          {p.on_board ? (
            <Button variant="default" disabled={busy || r.auto} onClick={() => onMove({ move: 'board', recruit_id: p.id, on: false })}>
              Take off board
            </Button>
          ) : (
            <Button disabled={!open || busy || r.auto} onClick={() => onMove({ move: 'board', recruit_id: p.id, on: true })}>
              Add to board
            </Button>
          )}
          {p.offered ? (
            <Button variant="default" disabled={locked} onClick={() => onMove({ move: 'pull', recruit_id: p.id })}>
              Pull offer
            </Button>
          ) : (
            <Button disabled={locked || r.offers.open >= r.offers.max} onClick={() => onMove({ move: 'offer', recruit_id: p.id })}>
              Offer
            </Button>
          )}
          <Button variant="light" disabled={locked || !!visit} onClick={onHost}>
            Visit
          </Button>
          <Button variant="light" disabled={!open || busy || r.scouting.left < r.scouting.cost || p.scouted.knowledge >= 1} onClick={() => onMove({ move: 'scout', recruit_id: p.id })}>
            Scout ({r.scouting.cost} of {r.scouting.left})
          </Button>
        </div>
      </div>
    </section>
  )
}

/** What the staff has scouted: ranges that narrow as knowledge grows. */
function Scouting({ p }: { p: ProspectOut }) {
  const s = p.scouted
  return (
    <section className="cc-stat-section" aria-labelledby="pros-scout">
      <h3 className="cc-stat-title" id="pros-scout">
        Scouting
      </h3>
      <div className="cc-rec-card">
        <div className="cc-rec-line">
          <span className="cc-label">Known</span>
          <span className="cc-rec-interest" role="img" aria-label={`Scouted ${Math.round(s.knowledge * 100)}%`}>
            <span className="cc-bar cc-rec-interest-bar">
              <span className="cc-bar-fill" style={{ width: `${s.knowledge * 100}%`, background: 'var(--cc-accent)' }} />
            </span>
            <span className="cc-num cc-rec-interest-num">{Math.round(s.knowledge * 100)}%</span>
          </span>
        </div>
        <div className="cc-rec-week">
          <div>
            <div className="cc-label">Overall</div>
            <div className="cc-budget-value">{range(s.overall)}</div>
          </div>
          <div>
            <div className="cc-label">Potential</div>
            <div className="cc-budget-value">{range(s.potential)}</div>
          </div>
          <div>
            <div className="cc-label">Development</div>
            <div className="cc-budget-value">{s.dev_trait ?? '?'}</div>
          </div>
        </div>
      </div>
    </section>
  )
}

/** What matters to him, and how the user's program scores on all ten factors. */
function Matters({ p }: { p: ProspectOut }) {
  const keys = [...p.matters, ...Object.keys(FACTORS).filter((k) => !p.matters.includes(k))]
  return (
    <section className="cc-stat-section" aria-labelledby="pros-matters">
      <h3 className="cc-stat-title" id="pros-matters">
        What matters to him
      </h3>
      <ul className="cc-rec-factors" aria-label="Factors">
        {keys.map((k) => {
          const value = p.factors?.[k]
          const key = p.matters.includes(k)
          return (
            <li key={k} data-key={key || undefined}>
              <span className="cc-rec-factor-name">
                {factorName(k)}
                {key && <span className="cc-accent"> ★</span>}
              </span>
              {value === undefined ? (
                <span className="cc-dim">–</span>
              ) : (
                <span className="cc-rec-interest" role="img" aria-label={`${factorName(k)}: you score ${Math.round(value * 100)}`}>
                  <span className="cc-bar cc-rec-interest-bar">
                    <span className="cc-bar-fill" style={{ width: `${value * 100}%`, background: key ? 'var(--cc-accent)' : '#5c7080' }} />
                  </span>
                  <span className="cc-num cc-rec-interest-num">{Math.round(value * 100)}</span>
                </span>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

/** The schools he's keenest on, and every offer. */
function Schools({ p }: { p: ProspectOut }) {
  return (
    <section className="cc-stat-section" aria-labelledby="pros-schools">
      <h3 className="cc-stat-title" id="pros-schools">
        Top schools
      </h3>
      {p.top_schools.length === 0 ? (
        <p className="cc-stat-empty">No program is recruiting him yet.</p>
      ) : (
        <ul className="cc-staff cc-rec-list" aria-label="Top schools">
          {p.top_schools.map((s) => (
            <li key={s.team.key} className="cc-staff-row">
              <div className="cc-staff-who">
                <TeamCell team={s.team} />
                <span className="cc-staff-sub">{s.offered ? 'Offered' : 'No offer'}</span>
              </div>
              <div className="cc-staff-act">
                <InterestBar interest={s.interest} label={`${s.team.school} interest`} />
              </div>
            </li>
          ))}
        </ul>
      )}
      <Text size="sm" c="dimmed">
        {p.offers.length === 0
          ? 'No offers.'
          : `${p.offers.filter((o) => o.status === 'open').length} open offers: ${p.offers
              .filter((o) => o.status === 'open')
              .map((o) => o.team.school)
              .join(', ')}`}
      </Text>
    </section>
  )
}

function Timeline({ p }: { p: ProspectOut }) {
  if (p.timeline.length === 0) return null
  return (
    <section className="cc-stat-section" aria-labelledby="pros-timeline">
      <h3 className="cc-stat-title" id="pros-timeline">
        Timeline
      </h3>
      <ul className="cc-rec-timeline">
        {p.timeline.map((e, i) => (
          <li key={i}>
            <span className="cc-dim">{shortDate(e.date)}</span> {EVENTS[e.kind] ?? e.kind}
            {e.team && ` · ${e.team.school}`}
          </li>
        ))}
      </ul>
    </section>
  )
}
