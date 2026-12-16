// Adapted from footsim frontend/src/pages/RecruitingPage.tsx (its FIT labels) @124b08b
import type { Chance, ChanceLabel } from '../api/types'

/** What each label means: the words every prospect's chance shows on hover and on his page. */
export const CHANCE: Record<ChanceLabel, { label: string; about: string }> = {
  good: { label: 'Good fit', about: 'Your program is what he hopes for: you can land him.' },
  reach: { label: 'Reach', about: 'He hopes for a bit more, but attention, an offer and a good visit can win him.' },
  long_shot: { label: 'Long shot', about: 'He hopes for a bigger program, or one nearer home: only likely if nobody better wants him.' },
  out_of_reach: { label: 'Out of reach', about: 'He expects one of the biggest programs. Prestige grows with winning, titles and the playoff.' },
}

/** "Prestige 62 · he hopes for 80 · 340 miles · you're #2": why the label is what it is. */
export function chanceWhy(c: Chance): string {
  const parts = [`Your prestige ${c.prestige}, he hopes for about ${c.expects}`, `${c.miles.toLocaleString()} miles from home`]
  if (c.standing !== null) parts.push(c.standing === 1 ? 'you lead for him' : `you're #${c.standing} with him`)
  return parts.join(' · ')
}
