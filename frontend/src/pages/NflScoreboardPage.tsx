import { Alert, Button, Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useNflScoreboard } from '../api/nfl'
import GameCard from '../components/GameCard'
import { LeagueSwitch, NflTabs } from '../components/NflNav'
import NflSeasonPicker from '../components/NflSeasonPicker'
import QueryProblem from '../components/QueryProblem'
import TeamCell from '../components/TeamCell'
import WeekPicker from '../components/WeekPicker'
import { shortDate } from '../lib/games'
import { bestFirst } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'

// The NFL's games of a week (by default the latest with a result), each opening its box score once
// played, and the teams on a bye. The coming game day's games can be watched, and the week's best
// game comes first. The season and week are kept in the address.
export default function NflScoreboardPage() {
  usePageHeader('NFL')
  const search = useSearch({ from: '/nfl' })
  const navigate = useNavigate({ from: '/nfl' })
  const board = useNflScoreboard(search.week, search.season)
  const data = board.data

  if (board.error && !data) return <QueryProblem error={board.error} onRetry={() => void board.refetch()} />
  return (
    <Stack gap="md">
      <div className="cc-section-head">
        <Title order={2}>NFL scores</Title>
        {data && <NflSeasonPicker seasons={data.seasons} value={search.season} onChange={(season) => void navigate({ search: { season }, replace: true })} />}
      </div>
      <LeagueSwitch league="nfl" college="/scoreboard" nfl="/nfl" />
      <NflTabs />
      {!data ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          {data.note && (
            <Alert variant="light" className="cc-nfl-note">
              {data.note}
            </Alert>
          )}
          {data.weeks.length > 0 && data.week !== null && (
            <WeekPicker
              options={data.weeks.map((w) => ({
                value: w.week,
                label: `${w.label} · ${shortDate(w.date)}${w.played ? '' : ' (to come)'}`,
              }))}
              value={data.week}
              onChange={(week) =>
                void navigate({
                  search: (s) => ({ ...s, week }),
                  replace: true,
                })
              }
            />
          )}
          {data.coming && data.coming.week !== data.week && (
            <Button size="md" variant="light" className="cc-nfl-coming" onClick={() => void navigate({ search: { week: data.coming!.week } })}>
              Games to watch: {data.weeks.find((w) => w.week === data.coming!.week)?.label ?? 'next'}, {shortDate(data.coming.date)}
            </Button>
          )}
          <div data-loading={board.isPlaceholderData || undefined} className="cc-board">
            {data.games.length === 0 ? (
              <Text c="dimmed">No NFL games this week.</Text>
            ) : (
              <section className="cc-stat-section" aria-label="Games">
                <h3 className="cc-stat-title">
                  {data.weeks.find((w) => w.week === data.week)?.label ?? 'Games'} <span className="cc-dim cc-count">{data.games.length}</span>
                </h3>
                {data.coming && data.games.some((g) => g.watch === 'live') && (
                  <p className="cc-stat-note">
                    {data.games.every((g) => g.watch === 'live' || g.status === 'final') ? 'These games' : `The games of ${shortDate(data.coming.date)}`} are next: watch one now, and Continue plays the rest.
                  </p>
                )}
                <div className="cc-game-grid">
                  {bestFirst(data.games, data.game_of_week).map((game) => (
                    <GameCard key={game.game_id} game={game} nfl mine={data.favorite} title={game.name ?? undefined} mark={game.game_id === data.game_of_week ? 'Game of the week' : undefined} />
                  ))}
                </div>
              </section>
            )}
            {data.byes.length > 0 && (
              <section className="cc-stat-section" aria-label="On a bye">
                <h3 className="cc-stat-title">
                  On a bye <span className="cc-dim cc-count">{data.byes.length}</span>
                </h3>
                <div className="cc-nfl-seeds">
                  {data.byes.map((t) => (
                    <TeamCell key={t.key} team={t} rank={null} />
                  ))}
                </div>
              </section>
            )}
          </div>
        </>
      )}
    </Stack>
  )
}
