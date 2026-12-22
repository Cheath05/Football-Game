import type { LiveState } from '../../api/types'
import { downAndDistance, periodLabel } from '../gameReport'

// What the scorebugs say about the coming snap (docs/LIVE.md, "Viewer"): the period, the down (or the
// kickoff or try it is), the NFL's overtime, and how many timeouts a team can have.

/** "Q3", "OT", "2OT". */
export function periodText(state: Pick<LiveState, 'period'>): string {
  return state.period <= 4 ? `Q${state.period}` : periodLabel(state.period)
}

/** "3rd & 7", or for a snap without a down "Kickoff" or "Try"; null when it's neither. */
export function snapText(state: Pick<LiveState, 'down' | 'distance' | 'yardline' | 'phase'>): string | null {
  const down = downAndDistance({ down: state.down, distance: state.distance, yardline: state.yardline })
  return down ?? (state.phase === 'kickoff' ? 'Kickoff' : state.phase === 'try' ? 'Try' : null)
}

/** The timeouts a team starts with: three a half; in the NFL's overtime, what the server says. */
export function timeoutSlots(state: Pick<LiveState, 'overtime'>): number[] {
  return Array.from({ length: state.overtime?.timeouts ?? 3 }, (_, i) => i)
}

/** Whether a logged play is the two-minute warning (which the viewer shows, not only logs). */
export function isTwoMinuteWarning(play: { kind: string; text: string }): boolean {
  return play.kind === 'timeout' && /^two-minute/i.test(play.text)
}
