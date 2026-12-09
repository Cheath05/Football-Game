import type { Potential } from '../api/types'

// A player's potential (his projected peak overall), as the user's staff see it: for his own players
// an estimate with a small ± and the development trait; for anyone else's a scouted range.

const TRAITS: Record<string, string> = { normal: 'Normal', impact: 'Impact', star: 'Star', elite: 'Elite' }

/** "Star", or null for anyone else's player. */
export const traitWord = (p: Potential | null | undefined): string | null => (p?.trait ? (TRAITS[p.trait] ?? p.trait) : null)

/** The short figure: "84" for his own, "78-86" for another team's. */
export const potentialFigure = (p: Potential): string => (p.own ? String(p.value) : `${p.low}-${p.high}`)

/** For a screen reader or a tooltip: "potential 84 (82 to 86), star development". */
export function potentialText(p: Potential): string {
  const trait = traitWord(p)
  return p.own
    ? `potential ${p.value} (${p.low} to ${p.high})${trait ? `, ${trait.toLowerCase()} development` : ''}`
    : `potential ${p.low} to ${p.high} (scouted)`
}

/** Room to grow: the estimate (or the range's middle) over his overall. */
export const room = (p: Potential, overall: number): number => Math.max(0, p.value - overall)

/** For sorting: the estimate, or the range's middle; -1 without one. */
export const potentialKey = (p: Potential | null | undefined): number => p?.value ?? -1

/** "Fr · 4 left": his class and the seasons of eligibility he has (5-in-5), counting this one. */
export function classLine(label: string | undefined, left: number | undefined): string | null {
  if (!label) return null
  return left === undefined ? label : `${label} · ${left} left`
}
