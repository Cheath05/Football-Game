import { Skeleton, Title } from '@mantine/core'

import { type CoachOut, useCoach } from '../api/coach'
import AdGoals from '../components/AdGoals'
import { HotSeatMeter } from '../components/CoachCard'
import CoachHistory from '../components/CoachHistory'
import { Fired, Offers } from '../components/CoachSheets'
import QueryProblem from '../components/QueryProblem'
import { bossOf } from '../lib/league'
import { money } from '../lib/management'
import { usePageHeader } from '../lib/pageHeader'

// The user's coach (M9): his reputation, contract and hot seat; the job offers he has open; being
// out of work; and every season he has coached, with the career's totals.
export default function CoachPage() {
  usePageHeader('Coach')
  const coach = useCoach()
  if (coach.error) return <QueryProblem error={coach.error} onRetry={() => void coach.refetch()} />
  const c = coach.data
  if (!c) {
    return (
      <div className="cc-manage">
        <Skeleton h={40} w={160} />
        <Skeleton h={120} radius="lg" />
        <Skeleton h={300} radius="lg" />
      </div>
    )
  }
  return (
    <div className="cc-manage">
      <Title order={2}>{c.name}</Title>
      <Standing coach={c} />
      {c.status === 'employed' && c.hot_seat && (
        <section className="cc-stat-section" aria-labelledby="coach-heat">
          <h3 className="cc-stat-title" id="coach-heat">
            Hot seat
          </h3>
          <HotSeatMeter heat={c.hot_seat} league={c.league} />
        </section>
      )}
      {c.status === 'employed' && c.goals && (
        <section className="cc-stat-section" aria-labelledby="coach-goals">
          <h3 className="cc-stat-title" id="coach-goals">
            {c.goals.season} goals from the {bossOf(c.league)}
          </h3>
          <AdGoals goals={c.goals} explain league={c.league} />
        </section>
      )}
      {c.offers.length > 0 && (
        <section className="cc-stat-section" aria-labelledby="coach-offers">
          <h3 className="cc-stat-title" id="coach-offers">
            Job offers
          </h3>
          <Offers coach={c} />
        </section>
      )}
      {c.status === 'unemployed' && c.offers.length === 0 && (
        <section className="cc-stat-section" aria-labelledby="coach-out">
          <h3 className="cc-stat-title" id="coach-out">
            Out of work
          </h3>
          <Fired coach={c} />
        </section>
      )}
      <CoachHistory coach={c} />
    </div>
  )
}

/** Reputation, the job and the contract. */
function Standing({ coach: c }: { coach: CoachOut }) {
  const where = c.status === 'retired' ? 'Retired' : c.status === 'unemployed' ? 'Out of work' : (c.school ?? '-')
  return (
    <section className="cc-stat-section" aria-label="Reputation and contract">
      <div className="cc-budget">
        <div>
          <div className="cc-label" title="0-100: wins, titles and, in college, recruiting and development raise it. One number for both leagues.">
            Reputation
          </div>
          <div className="cc-budget-value" data-testid="coach-reputation">
            {Math.round(c.reputation)}
          </div>
        </div>
        <div>
          <div className="cc-label">{c.mode === 'coach' ? 'Coach career' : 'Classic'}</div>
          <div className="cc-budget-value" data-testid="coach-school">
            {where}
          </div>
        </div>
        <div>
          <div className="cc-label">Contract</div>
          <div className="cc-budget-value">{c.contract ? `${money(c.contract.salary)}` : '-'}</div>
          {c.contract && (
            <div className="cc-staff-sub">
              {c.contract.years} {c.contract.years === 1 ? 'year' : 'years'} left · buyout {money(c.contract.buyout)}
            </div>
          )}
        </div>
      </div>
      <div className="cc-bar cc-budget-bar" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(c.reputation)} aria-label="Reputation">
        <span className="cc-bar-fill" style={{ width: `${c.reputation}%`, background: 'var(--cc-accent)' }} />
      </div>
    </section>
  )
}
