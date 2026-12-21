import type { Tier, WorldInfo } from '../api/types'

// How the pages show a player and the world: ratings in colour, sizes in feet and pounds, classes
// and where the ratings came from.

/** A 0–99 rating's colour, from elite (cyan) down to poor (red): bright enough to read on the dark
 * surfaces, and none of them the amber accent. */
export function ratingColor(value: number): string {
  if (value >= 90) return '#22d3ee'
  if (value >= 80) return '#4ade80'
  if (value >= 70) return '#a3e635'
  if (value >= 60) return '#facc15'
  if (value >= 50) return '#fb923c'
  return '#f87171'
}

/** 75 → 6'3" */
export function height(inches: number): string {
  return `${Math.floor(inches / 12)}'${inches % 12}"`
}

/** 215 → 215 lb */
export function weight(pounds: number): string {
  return `${pounds} lb`
}

/** "Tiger, GA", or as much of it as is known. */
export function hometown(town: string | null, state: string | null): string | null {
  return [town, state].filter(Boolean).join(', ') || null
}

const CLASS_NAMES: Record<string, string> = { Fr: 'Freshman', So: 'Sophomore', Jr: 'Junior', Sr: 'Senior', '5th': 'Fifth year' }

/** "Jr" → "Junior" */
export function className(label: string): string {
  return CLASS_NAMES[label] ?? label
}

/** A number the American way: 14,212. */
export function count(n: number): string {
  return n.toLocaleString('en-US')
}

/** Where the world's ratings came from, in words: "EA SPORTS College Football 27 · launch ratings".
 * The build names its source and roster in its own terms ("ea", "1-base"); anything else is shown
 * as it came. */
export function ratingsSource(world: Pick<WorldInfo, 'source' | 'iteration'>): string | null {
  const { source, iteration } = world
  if (!source) return null
  const generated = /gen/i.test(source)
  const from = generated ? 'Generated ratings' : /^ea|ea[\s_-]/i.test(source) ? 'EA SPORTS College Football 27' : source
  let which: string | null = null
  if (iteration && !generated) {
    const week = /week-?(\d+)/i.exec(iteration)
    which = /^1-base$|^base$|launch/i.test(iteration) ? 'launch ratings' : week ? `week ${week[1]} ratings` : iteration
  }
  return [from, which].filter(Boolean).join(' · ')
}

const TIERS: Record<Tier, string> = { P4: 'Power Four', G6: 'Group of Six', IND: 'FBS independents', FCS: 'FCS', NFL: 'NFL' }

/** A conference's tier in words: "P4" → "Power Four". */
export function tierName(tier: string): string {
  return TIERS[tier as Tier] ?? tier
}
