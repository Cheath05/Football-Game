import { Link } from '@tanstack/react-router'

import type { GameLine, GameTeam, Side } from '../api/types'
import { SIDES, finalLabel } from '../lib/gameReport'
import { briefColors, rankPrefix, shortDate, weekLabel, winnerOf } from '../lib/games'
import TeamCrest from './TeamCrest'

/** A game in the season's lists: its week, date and name, both teams (the visitors first) with their
 * ranks and records, and the score once it's final. A final game opens its report; ``mine`` marks
 * the player's team. */
export default function GameCard({ game, mine, title }: { game: GameLine; mine?: string | null; title?: string }) {
  const final = game.status === 'final'
  const winner = winnerOf(game)
  const notes = [game.neutral && 'Neutral site', game.conference_game && 'Conference'].filter(Boolean).join(' · ')
  const said = `${game.away.school} ${final ? game.away.score : ''} at ${game.home.school} ${final ? `${game.home.score}, ${finalLabel(game.overtimes).toLowerCase()}` : shortDate(game.date)}`
  const body = (
    <>
      <div className="cc-gc-head">
        <span className="cc-gc-when">
          {title ?? weekLabel(game.week)} · {shortDate(game.date)}
        </span>
        <span className="cc-gc-status" data-final={final || undefined}>
          {final ? finalLabel(game.overtimes) : notes || 'Scheduled'}
        </span>
      </div>
      {game.name && game.name !== title && <div className="cc-gc-name">{game.name}</div>}
      {SIDES.map((side) => (
        <TeamLine key={side} team={game[side]} side={side} final={final} won={winner === side} mine={game[side].key === mine} />
      ))}
      {final && notes && <div className="cc-gc-notes">{notes}</div>}
    </>
  )
  if (final) {
    return (
      <Link to="/games/$id" params={{ id: String(game.game_id) }} className="cc-gc" data-link data-mine={mine && (game.home.key === mine || game.away.key === mine) ? true : undefined} aria-label={said}>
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

function TeamLine({ team, side, final, won, mine }: { team: GameTeam; side: Side; final: boolean; won: boolean; mine: boolean }) {
  return (
    <div className="cc-gc-team" data-side={side} data-won={won || undefined} data-lost={(final && !won) || undefined} data-mine={mine || undefined}>
      <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={30} />
      <span className="cc-gc-school">
        {team.rank && <span className="cc-gc-rank">{rankPrefix(team.rank).trim()}</span>}
        <span className="cc-gc-school-name">{team.school}</span>
        <span className="cc-gc-record">{team.record}</span>
      </span>
      <span className="cc-gc-score">{final ? team.score : ''}</span>
    </div>
  )
}
