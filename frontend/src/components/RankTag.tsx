// Adapted from footsim frontend/src/components/RankTag.tsx @124b08b
import { useRanks } from '../api/hooks'

/** "#12" before a team's name while it is in the AP top 25 (GET /api/ranks; nothing otherwise), for
 * names that aren't a TeamCell: a player's school, a search result. */
export default function RankTag({ team }: { team: string }) {
  const rank = useRanks().get(team)
  return rank ? <span className="cc-tc-rank">#{rank}</span> : null
}
