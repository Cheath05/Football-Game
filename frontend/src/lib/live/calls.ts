import type { DefenseIntent, OffenseIntent } from '../../api/liveDiagrams'
import type { LiveDecision } from '../../api/types'
import { ordinal } from '../gameReport'

// The play-call sheet's words: its simple intents, its title, and why the OC likes a play.

export const OFFENSE_INTENTS: { key: OffenseIntent; label: string }[] = [
  { key: 'run_inside', label: 'Run inside' },
  { key: 'run_outside', label: 'Run outside' },
  { key: 'short_pass', label: 'Short pass' },
  { key: 'medium_pass', label: 'Medium pass' },
  { key: 'deep', label: 'Deep shot' },
  { key: 'screen', label: 'Screen' },
  { key: 'play_action', label: 'Play-action' },
]
export const DEFENSE_INTENTS: { key: DefenseIntent; label: string }[] = [
  { key: 'run', label: 'Stop the run' },
  { key: 'balanced', label: 'Balanced' },
  { key: 'pass', label: 'Stop the pass' },
  { key: 'blitz', label: 'Blitz' },
]

export function sheetTitle(d: LiveDecision): string {
  if (d.need.includes('kickoff')) return 'Kickoff'
  if (d.need.includes('try')) return 'The try'
  const goal = d.distance !== null && d.distance !== undefined && d.yardline !== undefined && d.distance >= 100 - d.yardline
  const situation = d.down ? `${ordinal(d.down)} & ${goal ? 'Goal' : d.distance}` : null
  const side = d.need.includes('offense') || d.need.includes('fourth') ? 'Your offense' : 'Your defense'
  return [side, situation, d.ball_on].filter(Boolean).join(' · ')
}

/** Why the OC likes a play now, in a few words. */
export function reasonFor(d: LiveDecision, intent: OffenseIntent | undefined, good: string[]): string {
  const dist = d.distance ?? 10
  const down = d.down ?? 1
  const red = (d.yardline ?? 0) >= 80
  const run = intent === 'run_inside' || intent === 'run_outside'
  let why: string
  if (dist <= 2) why = run ? 'Short yardage: lean on them' : 'Short yardage: a quick, safe throw'
  else if (down >= 3 && dist >= 7) why = intent === 'deep' || intent === 'medium_pass' ? `Needs ${dist}: gets past the sticks` : run || intent === 'screen' ? 'They expect a pass' : 'Ball out fast against the rush'
  else if (red) why = run ? 'Red zone: hard to stop inside' : 'Red zone: little room, quick windows'
  else if (down === 1) why = run ? '1st down: stay on schedule' : intent === 'play_action' ? 'Off the run look on 1st down' : '1st down: take a free shot'
  else why = run ? 'Keeps them honest' : 'Moves the chains'
  return good.length ? `${why}; good against ${good[0]}` : why
}

