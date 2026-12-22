import { Link } from '@tanstack/react-router'

import { useRanks } from '../api/hooks'
import type { TeamBrief } from '../api/types'
import { briefColors } from '../lib/games'
import { placeName } from '../lib/nfl'
import TeamCrest from './TeamCrest'

/** A team in a table or list: its crest, "#12" when it is in the AP top 25, and its school, linking
 * to its page. ``rank`` is the one the page's data gives (a past week's poll: null when it wasn't
 * ranked then); without one, the current top 25's. ``rank={null}`` shows none (a poll's own rows,
 * which have their rank in a column of their own). */
export default function TeamCell({ team, rank, link = true }: { team: TeamBrief; rank?: number | null; link?: boolean }) {
  const current = useRanks().get(team.key)
  const shown = rank === undefined ? current : rank
  const body = (
    <>
      <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={26} />
      <span className="cc-tc-name">
        {shown ? <span className="cc-tc-rank">#{shown}</span> : null}
        {placeName(team)}
      </span>
    </>
  )
  if (!link) return <span className="cc-tc">{body}</span>
  return (
    <Link to="/teams/$key" params={{ key: team.key }} className="cc-tc" data-link>
      {body}
    </Link>
  )
}
