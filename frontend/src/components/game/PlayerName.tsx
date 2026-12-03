import { Link } from '@tanstack/react-router'

import type { PlayerRef } from '../../api/types'

/** A player in a game's report: his name, with his position and number under it, linking to his
 * page. FCS players (negative ids) are made up for the game and have no page, so no link. */
export default function PlayerName({ player }: { player: PlayerRef }) {
  const meta = [player.pos, player.jersey === null ? null : `#${player.jersey}`].filter(Boolean).join(' · ')
  const body = (
    <>
      <span className="cc-pl-name">{player.name}</span>
      {meta && <span className="cc-pl-meta">{meta}</span>}
    </>
  )
  if (player.id > 0) {
    return (
      <Link to="/players/$id" params={{ id: String(player.id) }} className="cc-pl" data-link>
        {body}
      </Link>
    )
  }
  return <span className="cc-pl">{body}</span>
}
