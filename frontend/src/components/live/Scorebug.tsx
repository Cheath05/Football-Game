import type { LiveState, LiveTeam, Side } from '../../api/types'
import { downAndDistance, periodLabel } from '../../lib/gameReport'
import TeamCrest from '../TeamCrest'

/** The scorebug: each team's crest, abbreviation and score (the one with the ball marked in its
 * colour), its timeouts left as pips; the period and clock; down and distance and the spot. */
export default function Scorebug({ home, away, state }: { home: LiveTeam; away: LiveTeam; state: LiveState }) {
  const side = (s: Side, team: LiveTeam) => (
    <div className="cc-bug-team" data-side={s} data-ball={state.offense === s || undefined} style={{ ['--cc-team' as string]: team.color_primary }}>
      <TeamCrest abbr={team.abbr} colors={[team.color_primary, team.color_secondary]} size={30} />
      <span className="cc-bug-abbr">{team.abbr}</span>
      <span className="cc-bug-score">{state[s]}</span>
      <span className="cc-bug-pips" aria-label={`${state.timeouts[s]} timeouts left`}>
        {[0, 1, 2].map((i) => (
          <span key={i} data-left={i < state.timeouts[s] || undefined} />
        ))}
      </span>
    </div>
  )
  const down = downAndDistance({ down: state.down, distance: state.distance, yardline: state.yardline } as Parameters<typeof downAndDistance>[0])
  return (
    <section className="cc-bug" aria-label={`${away.abbr} ${state.away}, ${home.abbr} ${state.home}`}>
      {side('away', away)}
      <div className="cc-bug-mid">
        <span className="cc-bug-clock">
          {state.period <= 4 ? `Q${state.period}` : periodLabel(state.period)} {state.clock ?? ''}
        </span>
        <span className="cc-bug-down">{[down, state.ball_on].filter(Boolean).join(' · ')}</span>
      </div>
      {side('home', home)}
    </section>
  )
}
