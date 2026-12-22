import { Link } from '@tanstack/react-router'

import { useNflAround } from '../api/nfl'
import { shortDate } from '../lib/games'
import { powerMove } from '../lib/nfl'
import GameCard from './GameCard'
import TeamCell from './TeamCell'

/** Home's "Around the NFL": folded by default (a tap opens it): the latest NFL game day's results, the
 * next games, the top five of the power rankings and the latest Super Bowl champion. Nothing when the
 * world has no NFL. */
export default function AroundNflCard() {
  const around = useNflAround()
  const a = around.data
  if (!a) return null
  const summary = a.results.length
    ? `${a.label ?? 'Latest'}: ${a.results.length} result${a.results.length === 1 ? '' : 's'}`
    : a.next_date
      ? `Kicks off ${shortDate(a.next_date)}`
      : a.champion
        ? `${a.champion.team.school} won ${a.champion.name}`
        : 'Between seasons'
  return (
    <details className="cc-stat-section cc-nfl-around">
      <summary>
        Around the NFL <span className="cc-dim">&nbsp;· {summary}</span>
      </summary>
      <div className="cc-board">
        {a.note && <p className="cc-stat-note">{a.note}</p>}
        {a.champion && (
          <p className="cc-stat-note">
            {a.champion.name} champions: {a.champion.team.school} {a.champion.team.nickname}
          </p>
        )}
        {a.results.length > 0 && (
          <div className="cc-game-grid">
            {a.results.map((g) => (
              <GameCard key={g.game_id} game={g} nfl title={g.name ?? undefined} />
            ))}
          </div>
        )}
        {a.upcoming.length > 0 && (
          <>
            <h4 className="cc-stat-title">Next: {a.next_date ? shortDate(a.next_date) : ''}</h4>
            <div className="cc-game-grid">
              {a.upcoming.map((g) => (
                <GameCard key={g.game_id} game={g} nfl title={g.name ?? undefined} />
              ))}
            </div>
          </>
        )}
        {a.started && a.power.length > 0 && (
          <>
            <h4 className="cc-stat-title">Power rankings</h4>
            <ol className="cc-nfl-power">
              {a.power.map((r) => (
                <li key={r.team.key}>
                  <span className="cc-nfl-seed">{r.rank}</span>
                  <TeamCell team={r.team} rank={null} />
                  <span className="cc-dim">{r.record}</span>
                  <span className="cc-nfl-move">{powerMove(r.rank, r.previous)}</span>
                </li>
              ))}
            </ol>
          </>
        )}
        <p className="cc-stat-note">
          <Link className="cc-nfl-link" to="/nfl">Scores</Link> · <Link className="cc-nfl-link" to="/nfl/standings">Standings</Link> · <Link className="cc-nfl-link" to="/nfl/playoffs">Playoffs</Link>
        </p>
      </div>
    </details>
  )
}
