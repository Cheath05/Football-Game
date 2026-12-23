import { Link } from '@tanstack/react-router'

import { type CoachOut, type HotSeat, heatColor, useCoach } from '../api/coach'
import type { League } from '../api/types'
import { bossOf, recordText } from '../lib/league'
import AdGoals from './AdGoals'

/** Home's coach card (M9): the hot seat while he coaches (the athletic director's expected wins
 * against the record) and his goals for the season with their progress, or that he is out of work
 * or retired. Links to the Coach page. */
export default function CoachCard() {
  const coach = useCoach().data
  if (!coach) return null
  return (
    <section className="cc-stat-section" aria-labelledby="home-coach" data-testid="home-coach">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="home-coach">
          {coach.status === 'employed' ? 'Hot seat' : 'Your career'}
        </h3>
        <Link to="/coach" className="cc-text-link">
          Coach
        </Link>
      </div>
      {coach.status === 'employed' && coach.hot_seat ? <HotSeatMeter heat={coach.hot_seat} league={coach.league} /> : <Status coach={coach} />}
      {coach.status === 'employed' && coach.goals && (
        <>
          <span className="cc-label">{coach.goals.season} goals from the {bossOf(coach.league)}</span>
          <AdGoals goals={coach.goals} league={coach.league} />
        </>
      )}
    </section>
  )
}

/** The hot seat as a meter: its word and value, and what the athletic director expects. */
export function HotSeatMeter({ heat, league }: { heat: HotSeat; league?: League }) {
  const boss = bossOf(league)
  const record = recordText(heat)
  const color = heatColor(heat.value)
  // The regular season played out: nothing left to be on pace for (the record is the regular season's).
  const done = heat.wins + heat.losses > 0 && heat.projected_wins === heat.wins + (heat.ties ?? 0) / 2
  return (
    <div style={{ display: 'grid', gap: 6 }}>
      <div className="cc-section-head">
        <span className="cc-budget-value" style={{ color }} data-testid="hot-seat-label">
          {heat.label}
        </span>
        <span className="cc-num">{heat.value}/100</span>
      </div>
      <div className="cc-bar cc-budget-bar" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={heat.value} aria-label={`Hot seat: ${heat.label}`}>
        <span className="cc-bar-fill" style={{ width: `${heat.value}%`, background: color }} />
      </div>
      <span className="cc-staff-sub">
        {done
          ? `${record} in the regular season; the ${boss} expected ${heat.expected_wins.toFixed(1)}`
          : `${record}, on pace for ${heat.projected_wins.toFixed(1)} wins; the ${boss} expects ${heat.expected_wins.toFixed(1)}`}
        {heat.goal ? ` (${heat.goal})` : ''}.{goalsNote(heat)}
        {heat.firing ? '' : ' He can’t fire you in this career.'}
      </span>
    </div>
  )
}

function Status({ coach }: { coach: CoachOut }) {
  const s = coach.summary
  return (
    <p className="cc-stat-empty">
      {coach.status === 'retired' ? 'Retired' : 'Out of work: looking for a job'} after {s.seasons} {s.seasons === 1 ? 'season' : 'seasons'}, {recordText(s)}. Reputation{' '}
      {Math.round(coach.reputation)}.
    </p>
  )
}

/** What the athletic director's goals do to the seat now: " His goals: 4 hotter." */
function goalsNote(heat: HotSeat): string {
  const value = Math.round((heat.goals_heat ?? 0) + (heat.last_goals_heat ?? 0))
  if (!value) return ''
  return ` His goals make it ${Math.abs(value)} ${value > 0 ? 'hotter' : 'cooler'}.`
}
