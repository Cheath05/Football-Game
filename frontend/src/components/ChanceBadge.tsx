// Adapted from footsim frontend/src/pages/RecruitingPage.tsx (its FIT labels) @124b08b
import type { Chance } from '../api/types'
import { CHANCE, chanceWhy } from '../lib/chances'

/** Your chances with a prospect: a coloured tag (Good fit, Reach, Long shot, Out of reach). */
export default function ChanceBadge({ chance }: { chance: Chance | null }) {
  if (!chance) return null
  const c = CHANCE[chance.label]
  return (
    <span className="cc-chance" data-chance={chance.label} title={`${c.about} ${chanceWhy(chance)}.`}>
      {c.label}
    </span>
  )
}
