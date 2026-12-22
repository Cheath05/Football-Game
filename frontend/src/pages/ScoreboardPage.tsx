import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useCareer, useConferences, useScoreboard } from '../api/hooks'
import type { GameLine } from '../api/types'
import ConferencePicker from '../components/ConferencePicker'
import GameCard from '../components/GameCard'
import { LeagueSwitch } from '../components/NflNav'
import QueryProblem from '../components/QueryProblem'
import SeasonPicker from '../components/SeasonPicker'
import WeekPicker from '../components/WeekPicker'
import { careerTeam } from '../lib/career'
import { shortDate } from '../lib/games'
import { usePageHeader } from '../lib/pageHeader'

// Every game of a week (by default the latest played one): the games with a ranked team first, then
// the rest, each opening its report once played; a conference's games alone if one is picked. The
// season, the week and the conference are kept in the address, so Back returns to them.
export default function ScoreboardPage() {
  usePageHeader('Scoreboard')
  const search = useSearch({ from: '/scoreboard' })
  const navigate = useNavigate({ from: '/scoreboard' })
  const board = useScoreboard(search.week, search.season)
  const world = useConferences()
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null
  const data = board.data
  const conference = search.conference ?? null
  const inConference = (g: GameLine) => !conference || g.home.conference === conference || g.away.conference === conference
  const games = data?.games.filter(inConference) ?? []
  const ranked = (g: GameLine) => !!(g.home.rank || g.away.rank)
  const top25 = games.filter(ranked)
  const others = games.filter((g) => !ranked(g))
  const conferences = world.data?.conferences ?? []
  const own = conferences.find((c) => c.teams.some((t) => t.key === mine))?.key ?? null

  if (board.error && !data) return <QueryProblem error={board.error} onRetry={() => void board.refetch()} />
  return (
    <Stack gap="md">
      <div className="cc-section-head">
        <Title order={2}>Scoreboard</Title>
        <SeasonPicker value={search.season} onChange={(season) => void navigate({ search: (s) => ({ ...s, season, week: undefined }), replace: true })} />
      </div>
      <LeagueSwitch league="college" college="/scoreboard" nfl="/nfl" />
      {!data ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          <WeekPicker
            options={data.weeks.map((w) => ({ value: w.week, label: `${w.label} · ${shortDate(w.date)}${w.played ? '' : ' (to come)'}` }))}
            value={data.week}
            onChange={(week) => void navigate({ search: (s) => ({ ...s, week }), replace: true })}
          />
          {conferences.length > 0 && (
            <ConferencePicker
              conferences={conferences}
              value={conference}
              mine={own}
              onChange={(key) => void navigate({ search: (s) => ({ ...s, conference: key ?? undefined }), replace: true })}
            />
          )}
          <div data-loading={board.isPlaceholderData || undefined} className="cc-board">
            {games.length === 0 && <Text c="dimmed">{data.games.length ? 'No games for this conference this week.' : 'No games this week.'}</Text>}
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
