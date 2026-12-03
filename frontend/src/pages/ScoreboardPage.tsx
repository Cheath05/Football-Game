import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useCareer, useScoreboard } from '../api/hooks'
import type { GameLine } from '../api/types'
import GameCard from '../components/GameCard'
import QueryProblem from '../components/QueryProblem'
import WeekPicker from '../components/WeekPicker'
import { careerTeam } from '../lib/career'
import { shortDate } from '../lib/games'
import { usePageHeader } from '../lib/pageHeader'

// Every game of a week (by default the latest played one): the games with a ranked team first, then
// the rest, each opening its report once played. The week is kept in the address.
export default function ScoreboardPage() {
  usePageHeader('Scoreboard')
  const search = useSearch({ from: '/scoreboard' })
  const navigate = useNavigate({ from: '/scoreboard' })
  const board = useScoreboard(search.week)
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null
  const data = board.data
  const ranked = (g: GameLine) => !!(g.home.rank || g.away.rank)
  const top25 = data?.games.filter(ranked) ?? []
  const others = data?.games.filter((g) => !ranked(g)) ?? []

  if (board.error && !data) return <QueryProblem error={board.error} onRetry={() => void board.refetch()} />
  return (
    <Stack gap="md">
      <Title order={2}>Scoreboard</Title>
      {!data ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          <WeekPicker
            options={data.weeks.map((w) => ({ value: w.week, label: `${w.label} · ${shortDate(w.date)}${w.played ? '' : ' (to come)'}` }))}
            value={data.week}
            onChange={(week) => void navigate({ search: { week }, replace: true })}
          />
          <div data-loading={board.isPlaceholderData || undefined} className="cc-board">
            {data.games.length === 0 && <Text c="dimmed">No games this week.</Text>}
            {top25.length > 0 && <GameGrid title="Top 25" games={top25} mine={mine} />}
            {others.length > 0 && <GameGrid title={top25.length ? 'Other games' : 'Games'} games={others} mine={mine} />}
          </div>
        </>
      )}
    </Stack>
  )
}

function GameGrid({ title, games, mine }: { title: string; games: GameLine[]; mine: string | null }) {
  return (
    <section className="cc-stat-section" aria-label={title}>
      <h3 className="cc-stat-title">
        {title} <span className="cc-dim cc-count">{games.length}</span>
      </h3>
      <div className="cc-game-grid">
        {games.map((game) => (
          <GameCard key={game.game_id} game={game} mine={mine} />
        ))}
      </div>
    </section>
  )
}
