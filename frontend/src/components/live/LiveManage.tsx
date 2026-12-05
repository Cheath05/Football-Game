import { Text } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useDepthChart, useScheme } from '../../api/hooks'
import { SLIDERS, injuryTag } from '../../lib/management'
import { ratingColor } from '../../lib/players'
import PlanSlider from '../PlanSlider'

// The live viewer's management tabs (M6), for the user's own career game. The live server takes no
// game-plan changes yet (docs/LIVE.md has no `gameplan` message), so both are read-only here: the
// depth chart and the plan the team kicked off with. The Playbook page and the roster's depth chart
// change them before the next game.

/** Who starts where: each position's slots and the players in them, then the next man up. */
export function LiveDepth() {
  const chart = useDepthChart()
  if (chart.error) return <p className="cc-stat-empty">The depth chart can’t be shown.</p>
  if (!chart.data) return <p className="cc-stat-empty">Loading the depth chart…</p>
  return (
    <div className="cc-live-depth">
      <dl className="cc-live-depth-list">
        {chart.data.positions.map((pos) => {
          const starters = pos.players.filter((p) => p.slot)
          const next = pos.players.find((p) => !p.slot && !p.injury)
          return (
            <div key={pos.position} className="cc-live-depth-pos">
              <dt>{pos.position}</dt>
              <dd>
                {starters.map((p) => (
                  <span key={p.id} className="cc-live-depth-player">
                    <span className="cc-dim">{p.slot}</span> {p.first_name.charAt(0)}. {p.last_name}{' '}
                    <span className="cc-num" style={{ color: ratingColor(p.overall) }}>
                      {p.overall}
                    </span>
                    {p.out_of_position && <span className="cc-flag"> Out of position</span>}
                  </span>
                ))}
                {next && (
                  <span className="cc-live-depth-player cc-dim">
                    Next: {next.first_name.charAt(0)}. {next.last_name} {next.overall}
                  </span>
                )}
                {pos.players
                  .filter((p) => p.injury)
                  .map((p) => (
                    <span key={p.id} className="cc-live-depth-player cc-dim">
                      {p.first_name.charAt(0)}. {p.last_name} <span className="cc-injury">{injuryTag(p.injury_weeks, p.season_ending)}</span>
                    </span>
                  ))}
              </dd>
            </div>
          )
        })}
      </dl>
      <Text size="sm" c="dimmed">
        Set as it was at kickoff. Change it on the <Link to="/roster" search={{ view: 'depth' }} className="cc-text-link">roster’s depth chart</Link> before the next game.
      </Text>
    </div>
  )
}

/** The game plan the team is playing: the nine sliders and what each makes it do. */
export function LivePlan() {
  const scheme = useScheme()
  const s = scheme.data
  if (scheme.error) return <p className="cc-stat-empty">The game plan can’t be shown.</p>
  if (!s) return <p className="cc-stat-empty">Loading the game plan…</p>
  return (
    <div className="cc-live-plan">
      <div className="cc-manage-cols">
        {(['offense', 'defense'] as const).map((side) => (
          <div key={side} className="cc-sliders" role="group" aria-label={side === 'offense' ? 'Offense sliders' : 'Defense sliders'}>
            <div className="cc-label">{side === 'offense' ? 'Offense' : 'Defense'}</div>
            {SLIDERS.filter((sl) => sl.side === side).map((sl) => (
              <PlanSlider key={sl.key} slider={sl} value={s.plan[sl.key]} fallback={s.defaults?.[sl.key] ?? null} readOnly />
            ))}
          </div>
        ))}
      </div>
      <Text size="sm" c="dimmed">
        The plan can’t be changed during a game yet. Set it on the <Link to="/playbook" className="cc-text-link">Playbook</Link> page before the next one.
      </Text>
    </div>
  )
}
