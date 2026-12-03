import { Link } from '@tanstack/react-router'

import type { BracketGame, BracketRound, BracketTeam } from '../api/types'
import { finalLabel } from '../lib/gameReport'
import { briefColors, shortDate } from '../lib/games'
import TeamCrest from './TeamCrest'

/** A playoff bracket: a column per round, left to right, each game a box with its two teams (seeds,
 * scores, the winner marked), its date and site. Later rounds sit between the games that feed them.
 * On a narrow screen it scrolls sideways inside its own box. ``mine`` marks the player's team. */
export default function Bracket({ rounds, mine, label }: { rounds: BracketRound[]; mine?: string | null; label: string }) {
  return (
    <div className="cc-table-scroll cc-bracket-scroll" role="region" aria-label={label} tabIndex={0}>
      <div className="cc-bracket">
        {rounds.map((round) => (
          <section key={round.key} className="cc-bracket-round" aria-label={round.name}>
            <h4 className="cc-bracket-round-name">{round.name}</h4>
            <div className="cc-bracket-games">
              {round.games.map((game) => (
                <BracketBox key={game.key} game={game} mine={mine} />
              ))}
            </div>
          </section>
        ))}
      </div>
    </div>
  )
}

function BracketBox({ game, mine }: { game: BracketGame; mine?: string | null }) {
  const line = game.game
  const final = line?.status === 'final'
  const score = (team: BracketTeam | null) => {
    if (!team || !line || !final) return null
    return line.home.key === team.key ? line.home.score : line.away.key === team.key ? line.away.score : null
  }
  const body = (
    <>
      <div className="cc-bracket-when">
        <span>{shortDate(game.date)}</span>
        <span>{final && line ? finalLabel(line.overtimes) : (game.site ?? (game.teams[0] ? 'Campus' : ''))}</span>
      </div>
      {game.name !== game.round && <div className="cc-bracket-name">{game.name}</div>}
      {game.teams.map((team, i) => (
        <div key={i} className="cc-bracket-team" data-won={(team && game.winner === team.key) || undefined} data-lost={(team && game.winner && game.winner !== team.key) || undefined} data-mine={(team && team.key === mine) || undefined}>
          <span className="cc-bracket-seed">{team?.seed ?? ''}</span>
          {team ? <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={22} /> : <span className="cc-bracket-tbd" aria-hidden="true" />}
          <span className="cc-bracket-school">{team ? team.school : 'To be decided'}</span>
          <span className="cc-bracket-score">{score(team) ?? ''}</span>
        </div>
      ))}
    </>
  )
  if (line && final) {
    return (
      <Link to="/games/$id" params={{ id: String(line.game_id) }} className="cc-bracket-game" data-link data-mine={game.teams.some((t) => t?.key === mine) || undefined}>
        {body}
      </Link>
    )
  }
  return (
    <div className="cc-bracket-game" data-mine={game.teams.some((t) => t?.key === mine) || undefined}>
      {body}
    </div>
  )
}
