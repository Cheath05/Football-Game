import { Link } from '@tanstack/react-router'

import { useNflAround } from '../api/nfl'
import { shortDate } from '../lib/games'
import { placeName, powerMove } from '../lib/nfl'
import FavoriteMark from './FavoriteMark'
import GameCard from './GameCard'
import TeamCell from './TeamCell'

/** Home's "Around the NFL": folded by default (a tap opens it): the latest NFL game day's results, the
 * next games, the user's favourite team (its last result and next game), the top five of the power rankings and the latest Super Bowl champion. Nothing when the
 * world has no NFL. */
export default function AroundNflCard() {
  const around = useNflAround()
  const a = around.data
  if (!a) return null
  // the favourite's own games are shown under its name, not twice
  const own = [a.favorite?.last?.game_id, a.favorite?.next?.game_id]
  const results = a.results.filter((g) => !own.includes(g.game_id))
  const upcoming = a.upcoming.filter((g) => !own.includes(g.game_id))
  const summary = a.results.length
    ? `${a.label ?? 'Latest'}: ${a.results.length} result${a.results.length === 1 ? '' : 's'}`
    : a.next_date
      ? `Kicks off ${shortDate(a.next_date)}`
      : a.champion
        ? `${placeName(a.champion.team)} won ${a.champion.name}`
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
        {a.favorite && (
          <section className="cc-nfl-favorite" aria-label={`Your team: ${a.favorite.team.school} ${a.favorite.team.nickname}`}>
            <h4 className="cc-stat-title">
              <FavoriteMark /> {a.favorite.team.school} {a.favorite.team.nickname}{' '}
              <span className="cc-dim cc-count">{[a.favorite.team.record, a.favorite.place].filter(Boolean).join(' · ')}</span>
            </h4>
            <div className="cc-game-grid">
              {a.favorite.last && <GameCard game={a.favorite.last} nfl mine={a.favorite.team.key} title={a.favorite.last.name ?? undefined} mark="Last game" />}
              {a.favorite.next && <GameCard game={a.favorite.next} nfl mine={a.favorite.team.key} title={a.favorite.next.name ?? undefined} mark="Next game" />}
            </div>
            {!a.favorite.next && a.started && <p className="cc-stat-note">No game on the schedule.</p>}
          </section>
        )}
        {results.length > 0 && (
          <div className="cc-game-grid">
            {results.map((g) => (
              <GameCard key={g.game_id} game={g} nfl title={g.name ?? undefined} />
            ))}
          </div>
        )}
        {upcoming.length > 0 && (
          <>
            <h4 className="cc-stat-title">Next: {a.next_date ? shortDate(a.next_date) : ''}</h4>
            <div className="cc-game-grid">
              {upcoming.map((g) => (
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
