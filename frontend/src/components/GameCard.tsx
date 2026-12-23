import { Link } from '@tanstack/react-router'

import type { NflGame } from '../api/nfl'
import type { GameLine, GameTeam, Side } from '../api/types'
import { SIDES, finalLabel } from '../lib/gameReport'
import { briefColors, rankPrefix, shortDate, weekLabel, winnerOf } from '../lib/games'
import { nflNotes, nflWinner, placeName } from '../lib/nfl'
import TeamCrest from './TeamCrest'
import WatchButton from './WatchButton'

/** A game in the season's lists: its week, date and name, both teams (the visitors first) with their
 * ranks and records, and the score once it's final. A final game opens its report; ``mine`` marks
 * the player's team. An NFL game (``nfl``) opens its NFL box score, shows its seeds and can end
 * in a tie; one of the coming game day's can be watched. ``mark`` picks the game out ("Game of the
 * week"). */
export default function GameCard({ game, mine, title, nfl, mark }: { game: GameLine | NflGame; mine?: string | null; title?: string; nfl?: boolean; mark?: string }) {
  const final = game.status === 'final'
  const pro = nfl || game.league === 'nfl' ? (game as NflGame) : null // an NFL user's own list may leave out an NflGame's extras
  const outcome = pro ? nflWinner(pro) : winnerOf(game as GameLine)
  const winner = outcome === 'tie' ? null : outcome
  const tie = outcome === 'tie'
  const notes = (pro ? nflNotes(pro) : [game.neutral && 'Neutral site', game.conference_game && 'Conference'].filter(Boolean)).join(' · ')
  const said = `${placeName(game.away)} ${final ? game.away.score : ''} at ${placeName(game.home)} ${final ? `${game.home.score}, ${finalLabel(game.overtimes).toLowerCase()}` : shortDate(game.date)}`
  const body = (
    <>
      <div className="cc-gc-head">
        <span className="cc-gc-when">
          {title ?? weekLabel(game.week)} · {shortDate(game.date)}
        </span>
        <span className="cc-gc-status" data-final={final || undefined}>
          {final ? `${finalLabel(game.overtimes)}${tie ? ' · TIE' : ''}` : (!pro && notes) || 'Scheduled'}
        </span>
      </div>
      {mark && <div className="cc-gc-mark">{mark}</div>}
      {game.name && game.name !== title && <div className="cc-gc-name">{game.name}</div>}
      {SIDES.map((side) => (
        <TeamLine key={side} team={game[side]} side={side} final={final} tie={tie} won={winner === side} mine={game[side].key === mine} seed={pro ? (pro[side].seed ?? null) : null} />
      ))}
      {(final || pro) && notes && <div className="cc-gc-notes">{notes}</div>}
    </>
  )
  if (final) {
    return (
      <Link to={pro ? '/nfl/games/$id' : '/games/$id'} params={{ id: String(game.game_id) }} className="cc-gc" data-link data-mine={mine && (game.home.key === mine || game.away.key === mine) ? true : undefined} data-mark={mark ? true : undefined} aria-label={mark ? `${mark}: ${said}` : said}>
        {body}
      </Link>
    )
  }
  return (
    <div className="cc-gc" data-mine={mine && (game.home.key === mine || game.away.key === mine) ? true : undefined} data-mark={mark ? true : undefined}>
      {body}
      {pro?.watch === 'live' && (
        <div className="cc-gc-watch">
          <WatchButton request={{ league: 'nfl', game_id: game.game_id }} variant="light" name={`Watch ${placeName(game.away)} at ${placeName(game.home)}`} />
        </div>
      )}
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
        <span className="cc-gc-school-name">{placeName(team)}</span>
        <span className="cc-gc-record">{team.record}</span>
      </span>
      <span className="cc-gc-score">{final ? team.score : ''}</span>
    </div>
  )
}
