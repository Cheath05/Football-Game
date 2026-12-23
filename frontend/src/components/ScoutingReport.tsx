import { Skeleton, Text } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { type ScoutingOut, type ScoutLine, useScouting } from '../api/weekly'
import { gamePath } from '../lib/league'
import { placeName } from '../lib/nfl'
import TeamCell from './TeamCell'

/** The scouting report before one of the player's games (by default his next): the coordinators'
 * tips first, then, opened on a tap, the opponent's record and latest results, its tendencies on
 * offense and defense, its numbers this season and its best players. */
export default function ScoutingReport({ gameId, open = false }: { gameId?: number | null; open?: boolean }) {
  const scouting = useScouting(gameId)
  const s = scouting.data
  if (scouting.isPending) return <Skeleton h={88} radius="md" />
  if (!s) return null
  return (
    <div className="cc-scout">
      <Tips s={s} />
      <details className="cc-scout-more" open={open}>
        <summary>Scouting report: {placeName(s.opponent)}</summary>
        <Details s={s} />
      </details>
    </div>
  )
}

function Tips({ s }: { s: ScoutingOut }) {
  return (
    <ul className="cc-scout-tips" aria-label="Your coordinators’ advice">
      {s.suggestions.map((tip, i) => (
        <li key={i}>
          <span className="cc-scout-coach">{tip.name ? `${tip.coach} ${tip.name}` : `Your ${tip.role}`}</span>
          <span>{tip.text}</span>
        </li>
      ))}
    </ul>
  )
}

function Details({ s }: { s: ScoutingOut }) {
  const o = s.opponent
  const stats = s.stats
  const numbers: [string, number | null, string][] = stats
    ? [
        ['Points', stats.points_per_game, 'a game'],
        ['Allowed', stats.points_allowed_per_game, 'a game'],
        ['Yards', stats.yards_per_game, 'a game'],
        ['Yards allowed', stats.yards_allowed_per_game, 'a game'],
        ['Sacks', stats.sacks_per_game, 'a game'],
        ['Turnovers', stats.giveaways_per_game, 'a game'],
      ]
    : []
  const shown = numbers.filter(([, v]) => v !== null)
  return (
    <div className="cc-scout-body">
      <div className="cc-scout-team">
        <TeamCell team={o} rank={o.rank} />
        <Text size="sm" c="dimmed">
          {o.record}
          {o.level === 'FBS' ? ` · ${o.conference_record} in conference` : o.level === 'NFL' ? ` · ${o.conference_record} in the division` : ''}
        </Text>
      </div>
      {s.recent.length > 0 && (
        <section aria-label="Latest results">
          <h4 className="cc-scout-head">Latest results</h4>
          <ul className="cc-scout-recent">
            {s.recent.map((r) => (
              <li key={r.game_id}>
                <Link to={gamePath(s.game)} params={{ id: String(r.game_id) }} className="cc-scout-result" data-result={r.result}>
                  <span className="cc-scout-wl">{r.result}</span> {r.score} {r.where} {placeName(r.opponent)}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      {s.offense.length > 0 && <Tendencies title="Their offense" lines={s.offense} />}
      {s.defense.length > 0 && <Tendencies title="Their defense" lines={s.defense} />}
      {shown.length > 0 && stats && (
        <section aria-label="This season">
          <h4 className="cc-scout-head">This season ({stats.games} games)</h4>
          <dl className="cc-scout-numbers">
            {shown.map(([label, value, per]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>
                  {value}
                  <span className="cc-scout-per"> {per}</span>
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {s.players.length > 0 && (
        <section aria-label="Their best players">
          <h4 className="cc-scout-head">Their best players</h4>
          <ol className="cc-scout-players">
            {s.players.map((p) => (
              <li key={p.id}>
                <span className="cc-scout-pos">{p.position}</span>
                <Link to="/players/$id" params={{ id: String(p.id) }} className="cc-scout-name">
                  {p.name}
                </Link>
                <span className="cc-scout-class">{p.class_label}</span>
                {p.injury && <span className="cc-scout-hurt">Out {p.injury_weeks}w</span>}
                <span className="cc-scout-ovr">{p.overall}</span>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  )
}

function Tendencies({ title, lines }: { title: string; lines: ScoutLine[] }) {
  return (
    <section aria-label={title}>
      <h4 className="cc-scout-head">{title}</h4>
      <dl className="cc-scout-lines">
        {lines.map((line) => (
          <div key={line.key}>
            <dt>{line.label}</dt>
            <dd>{line.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
