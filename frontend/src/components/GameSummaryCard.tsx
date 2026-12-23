import { Skeleton } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useGameSummary } from '../api/weekly'
import { rankTone, summaryHeadline } from '../lib/weekly'

/** The summary of one of the player's games once it's played: the player of the game, a few key stats
 * beside the opponent's, how the AP ranking moved (or that the poll isn't out yet) and who was hurt,
 * for how long. Nothing for anyone else's game. ``headline``: the result as a line on top (where no
 * scoreboard shows it already). */
export default function GameSummaryCard({ gameId, headline = false }: { gameId: number; headline?: boolean }) {
  const summary = useGameSummary(gameId)
  const s = summary.data
  if (summary.isPending) return <Skeleton h={120} radius="md" />
  if (!s) return null
  const tone = rankTone(s.ranking.status)
  return (
    <section className="cc-postgame" aria-label={`After the game: ${summaryHeadline(s)}`}>
      {headline && (
        <div className="cc-postgame-head" data-result={s.result}>
          {summaryHeadline(s)}
        </div>
      )}
      {s.player_of_game && (
        <div className="cc-postgame-pog">
          <span className="cc-postgame-label">Player of the game</span>
          <span className="cc-postgame-pog-name">
            <Link to="/players/$id" params={{ id: String(s.player_of_game.id) }}>
              {s.player_of_game.name}
            </Link>{' '}
            <span className="cc-postgame-dim">
              {s.player_of_game.position}
              {s.player_of_game.team ? `, ${s.player_of_game.team.abbr}` : ''}
            </span>
          </span>
          <span className="cc-postgame-line">{s.player_of_game.line}</span>
        </div>
      )}
      {s.key_stats.length > 0 && (
        <table className="cc-postgame-stats">
          <thead>
            <tr>
              <th scope="col">
                <span className="cc-visually-hidden">Stat</span>
              </th>
              <th scope="col">You</th>
              <th scope="col">{s.opponent.abbr}</th>
            </tr>
          </thead>
          <tbody>
            {s.key_stats.map((k) => (
              <tr key={k.key}>
                <th scope="row">{k.label}</th>
                <td>{k.ours}</td>
                <td>{k.theirs}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="cc-postgame-rank" data-tone={tone}>
        {s.ranking.status === 'pending' && s.opponent.level !== 'NFL' && <span className="cc-postgame-label">Poll not out yet · </span>}
        {s.ranking.text}
      </p>
      {s.injuries.length > 0 && (
        <div>
          <span className="cc-postgame-label">Injuries</span>
          <ul className="cc-postgame-injuries">
            {s.injuries.map((i) => (
              <li key={i.player.id}>
                <Link to="/players/$id" params={{ id: String(i.player.id) }}>
                  {i.player.name}
                </Link>{' '}
                <span className="cc-postgame-dim">
                  {i.player.pos}, {i.kind}:
                </span>{' '}
                <strong>{i.text}</strong>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
