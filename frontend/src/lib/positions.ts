// The game's sixteen positions, as the backend has them (backend/src/cfbcoach/domain/positions.py),
// with what the pages call them. Rosters arrive grouped in this order.

export type Unit = 'offense' | 'defense' | 'special'

export interface PositionInfo {
  key: string
  label: string // "Quarterback"
  plural: string // "Quarterbacks": a roster group's heading
  unit: Unit
}

const position = (key: string, label: string, unit: Unit, plural = `${label}s`): PositionInfo => ({ key, label, plural, unit })

export const POSITIONS: readonly PositionInfo[] = [
  position('QB', 'Quarterback', 'offense'),
  position('RB', 'Running back', 'offense'),
  position('FB', 'Fullback', 'offense'),
  position('WR', 'Wide receiver', 'offense'),
  position('TE', 'Tight end', 'offense'),
  position('OT', 'Offensive tackle', 'offense'),
  position('OG', 'Offensive guard', 'offense'),
  position('C', 'Center', 'offense'),
  position('EDGE', 'Edge rusher', 'defense'),
  position('DT', 'Defensive tackle', 'defense'),
  position('LB', 'Linebacker', 'defense'),
  position('CB', 'Cornerback', 'defense'),
  position('S', 'Safety', 'defense', 'Safeties'),
  position('K', 'Kicker', 'special'),
  position('P', 'Punter', 'special'),
  position('LS', 'Long snapper', 'special'),
]

const BY_KEY = new Map(POSITIONS.map((p) => [p.key, p]))

/** A position's details; an unknown one is shown as it came, on offense. */
export function positionInfo(key: string): PositionInfo {
  return BY_KEY.get(key) ?? position(key, key, 'offense', key)
}

export const UNITS: readonly { value: Unit; label: string }[] = [
  { value: 'offense', label: 'Offense' },
  { value: 'defense', label: 'Defense' },
  { value: 'special', label: 'Special' },
]

/** The rating groups that matter most at each position: the player page shows them first. */
const KEY_GROUPS: Record<string, string[]> = {
  QB: ['passing', 'physical', 'mental'],
  RB: ['carrying', 'physical', 'receiving'],
  FB: ['blocking', 'carrying', 'physical'],
  WR: ['receiving', 'physical', 'carrying'],
  TE: ['receiving', 'blocking', 'physical'],
  OT: ['blocking', 'physical', 'mental'],
  OG: ['blocking', 'physical', 'mental'],
  C: ['blocking', 'physical', 'mental'],
  EDGE: ['defense', 'physical', 'mental'],
  DT: ['defense', 'physical', 'mental'],
  LB: ['defense', 'physical', 'mental'],
  CB: ['defense', 'physical', 'mental'],
  S: ['defense', 'physical', 'mental'],
  K: ['kicking', 'physical', 'mental'],
  P: ['kicking', 'physical', 'mental'],
  LS: ['blocking', 'physical', 'mental'],
}

/** Rating groups in the order a player at ``position`` should see them: his key groups, then the
 * rest in their usual order. */
export function groupsFor<G extends { group: string }>(position: string, groups: readonly G[]): G[] {
  const first = KEY_GROUPS[position] ?? []
  const rank = (g: G) => {
    const at = first.indexOf(g.group)
    return at === -1 ? first.length : at
  }
  return groups.map((g, i) => ({ g, i })).sort((a, b) => rank(a.g) - rank(b.g) || a.i - b.i).map(({ g }) => g)
}

/** Whether a rating group is one of the key ones for the position. */
export function isKeyGroup(position: string, group: string): boolean {
  return (KEY_GROUPS[position] ?? []).includes(group)
}
