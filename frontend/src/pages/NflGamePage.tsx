import { Skeleton, Stack, Text } from '@mantine/core'
import { useNavigate, useParams, useSearch } from '@tanstack/react-router'

import { ApiError } from '../api/client'
import { useCareer } from '../api/hooks'
import { useNflGame } from '../api/nfl'
import GameReportView from '../components/game/GameReportView'
import GameSummaryCard from '../components/GameSummaryCard'
import PageBack from '../components/PageBack'
import WatchButton from '../components/WatchButton'
import QueryProblem from '../components/QueryProblem'
import { careerTeam } from '../lib/career'
import { careerLeague } from '../lib/league'
import { placeName } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'
import { NotFoundPage } from './NotFoundPage'

const noPlaybook = (_kind: 'offense' | 'defense', key: string) => key

// An NFL game's box score: the college game page's report (scoreboard, team stats, player lines),
// rebuilt from the stored box score, with no plays, drives or scoring; and the game to watch again,
// when the engine played it.
export default function NflGamePage() {
  const { id } = useParams({ from: '/nfl/games/$id' })
  const search = useSearch({ from: '/nfl/games/$id' })
  const navigate = useNavigate({ from: '/nfl/games/$id' })
  const gameId = Number(id)
  const game = useNflGame(gameId)
  const report = game.data
  const team = useCareer().data
  const club = team && careerLeague(team.meta) === 'nfl' ? careerTeam(team.meta) : null
  const mine = !!report && !!club && (report.home.key === club || report.away.key === club) // his own keeps its whole report
  const parent = mine ? '/schedule' : '/nfl'
  usePageHeader(report ? `${placeName(report.away)} at ${placeName(report.home)}` : null, parent)

  if (!Number.isInteger(gameId) || gameId <= 0) return <NotFoundPage />
  if (game.error) {
    if (game.error instanceof ApiError && game.error.answered && (game.error.status === 404 || game.error.status === 409)) {
      return (
        <Stack gap="md">
          <PageBack parent="/nfl" />
          <Text c="dimmed">This NFL game hasn’t been played, or isn’t in this career.</Text>
        </Stack>
      )
    }
    return <QueryProblem error={game.error} onRetry={() => void game.refetch()} />
  }
  return (
    <Stack gap="md">
      <PageBack parent={parent} />
      {!report ? (
        <>
          <Skeleton h={150} radius="lg" />
          <Skeleton h={400} radius="lg" />
        </>
      ) : (
        <GameReportView
          report={report}
          tab={search.tab ?? 'box'}
          onTab={(tab) =>
            void navigate({
              search: (prev) => ({
                ...prev,
                tab: tab === 'box' ? undefined : tab,
              }),
              replace: true,
            })
          }
          side={search.side ?? 'away'}
          onSide={(side) =>
            void navigate({
              search: (prev) => ({
                ...prev,
                side: side === 'away' ? undefined : side,
              }),
              replace: true,
            })
          }
          playbookName={noPlaybook}
          boxNote={report.plays.length ? undefined : report.watchable ? 'The box score only: watch it again for the play-by-play, drives and scoring.' : (report.watch_note ?? undefined)}
          actions={
            mine || report.watchable ? (
              <>
                {mine && <GameSummaryCard gameId={gameId} />}
                {report.watchable && (
                  <div className="cc-game-buttons">
                    <WatchButton request={{ league: 'nfl', replay: gameId }} label="Watch again" variant="default" />
                  </div>
                )}
              </>
            ) : undefined
          }
        />
      )}
    </Stack>
  )
}
