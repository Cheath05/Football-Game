import { Link } from '@tanstack/react-router'

import type { TeamBrief } from '../api/types'
import { briefColors } from '../lib/games'
import TeamCrest from './TeamCrest'

/** A team in a table or list: its crest, its rank when it has one, and its school, linking to its
 * page. */
export default function TeamCell({ team, rank, link = true }: { team: TeamBrief; rank?: number | null; link?: boolean }) {
  const body = (
    <>
      <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={26} />
      <span className="cc-tc-name">
        {rank ? <span className="cc-tc-rank">{rank}</span> : null}
        {team.school}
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
