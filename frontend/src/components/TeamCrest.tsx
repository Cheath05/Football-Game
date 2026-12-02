import { crestColors } from '../lib/teamColors'

/** A school's abbreviation on a disc in its colours, where its logo would be. Five letters
 * ("UMASS") still fit. */
export default function TeamCrest({ abbr, colors, size = 40 }: { abbr: string; colors: readonly [string, string]; size?: number }) {
  const { background, color, ring } = crestColors(colors)
  const letters = abbr.slice(0, 6)
  const scale = letters.length <= 2 ? 0.42 : letters.length === 3 ? 0.36 : letters.length === 4 ? 0.3 : 0.25
  return (
    <span
      className="cc-team-crest"
      style={{ width: size, height: size, fontSize: Math.round(size * scale), background, color, boxShadow: `inset 0 0 0 ${size >= 56 ? 3 : 2}px ${ring}` }}
      aria-hidden="true"
    >
      {letters}
    </span>
  )
}
