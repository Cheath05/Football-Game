import { Link } from '@tanstack/react-router'
import type { ReactNode } from 'react'

import type { HonourPlayer, TeamBrief } from '../api/types'
import { briefColors } from '../lib/games'
import { placeName } from '../lib/nfl'
import TeamCrest from './TeamCrest'

/** A player (or coach) on an honours list: the rank or slot, his team's crest, his name with his
 * position and school under it, what he did, and a figure at the end (points, a value, a grade).
 * A player's row opens his page. */
export default function HonourRow({ lead, player, name, team, line, figure, figureLabel, tags, mine }: {
  lead?: ReactNode // a rank, a slot, a pick
  player?: HonourPlayer | null
  name?: string // a coach's, or anyone without a page
  team: TeamBrief | null
  line?: string | null
  figure?: ReactNode
  figureLabel?: string
  tags?: ReactNode
  mine?: boolean // the user's school
}) {
  const who = player?.name ?? name ?? '–'
  const sub = [player?.position, team && placeName(team)].filter(Boolean).join(' · ')
  const body = (
    <>
      {lead !== undefined && <span className="cc-honour-lead">{lead}</span>}
      {team ? <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={30} /> : <span className="cc-honour-nocrest" />}
      <span className="cc-honour-who">
        <span className="cc-honour-name">
          {who}
          {tags}
        </span>
        <span className="cc-honour-sub">{sub}</span>
        {line && <span className="cc-honour-line">{line}</span>}
      </span>
      {figure !== undefined && (
        <span className="cc-honour-figure">
          <span className="cc-num">{figure}</span>
          {figureLabel && <span className="cc-figure-label">{figureLabel}</span>}
        </span>
      )}
    </>
  )
  const label = [lead !== undefined ? String(lead) : null, who, sub, line, figure !== undefined ? `${figure}${figureLabel ? ` ${figureLabel}` : ''}` : null]
    .filter(Boolean)
    .join(', ')
  return player ? (
    <Link to="/players/$id" params={{ id: String(player.id) }} className="cc-honour" data-lead={lead !== undefined || undefined} data-mine={mine || undefined} aria-label={label}>
      {body}
    </Link>
  ) : (
    <div className="cc-honour" data-lead={lead !== undefined || undefined} data-mine={mine || undefined} aria-label={label}>
      {body}
    </div>
  )
}
