import { useRanks } from '../../api/hooks'
import type { LiveState, LiveTeam, Side } from '../../api/types'
import { periodText, snapText, timeoutSlots } from '../../lib/live/bug'
import { clockText } from '../../lib/live/clock'
import type { Clocks } from '../../lib/live/director'
import { markColor } from '../../lib/teamColors'
import TeamCrest from '../TeamCrest'

/** The scorebug: each team's crest, "#12" if it is in the AP top 25, abbreviation and score (the one with the ball marked in its
 * colour), its timeouts left as pips; the period, the game clock and (between snaps) the play
 * clock as the director runs them (docs/LIVE.md, "Clocks"); down and distance and the spot. */
export default function Scorebug({ home, away, state, clocks }: { home: LiveTeam; away: LiveTeam; state: LiveState; clocks?: Clocks }) {
  const game = clocks && clocks.game !== null ? clockText(clocks.game) : state.clock
  const play = clocks?.play ?? null
  const ranks = useRanks()
  const rankOf = (team: LiveTeam) => team.rank ?? ranks.get(team.key) ?? null
  const named = (team: LiveTeam) => `${rankOf(team) ? `#${rankOf(team)} ` : ''}${team.abbr}`
  const side = (s: Side, team: LiveTeam) => (
    <div className="cc-bug-team" data-side={s} data-ball={state.offense === s || undefined} style={{ ['--cc-team' as string]: markColor([team.color_primary, team.color_secondary]) }}>
      <TeamCrest abbr={team.abbr} colors={[team.color_primary, team.color_secondary]} size={30} />
      <span className="cc-bug-abbr">
        {rankOf(team) && <span className="cc-bug-rank">#{rankOf(team)}</span>}
        {team.abbr}
      </span>
      <span className="cc-bug-score">{state[s]}</span>
      <span className="cc-bug-pips" aria-label={`${state.timeouts[s]} timeouts left`}>
        {timeoutSlots(state).map((i) => (
          <span key={i} data-left={i < state.timeouts[s] || undefined} />
        ))}
      </span>
    </div>
  )
  const down = snapText(state)
  return (
    <section className="cc-bug" aria-label={`${named(away)} ${state.away}, ${named(home)} ${state.home}`}>
      {side('away', away)}
      <div className="cc-bug-mid">
        <span className="cc-bug-clock">
          {periodText(state)} <span data-testid="game-clock">{game ?? ''}</span>
          {play !== null && (
            <span className="cc-bug-play" data-low={play <= 10 || undefined} data-frozen={clocks?.frozen || undefined} aria-label={`Play clock ${Math.ceil(play - 1e-6)}`} data-testid="play-clock">
              {Math.max(0, Math.ceil(play - 1e-6))}
            </span>
          )}
        </span>
        <span className="cc-bug-down">{[down, state.ball_on].filter(Boolean).join(' · ')}</span>
        {state.overtime && <span className="cc-bug-ot">{state.overtime.note}</span>}
      </div>
      {side('home', home)}
    </section>
  )
}
