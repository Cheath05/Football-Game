import { Skeleton, Title } from '@mantine/core'

import { type CoachOut, type CoachSeason, useCoach } from '../api/coach'
import AdGoals from '../components/AdGoals'
import { HotSeatMeter } from '../components/CoachCard'
import { Fired, Offers } from '../components/CoachSheets'
import QueryProblem from '../components/QueryProblem'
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
          <HotSeatMeter heat={c.hot_seat} />
        </section>
      )}
      {c.status === 'employed' && c.goals && (
        <section className="cc-stat-section" aria-labelledby="coach-goals">
          <h3 className="cc-stat-title" id="coach-goals">
            {c.goals.season} goals from the athletic director
          </h3>
          <AdGoals goals={c.goals} explain />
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
      <History coach={c} />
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
          <div className="cc-label" title="0-100: wins, titles, recruiting and development raise it">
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

const postseason = (s: CoachSeason): string => {
  const parts: string[] = []
  if (s.cfp_seed !== null) parts.push(`CFP #${s.cfp_seed}${s.cfp_result ? `, ${s.cfp_result}` : ''}`)
  else if (s.bowl) parts.push(`${s.bowl}${s.bowl_result ? `, ${s.bowl_result}` : ''}`)
  if (s.conference_champion) parts.unshift('Conference champions')
  return parts.join(' · ') || '-'
}

const outcome = { coached: '', fired: 'Fired', left: 'Left' } as const

/** Every season he has coached, newest first, and the career's totals. */
function History({ coach: c }: { coach: CoachOut }) {
  const s = c.summary
  return (
    <section className="cc-stat-section" aria-labelledby="coach-history">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="coach-history">
          Career
        </h3>
        <span className="cc-staff-sub" data-testid="coach-summary">
          {s.seasons} {s.seasons === 1 ? 'season' : 'seasons'} · {s.wins}-{s.losses} · {s.conference_titles} conference {s.conference_titles === 1 ? 'title' : 'titles'} · bowls{' '}
          {s.bowl_wins}-{s.bowls - s.bowl_wins} · {s.playoffs} playoffs · {s.national_titles} national {s.national_titles === 1 ? 'title' : 'titles'}
          {s.fired > 0 ? ` · fired ${s.fired}x` : ''}
        </span>
      </div>
      {c.history.length === 0 ? (
        <p className="cc-stat-empty">No seasons finished yet.</p>
      ) : (
        <div className="cc-table-scroll" tabIndex={0} role="region" aria-label="Seasons coached">
          <table className="cc-stat-table">
            <thead>
              <tr>
                <th>Season</th>
                <th>School</th>
                <th>Record</th>
                <th>Conf</th>
                <th title="The athletic director's expected wins">Exp</th>
                <th>AP</th>
                <th>Postseason</th>
                <th title="The athletic director's goals met">Goals</th>
                <th title="Reputation after the season">Rep</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {c.history.map((row) => (
                <tr key={`${row.season}-${row.team}`}>
                  <td>{row.season}</td>
                  <td>{row.school}</td>
                  <td>
                    {row.wins}-{row.losses}
                  </td>
                  <td>
                    {row.conf_wins}-{row.conf_losses}
                  </td>
                  <td>{row.expected_wins === null ? '-' : row.expected_wins.toFixed(1)}</td>
                  <td>{row.ap_rank ?? '-'}</td>
                  <td>{postseason(row)}</td>
                  <td title={row.goals?.map((g) => `${g.met ? '✓' : '✗'} ${g.text}`).join('\n') || undefined}>
                    {row.goals?.length ? `${row.goals.filter((g) => g.met).length}/${row.goals.length}` : '-'}
                  </td>
                  <td>{Math.round(row.reputation)}</td>
                  <td title={row.note ?? undefined}>{outcome[row.outcome]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
