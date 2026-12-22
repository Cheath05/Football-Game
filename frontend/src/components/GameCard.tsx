import { Link } from '@tanstack/react-router'

import type { NflGame } from '../api/nfl'
import type { GameLine, GameTeam, Side } from '../api/types'
import { SIDES, finalLabel } from '../lib/gameReport'
import { briefColors, rankPrefix, shortDate, weekLabel, winnerOf } from '../lib/games'
import { nflNotes, nflWinner } from '../lib/nfl'
import TeamCrest from './TeamCrest'

/** A game in the season's lists: its week, date and name, both teams (the visitors first) with their
 * ranks and records, and the score once it's final. A final game opens its report; ``mine`` marks
 * the player's team. An NFL game (``nfl``) opens its NFL box score, shows its seeds and can end
 * in a tie. */
export default function GameCard({ game, mine, title, nfl }: { game: GameLine | NflGame; mine?: string | null; title?: string; nfl?: boolean }) {
  const final = game.status === 'final'
  const pro = nfl && 'division_game' in game ? game : null
  const outcome = pro ? nflWinner(pro) : winnerOf(game as GameLine)
  const winner = outcome === 'tie' ? null : outcome
  const tie = outcome === 'tie'
  const notes = (pro ? nflNotes(pro) : [game.neutral && 'Neutral site', game.conference_game && 'Conference'].filter(Boolean)).join(' · ')
  const said = `${game.away.school} ${final ? game.away.score : ''} at ${game.home.school} ${final ? `${game.home.score}, ${finalLabel(game.overtimes).toLowerCase()}` : shortDate(game.date)}`
  const body = (
    <>
      <div className="cc-gc-head">
        <span className="cc-gc-when">
          {title ?? weekLabel(game.week)} · {shortDate(game.date)}
        </span>
        <span className="cc-gc-status" data-final={final || undefined}>
          {final ? `${finalLabel(game.overtimes)}${tie ? ' · TIE' : ''}` : notes || 'Scheduled'}
        </span>
      </div>
      {game.name && game.name !== title && <div className="cc-gc-name">{game.name}</div>}
      {SIDES.map((side) => (
        <TeamLine key={side} team={game[side]} side={side} final={final} tie={tie} won={winner === side} mine={game[side].key === mine} seed={pro ? pro[side].seed : null} />
      ))}
      {final && notes && <div className="cc-gc-notes">{notes}</div>}
    </>
  )
  if (final) {
    return (
      <Link to={pro ? '/nfl/games/$id' : '/games/$id'} params={{ id: String(game.game_id) }} className="cc-gc" data-link data-mine={mine && (game.home.key === mine || game.away.key === mine) ? true : undefined} aria-label={said}>
        {body}
      </Link>
    )
  }
  return (
    <div className="cc-gc" data-mine={mine && (game.home.key === mine || game.away.key === mine) ? true : undefined}>
      {body}
    </div>
  )
}

function TeamLine({ team, side, final, tie = false, won, mine, seed }: { team: GameTeam; side: Side; final: boolean; tie?: boolean; won: boolean; mine: boolean; seed?: number | null }) {
  return (
    <div className="cc-gc-team" data-side={side} data-won={won || undefined} data-lost={(final && !won && !tie) || undefined} data-mine={mine || undefined}>
      <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={30} />
      <span className="cc-gc-school">
        {team.rank && <span className="cc-gc-rank">{rankPrefix(team.rank).trim()}</span>}
        {seed && (
          <span className="cc-gc-rank" title={`Seed ${seed}`}>
            {seed}
          </span>
        )}
        <span className="cc-gc-school-name">{team.school}</span>
        <span className="cc-gc-record">{team.record}</span>
      </span>
      <span className="cc-gc-score">{final ? team.score : ''}</span>
    </div>
  )
}
