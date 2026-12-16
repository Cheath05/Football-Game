// Adapted from footsim frontend/src/pages/ClubPage.tsx (a club's recent transfers) @124b08b
import { Button } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { useTeamMoves, type Move, type MoveKind } from '../api/manage'
import { shortDate } from '../lib/games'
import { Stars } from './RecruitBits'

const SHOWN = 8 // moves before "Show all"
const KIND: Record<MoveKind, string> = {
  transfer_in: 'In',
  transfer_out: 'Out',
  signed: 'Signed',
  declared: 'Draft',
  coach: 'Staff',
}

/** A team's recent moves in a career: portal transfers in and out, signed recruits (with their
 * stars), early draft declarations and coaching changes, newest first. */
export default function RecentMoves({ teamKey }: { teamKey: string }) {
  const moves = useTeamMoves(teamKey)
  const [all, setAll] = useState(false)
  if (!moves.data) return null
  const list = moves.data.moves
  const shown = all ? list : list.slice(0, SHOWN)
  return (
    <section className="cc-stat-section" aria-labelledby="team-moves">
      <h3 className="cc-stat-title" id="team-moves">
        Recent moves
      </h3>
      {list.length === 0 ? (
        <p className="cc-stat-empty">None yet: transfers, signings, draft declarations and coaching changes show here as they happen.</p>
      ) : (
        <ul className="cc-news cc-moves" aria-label="Recent moves">
          {shown.map((m, i) => (
            <li key={i} className="cc-news-item cc-trans" data-kind={m.kind}>
              <span className="cc-news-date">
                <span className="cc-move-kind">{KIND[m.kind]}</span> {shortDate(m.date)}
              </span>
              <span className="cc-news-headline">
                <Who move={m} />
              </span>
              <span className="cc-news-body">
                {m.text}
                {m.team && (
                  <>
                    {m.kind === 'transfer_in' ? ' from ' : m.kind === 'coach' ? ' by ' : ' to '}
                    <Link to="/teams/$key" params={{ key: m.team.key }} className="cc-move-team">
                      {m.team.school}
                    </Link>
                  </>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {list.length > SHOWN && !all && (
        <Button variant="default" onClick={() => setAll(true)}>
          Show all {list.length}
        </Button>
      )}
    </section>
  )
}

function Who({ move: m }: { move: Move }) {
  if (!m.player) return <>{m.coach}</>
  const p = m.player
  const name =
    p.id !== null ? (
      <Link to="/players/$id" params={{ id: String(p.id) }} className="cc-move-name">
        {p.name}
      </Link>
    ) : m.recruit_id !== null ? (
      <Link to="/recruiting/$id" params={{ id: String(m.recruit_id) }} className="cc-move-name">
        {p.name}
      </Link>
    ) : (
      p.name
    )
  return (
    <>
      {name} <span className="cc-move-pos">{p.position}</span>
      {m.stars !== null && (
        <>
          {' '}
          <Stars stars={m.stars} />
        </>
      )}
    </>
  )
}
