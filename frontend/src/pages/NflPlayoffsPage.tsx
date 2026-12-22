import { Alert, Card, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'

import { useNflPlayoffs, type NflSeed } from '../api/nfl'
import GameCard from '../components/GameCard'
import { NflTabs } from '../components/NflNav'
import NflSeasonPicker from '../components/NflSeasonPicker'
import QueryProblem from '../components/QueryProblem'
import TeamCell from '../components/TeamCell'
import { shortDate } from '../lib/games'
import { bracketColumns } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'

const CONF_NAMES: Record<string, string> = { afc: 'AFC', nfc: 'NFC', nfl: '' }

// The NFL playoffs: the picture (seven seeds a conference, as they stand until the regular season is
// over), the bracket round by round (only the top seed has a bye; the Divisional round is reseeded),
// the champion and Super Bowl MVP, and every Super Bowl in this career.
export default function NflPlayoffsPage() {
  usePageHeader('NFL playoffs')
  const search = useSearch({ from: '/nfl/playoffs' })
  const navigate = useNavigate({ from: '/nfl/playoffs' })
  const playoffs = useNflPlayoffs(search.season)
  const data = playoffs.data

  if (playoffs.error && !data) return <QueryProblem error={playoffs.error} onRetry={() => void playoffs.refetch()} />
  return (
    <Stack gap="md">
      <div className="cc-section-head">
        <Title order={2}>NFL playoffs</Title>
        {data && <NflSeasonPicker seasons={data.seasons} value={search.season} onChange={(season) => void navigate({ search: { season }, replace: true })} />}
      </div>
      <NflTabs />
      {!data ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          {data.note && <Alert variant="light">{data.note}</Alert>}
          {data.champion && (
            <Card withBorder padding="lg">
              <Stack gap={6}>
                <Text size="sm" c="dimmed">
                  {data.super_bowl.name} champions
                </Text>
                <TeamCell team={data.champion} rank={null} />
                {data.mvp[0] && (
                  <Text size="sm">
                    Super Bowl MVP: {data.mvp[0].player.position}{' '}
                    <Link className="cc-nfl-link" to="/players/$id" params={{ id: String(data.mvp[0].player.id) }}>
                      {data.mvp[0].player.name}
                    </Link>
                    {data.mvp[0].line ? `, ${data.mvp[0].line}` : ''}
                  </Text>
                )}
              </Stack>
            </Card>
          )}
          <div className="cc-nfl-bracket">
            {Object.entries(data.seeds).map(([conf, seeds]) => (
              <Seeds key={conf} title={`${CONF_NAMES[conf] ?? conf} ${data.provisional ? 'picture (as it stands)' : 'seeds'}`} seeds={seeds} />
            ))}
          </div>
          {data.rounds.map((round) => (
            <section key={round.key} className="cc-stat-section" aria-label={round.name}>
              <h3 className="cc-stat-title">
                {round.name} <span className="cc-dim cc-count">{round.dates.length ? shortDate(round.dates[0]) : ''}</span>
              </h3>
              {round.games.length === 0 ? (
                <p className="cc-stat-empty">{round.key === 'super-bowl' ? `${data.super_bowl.stadium}, ${data.super_bowl.city}: ${shortDate(data.super_bowl.date)}.` : 'To come.'}</p>
              ) : (
                <div className="cc-nfl-bracket">
                  {bracketColumns(round).map((col) => (
                    <div key={col.conference} className="cc-nfl-round">
                      {CONF_NAMES[col.conference] && <h4>{CONF_NAMES[col.conference]}</h4>}
                      <div className="cc-game-grid">
                        {col.games.map((game) => (
                          <GameCard key={game.game_id} game={game} nfl title={game.name ?? round.name} />
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          ))}
          <section className="cc-stat-section" aria-label="Super Bowls">
            <h3 className="cc-stat-title">Super Bowls in this career</h3>
            {data.history.length === 0 ? (
              <p className="cc-stat-empty">None played yet.</p>
            ) : (
              <ul className="cc-nfl-seeds">
                {data.history.map((h) => (
                  <li key={h.season}>
                    <span className="cc-nfl-seed">{h.season}</span>
                    <TeamCell team={h.champion} rank={null} />
                    <Link className="cc-nfl-link" to="/nfl/games/$id" params={{ id: String(h.game_id) }}>
                      {h.score} over {h.runner_up.abbr}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </Stack>
  )
}

function Seeds({ title, seeds }: { title: string; seeds: NflSeed[] }) {
  return (
    <section className="cc-stat-section" aria-label={title}>
      <h3 className="cc-stat-title">{title}</h3>
      <ol className="cc-nfl-seeds">
        {seeds.map((s) => (
          <li key={s.team.key}>
            <span className="cc-nfl-seed">{s.seed}</span>
            <TeamCell team={s.team} rank={null} />
            <span className="cc-dim">
              {s.record}
              {s.seed === 1 ? ' · bye' : ''}
            </span>
          </li>
        ))}
      </ol>
    </section>
  )
}
