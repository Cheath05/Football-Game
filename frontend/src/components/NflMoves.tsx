import { Link } from '@tanstack/react-router'

import type { NflMove } from '../api/nflFront'
import { shortDate } from '../lib/games'
import { clubName } from '../lib/nfl'

const KIND: Record<string, string> = {
  signed: 'Signed',
  resigned: 'Re-signed',
  undrafted: 'Signed',
  claimed: 'Claimed',
  traded: 'Trade',
  released: 'Cut',
  waived: 'Cut',
  tagged: 'Tag',
  option: 'Option',
  retired: 'Retired',
  drafted: 'Draft',
  practice: 'Practice squad',
  promoted: 'Promoted',
  reserve: 'IR',
  activated: 'IR',
  restructured: 'Contract',
}

/** NFL moves, newest first: who, what and where. ``person`` leaves the names out (his own page). */
export default function NflMoves({ moves, label, person = false }: { moves: NflMove[]; label: string; person?: boolean }) {
  return (
    <ul className="cc-news cc-moves" aria-label={label}>
      {moves.map((m) => (
        <li key={m.id} className="cc-news-item cc-trans" data-kind={m.kind}>
          <span className="cc-news-date">
            <span className="cc-move-kind">{KIND[m.kind] ?? m.kind}</span> {shortDate(m.date)}, {m.date.slice(0, 4)}
          </span>
          {m.trade ? (
            <Trade move={m} />
          ) : (
            <>
              {!person && m.player && (
                <span className="cc-news-headline">
                  <PlayerName player={m.player} /> <span className="cc-move-pos">{m.player.position}</span>
                </span>
              )}
              <span className="cc-news-body">
                {m.text}
                {m.team && (
                  <>
                    {' · '}
                    <Club team={m.team} />
                  </>
                )}
              </span>
            </>
          )}
        </li>
      ))}
    </ul>
  )
}

function PlayerName({ player }: { player: { id: number; name: string } }) {
  return (
    <Link to="/players/$id" params={{ id: String(player.id) }} className="cc-move-name">
      {player.name}
    </Link>
  )
}

function Club({ team }: { team: NonNullable<NflMove['team']> }) {
  return (
    <Link to="/teams/$key" params={{ key: team.key }} className="cc-move-team">
      {clubName(team)}
    </Link>
  )
}

/** A trade: what each club got. */
function Trade({ move: m }: { move: NflMove }) {
  if (!m.trade || !m.team || !m.other) return null
  const sides = [
    { team: m.team, gets: m.trade.received },
    { team: m.other, gets: m.trade.sent },
  ]
  return (
    <>
      {sides.map((s) => (
        <span key={s.team.key} className="cc-news-body cc-nfl-trade">
          <Club team={s.team} /> get{' '}
          {s.gets.map((piece, i) => (
            <span key={i}>
              {i > 0 && ', '}
              {piece.player_id === null ? (
                piece.text
              ) : (
                <Link to="/players/$id" params={{ id: String(piece.player_id) }} className="cc-move-name">
                  {piece.text}
                </Link>
              )}
            </span>
          ))}
        </span>
      ))}
    </>
  )
}
