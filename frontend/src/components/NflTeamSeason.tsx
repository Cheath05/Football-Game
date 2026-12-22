import { Alert, Card, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useNflTeamSeason } from '../api/nfl'
import GameCard from './GameCard'
import NflDivisionTable from './NflDivisionTable'

/** An NFL team's season on its page: its record and place (and seed), its division, its schedule and
 * results (each final game opening its box score), its stats per game and its leaders. */
export default function NflTeamSeason({ teamKey }: { teamKey: string }) {
  const season = useNflTeamSeason(teamKey)
  const s = season.data
  if (season.error || (season.fetchStatus === 'idle' && !s)) return null // no career: the world's page
  if (!s) return <Skeleton h={300} radius="lg" />
  const clinch = s.clinched === 'division' ? ' · won the division' : s.clinched === 'playoffs' ? ' · in the playoffs' : ''
  return (
    <Stack gap="md">
      <Card withBorder padding="lg">
        <Stack gap={4}>
          <Title order={3}>
            {s.season} season: {s.record}
          </Title>
          <Text size="sm" c="dark.1">
            {s.place}
            {s.seed ? ` · seed ${s.seed}` : ''}
            {clinch}
          </Text>
          <Text size="sm">
            <Link className="cc-nfl-link" to="/nfl/standings" search={s.team.conference === 'nfc' ? { conference: 'nfc' } : {}}>
              Standings
            </Link>
            {' · '}
            <Link className="cc-nfl-link" to="/nfl/playoffs">Playoffs</Link>
          </Text>
        </Stack>
      </Card>
      {s.note && <Alert variant="light">{s.note}</Alert>}
      <NflDivisionTable name={s.division.name} rows={s.division.rows} mine={teamKey} full={false} />
      {s.stats.length > 0 && (
        <section className="cc-stat-section" aria-label="Team stats">
          <h3 className="cc-stat-title">Team stats</h3>
          <dl className="cc-kv">
            {s.stats.map((x) => (
              <div key={x.key}>
                <dt>{x.label}</dt>
                <dd>{x.value}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {s.leaders.length > 0 && (
        <section className="cc-stat-section" aria-label="Team leaders">
          <h3 className="cc-stat-title">Leaders</h3>
          <ul className="cc-nfl-seeds">
            {s.leaders.map((l) => (
              <li key={l.group}>
                <span className="cc-dim">{l.group}</span>
                <Link className="cc-nfl-link" to="/players/$id" params={{ id: String(l.player.id) }}>
                  {l.player.name}
                </Link>
                <span className="cc-dim">{l.line}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="cc-stat-section" aria-label="Schedule">
        <h3 className="cc-stat-title">
          Schedule <span className="cc-dim cc-count">{s.games.length}</span>
        </h3>
        <div className="cc-game-grid">
          {s.games.map((game) => (
            <GameCard key={game.game_id} game={game} nfl mine={teamKey} title={game.name ?? undefined} />
          ))}
        </div>
      </section>
    </Stack>
  )
}
