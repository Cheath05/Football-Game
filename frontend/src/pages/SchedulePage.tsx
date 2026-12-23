import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useMemo } from 'react'

import { useSchedule } from '../api/hooks'
import { type Trophy, trophyOfGame, trophyStatus, useTrophies } from '../api/league'
import type { GameLine } from '../api/types'
import QueryProblem from '../components/QueryProblem'
import SeasonPicker from '../components/SeasonPicker'
import TeamCrest from '../components/TeamCrest'
import { TrophyGlyph } from '../components/TeamSeasons'
import { briefColors, matchup, rankPrefix, resultFor, shortDate, weekLabel } from '../lib/games'
import { gamePath } from '../lib/league'
import { clubName, placeName } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'

type Row = { week: number; game: GameLine } | { week: number; game: null }

// The career team's season, week by week: each opponent (ranked or not, home or away, a rivalry's
// name), and the result once it's played. A played game opens its report; one still to come opens
// the opponent's page. Open dates between games show as such. A past season can be picked (kept in
// the address, so Back from a game returns to it).
export default function SchedulePage() {
  usePageHeader('Schedule')
  const search = useSearch({ from: '/schedule' })
  const navigate = useNavigate({ from: '/schedule' })
  const schedule = useSchedule(undefined, search.season)
  const trophies = useTrophies()
  const rows = useMemo<Row[]>(() => {
    const games = [...(schedule.data?.games ?? [])].sort((a, b) => a.week - b.week || a.date.localeCompare(b.date))
    if (!games.length) return []
    const byWeek = new Set(games.map((g) => g.week))
    const out: Row[] = []
    for (let week = games[0].week; week <= games[games.length - 1].week; week++) {
      if (!byWeek.has(week)) out.push({ week, game: null })
      for (const game of games.filter((g) => g.week === week)) out.push({ week, game })
    }
    return out
  }, [schedule.data])

  if (schedule.error) return <QueryProblem error={schedule.error} onRetry={() => void schedule.refetch()} />
  const data = schedule.data
  return (
    <Stack gap="md">
      <div className="cc-section-head">
        <Title order={2}>Schedule</Title>
        <SeasonPicker value={search.season} onChange={(season) => void navigate({ search: { season }, replace: true })} />
      </div>
      {!data ? (
        <Skeleton h={480} radius="lg" />
      ) : (
        <>
          <Text size="sm" c="dimmed">
            {data.season} · {rankPrefix(data.team.rank)}
            {data.team.level === 'NFL' ? clubName(data.team) : data.team.school} · {data.team.record}
          </Text>
          {rows.length === 0 ? (
            <Text c="dimmed">No games scheduled.</Text>
          ) : (
            <ol className="cc-schedule">
              {rows.map((row, i) => (row.game ? <ScheduleRow key={row.game.game_id} game={row.game} team={data.team.key} trophy={row.game.league === 'nfl' ? undefined : trophyOfGame(trophies.data, row.game.game_id)} /> : <ByeRow key={`bye-${row.week}-${i}`} week={row.week} nfl={data.team.level === 'NFL'} />))}
            </ol>
          )}
        </>
      )}
    </Stack>
  )
}

function ScheduleRow({ game, team, trophy }: { game: GameLine; team: string; trophy?: Trophy }) {
  const m = matchup(game, team)
  if (!m) return null
  const result = resultFor(game, team)
  const notes = [result ? null : m.them.record, game.name, game.league !== 'nfl' && game.conference_game && 'Conference', game.division_game && 'Division', game.neutral && 'Neutral site'].filter(Boolean).join(' · ')
  const prize = trophy ? trophyNote(trophy, game, team) : null
  const body = (
    <>
      <span className="cc-sched-when">
        <span className="cc-sched-week">{game.league === 'nfl' && game.kind !== 'regular' ? 'Playoffs' : weekLabel(game.week)}</span>
        <span className="cc-sched-date">{shortDate(game.date)}</span>
      </span>
      <span className="cc-sched-opp">
        <TeamCrest abbr={m.them.abbr} colors={briefColors(m.them)} size={32} />
        <span className="cc-sched-opp-text">
          <span className="cc-sched-opp-name">
            <span className="cc-sched-where">{m.where}</span> {rankPrefix(m.them.rank)}
            {placeName(m.them)}
          </span>
          {notes && <span className="cc-sched-notes">{notes}</span>}
          {prize && (
            <span className="cc-sched-trophy">
              <TrophyGlyph /> {prize}
            </span>
          )}
        </span>
      </span>
      <span className="cc-sched-result" data-outcome={result?.outcome}>
        {result ? result.text : <ChevronGlyph />}
      </span>
    </>
  )
  const label = `${weekLabel(game.week)}, ${m.where} ${placeName(m.them)}${result ? `, ${result.text}` : ''}`
  return (
    <li>
      {game.status === 'final' ? (
        <Link to={gamePath(game)} params={{ id: String(game.game_id) }} className="cc-sched-row" data-final aria-label={label}>
          {body}
        </Link>
      ) : (
        <Link to="/teams/$key" params={{ key: m.them.key }} className="cc-sched-row" aria-label={label}>
          {body}
        </Link>
      )}
    </li>
  )
}

function ByeRow({ week, nfl }: { week: number; nfl: boolean }) {
  return (
    <li className="cc-sched-row cc-sched-bye">
      <span className="cc-sched-when">
        <span className="cc-sched-week">{weekLabel(week)}</span>
      </span>
      <span className="cc-dim">{nfl ? (week === 19 ? 'First-round bye' : 'Bye') : 'Open date'}</span>
    </li>
  )
}

function ChevronGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ color: 'var(--cc-dim)' }}>
      <path d="m9 5.5 6.5 6.5L9 18.5" />
    </svg>
  )
}

/** A trophy game's line: what was won or lost once played, else who holds it and the series. */
function trophyNote(trophy: Trophy, game: GameLine, team: string): string {
  const met = trophy.meetings.find((m) => m.game_id === game.game_id)
  if (met?.winner) return met.winner === team ? `Won the ${trophy.name}` : `Lost the ${trophy.name}`
  return `${trophy.name} · ${trophyStatus(trophy)}`
}
