import { Skeleton, Stack, Text } from '@mantine/core'
import { useNavigate, useParams, useSearch } from '@tanstack/react-router'
import { useCallback } from 'react'

import { ApiError } from '../api/client'
import { useCareer, useGameReport, usePlaybooks } from '../api/hooks'
import GameReportView from '../components/game/GameReportView'
import GameSummaryCard from '../components/GameSummaryCard'
import PageBack from '../components/PageBack'
import WatchButton from '../components/WatchButton'
import QueryProblem from '../components/QueryProblem'
import { GameTrophy } from '../components/Trophies'
import { careerTeam } from '../lib/career'
import { rankPrefix } from '../lib/games'
import { usePageHeader } from '../lib/pageHeader'
import { NotFoundPage } from './NotFoundPage'

// A game of the season: the exhibition's scoreboard and report, the tab kept in the address. The
// player's own games keep their whole report; any other game's is rebuilt from its box score, with
// no plays, drives or scoring, so those tabs aren't shown.
export default function GamePage() {
  const { id } = useParams({ from: '/games/$id' })
  const search = useSearch({ from: '/games/$id' })
  const navigate = useNavigate({ from: '/games/$id' })
  const gameId = Number(id)
  const game = useGameReport(gameId)
  const catalog = usePlaybooks()
  const report = game.data
  const career = useCareer()
  const team = career.data ? careerTeam(career.data.meta) : null
  const mine = !!report && !!team && (report.home.key === team || report.away.key === team)
  usePageHeader(report ? `${rankPrefix(report.away.rank)}${report.away.school} at ${rankPrefix(report.home.rank)}${report.home.school}` : null, '/schedule')
  const playbookName = useCallback(
    (kind: 'offense' | 'defense', key: string) => catalog.data?.[kind].find((p) => p.key === key)?.name ?? key,
    [catalog.data],
  )

  if (!Number.isInteger(gameId) || gameId <= 0) return <NotFoundPage />
  if (game.error) {
    if (game.error instanceof ApiError && game.error.answered && game.error.status === 404) {
      return (
        <Stack gap="md">
          <PageBack parent="/schedule" />
          <Text c="dimmed">This game hasn’t been played, or isn’t in this career.</Text>
        </Stack>
      )
    }
    return <QueryProblem error={game.error} onRetry={() => void game.refetch()} />
  }
  return (
    <Stack gap="md">
      <PageBack parent="/schedule" />
      {!report ? (
        <>
          <Skeleton h={150} radius="lg" />
          <Skeleton h={90} radius="lg" />
          <Skeleton h={400} radius="lg" />
        </>
      ) : (
        <GameReportView
          report={report}
          tab={search.tab ?? 'box'}
          onTab={(tab) => void navigate({ search: (prev) => ({ ...prev, tab: tab === 'box' ? undefined : tab }), replace: true })}
          side={search.side ?? 'away'}
          onSide={(side) => void navigate({ search: (prev) => ({ ...prev, side: side === 'away' ? undefined : side }), replace: true })}
          playbookName={playbookName}
          actions={
            mine || 'commands' in report ? (
              <>
                <GameTrophy gameId={gameId} />
                {mine && <GameSummaryCard gameId={gameId} />}
                {'commands' in report && (
                  <div className="cc-game-buttons">
                    <WatchButton request={{ replay: gameId }} label="Watch again" variant="default" />
                  </div>
                )}
              </>
            ) : (
              <GameTrophy gameId={gameId} />
            )
          }
        />
      )}
    </Stack>
  )
}
