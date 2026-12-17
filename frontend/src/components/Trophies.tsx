import { Skeleton } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { type Trophy, trophyOfGame, trophyStatus, useTrophies } from '../api/league'
import { briefColors, shortDate } from '../lib/games'
import TeamCrest from './TeamCrest'
import { TrophyGlyph } from './TeamSeasons'

/** History's trophies: those the user's school plays for (who holds each, the series in this
 * career, the next meeting), the trophies he has won season by season, and every other trophy
 * game in a fold. */
export default function TrophiesSection() {
  const trophies = useTrophies()
  const t = trophies.data
  if (trophies.error) return null
  return (
    <section className="cc-stat-section" aria-labelledby="history-trophies">
      <h3 className="cc-stat-title" id="history-trophies">
        Trophies
      </h3>
      {!t ? (
        <Skeleton h={120} />
      ) : (
        <>
          {t.yours.length === 0 ? (
            <p className="cc-stat-empty">{t.team.school} doesn’t play for a rivalry trophy.</p>
          ) : (
            <ul className="cc-trophy-list" aria-label={`${t.team.school}’s rivalry trophies`}>
              {t.trophies
                .filter((x) => t.yours.includes(x.key))
                .map((x) => (
                  <TrophyRow key={x.key} trophy={x} mine={t.team.key} />
                ))}
            </ul>
          )}
          <h4 className="cc-trophy-sub">Won by season</h4>
          {t.won.length === 0 ? (
            <p className="cc-stat-empty">No trophies won yet.</p>
          ) : (
            <ul className="cc-trophy-won">
              {t.won.map((s) => (
                <li key={s.season}>
                  <span className="cc-history-year">{s.season}</span>
                  <span className="cc-trophy-won-names">
                    {s.trophies.map((w) => (
                      <Link key={w.key} to="/games/$id" params={{ id: String(w.game_id) }} className="cc-text-link">
                        <TrophyGlyph /> {w.name} <span className="cc-dim">({w.school} over {w.opponent.school})</span>
                      </Link>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <details className="cc-fold">
            <summary>Every trophy game ({t.trophies.length})</summary>
            <ul className="cc-trophy-list">
              {t.trophies.map((x) => (
                <TrophyRow key={x.key} trophy={x} mine={t.team.key} />
              ))}
            </ul>
          </details>
        </>
      )}
    </section>
  )
}

function TrophyRow({ trophy: x, mine }: { trophy: Trophy; mine: string }) {
  const held = x.holder?.key === mine
  return (
    <li className="cc-trophy" data-held={held || undefined}>
      {x.holder ? <TeamCrest abbr={x.holder.abbr} colors={briefColors(x.holder)} size={30} /> : <span className="cc-honour-nocrest" />}
      <span className="cc-trophy-text">
        <span className="cc-trophy-name">
          {held && <TrophyGlyph />}
          {x.name}
        </span>
        <span className="cc-honour-sub">
          {x.teams.map((team) => team.school).join(' – ')}
          {x.rivalry ? ` · ${x.rivalry}` : ''}
        </span>
        <span className="cc-honour-line">
          {trophyStatus(x)}
          {x.held_since !== null && x.holder ? ` (since ${x.held_since})` : ''}
          {x.next_game ? ` · next ${shortDate(x.next_game.date)}` : ''}
        </span>
      </span>
    </li>
  )
}

/** A game page's trophy line, when the game is played for one: who won it, or who holds it. */
export function GameTrophy({ gameId }: { gameId: number }) {
  const trophy = trophyOfGame(useTrophies().data, gameId)
  if (!trophy) return null
  const met = trophy.meetings.find((m) => m.game_id === gameId)
  const winner = met?.winner ? trophy.teams.find((t) => t.key === met.winner) : undefined
  return (
    <p className="cc-game-trophy">
      <TrophyGlyph />
      <span>
        <strong>{trophy.name}</strong> · {winner ? `${winner.school} won it` : trophyStatus(trophy)}
      </span>
    </p>
  )
}
