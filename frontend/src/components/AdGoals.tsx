import type { AdGoal, AdGoals as Goals, GoalStatus } from '../api/coach'
import type { Tone } from '../lib/gameReport'
import type { League } from '../api/types'
import { bossOf } from '../lib/league'
import Tag from './game/Tag'

const STATUS: Record<GoalStatus, { label: string; tone: Tone }> = {
  met: { label: 'Met', tone: 'good' },
  missed: { label: 'Missed', tone: 'bad' },
  on_track: { label: 'On track', tone: 'score' },
  behind: { label: 'Behind', tone: 'bad' },
  open: { label: 'To play', tone: 'plain' },
  not_started: { label: 'Not started', tone: 'plain' },
  in_progress: { label: 'In progress', tone: 'plain' },
}

/** The athletic director's goals for the season: each with its status and progress ("6 of 8 wins").
 * On Home (compact) and the Coach page, which also says plainly what they do to the job. */
export default function AdGoals({ goals, explain = false, league }: { goals: Goals; explain?: boolean; league?: League }) {
  const boss = bossOf(league)
  if (goals.starts_next_season) {
    return <p className="cc-stat-empty">Your {boss} sets his goals for {goals.school} when your first season there begins.</p>
  }
  if (goals.goals.length === 0) return <p className="cc-stat-empty">No goals set for this season.</p>
  const e = goals.effects
  const heat = Math.round(goals.heat)
  return (
    <div className="cc-goals">
      <ul className="cc-goal-list" aria-label={`The ${boss}’s goals for ${goals.season}`}>
        {goals.goals.map((g) => (
          <GoalRow key={g.kind + g.text} goal={g} />
        ))}
      </ul>
      {explain && (
        <div className="cc-staff-sub cc-goal-explain">
          <p>
            The {boss} judges your season on these. Each goal met cools your hot seat by {e.heat_per_met} and each one missed heats it by {e.heat_per_missed} (no more than{' '}
            {e.heat_cap} either way); during the season a goal still in play counts half. At the season’s end each goal met adds {e.reputation_per_met} to your reputation and each one missed
            takes {e.reputation_per_missed} away. Last season’s goals here still count a little the next year.
          </p>
          <p>
            Right now they {heat === 0 ? 'leave your seat as it is' : heat > 0 ? `make your seat ${heat} hotter` : `make your seat ${-heat} cooler`}
            {goals.last ? `; last season you met ${goals.last.met} of ${goals.last.total} (${goals.last.heat > 0 ? `+${goals.last.heat}` : goals.last.heat} heat)` : ''}.
          </p>
        </div>
      )}
    </div>
  )
}

function GoalRow({ goal }: { goal: AdGoal }) {
  const s = STATUS[goal.status]
  return (
    <li className="cc-goal" data-status={goal.status}>
      <span className="cc-goal-text">
        <span className="cc-goal-name">{goal.text}</span>
        <span className="cc-goal-progress">{goal.progress}</span>
      </span>
      <Tag tone={s.tone}>{s.label}</Tag>
    </li>
  )
}
