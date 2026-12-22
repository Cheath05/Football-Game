import { Button, NativeSelect, Skeleton, Text, Title } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useDashboard, useHeismanWatch, usePostseason, usePractice, useSetPractice } from '../api/hooks'
import type { DashboardOut, GameLine, RankedTeam } from '../api/types'
import AroundNflCard from '../components/AroundNflCard'
import CoachCard from '../components/CoachCard'
import ContinueButton from '../components/ContinueButton'
import WatchButton from '../components/WatchButton'
import { useContinue } from '../lib/advance'
import { noNextGame, postseasonStatus } from '../lib/weekly'
import GameCard from '../components/GameCard'
import GameDayCard from '../components/GameDayCard'
import HonourRow from '../components/HonourRow'
import NewsSections from '../components/NewsSections'
import QueryProblem from '../components/QueryProblem'
import ScoutingReport from '../components/ScoutingReport'
import StandingsTable from '../components/StandingsTable'
import TeamCell from '../components/TeamCell'
import TeamCrest from '../components/TeamCrest'
import TodoCard from '../components/TodoCard'
import { useDevice } from '../lib/device'
import { longDate } from '../lib/format'
import { briefColors, matchup, rankPrefix, weekLabel } from '../lib/games'
import { practiceEffects } from '../lib/management'
import { usePageHeader } from '../lib/pageHeader'
import { bannerColors } from '../lib/teamColors'

const TOP = 10 // the AP poll's teams shown before "Show all"

// The career's home: the team, its record and ranks; the big Continue; the next and the last game;
// the conference standings, the AP top 25 and the news.
export default function HomePage() {
  usePageHeader('Home')
  const dashboard = useDashboard()
  const [allTop25, setAllTop25] = useState(false)

  if (dashboard.error) return <QueryProblem error={dashboard.error} onRetry={() => void dashboard.refetch()} />
  const d = dashboard.data
  if (!d) {
    return (
      <div className="cc-home">
        <Skeleton h={150} radius="lg" />
        <Skeleton h={72} radius="xl" />
        <Skeleton h={160} radius="lg" />
      </div>
    )
  }
  const mine = d.career.team
  const top25 = allTop25 ? d.top25 : d.top25.slice(0, TOP)
  const gameDay = !!d.game_day && !!d.next_game
  return (
    <div className="cc-home">
      <TeamHeader d={d} />
      {gameDay && d.next_game && <GameDayCard game={d.next_game} mine={mine} />}
      <div className="cc-home-continue">
        <ContinueButton hero detail={nextStep(d)} />
      </div>
      <TodoCard />
      {(d.career.phase === 'postseason' || d.career.phase === 'offseason') && <PostseasonCard team={mine} />}
      <CoachCard />
      {d.career.phase !== 'offseason' && <PracticeCard />}
      <HeismanWatch mine={mine} />
      <div className="cc-home-games">
        {!gameDay && (
          <section className="cc-stat-section" aria-labelledby="home-next">
            <h3 className="cc-stat-title" id="home-next">
              Next game
            </h3>
            {d.next_game ? <GameCard game={d.next_game} mine={mine} /> : <NoNextGame phase={d.career.phase} />}
            {d.next_game && (d.career.phase === 'regular' || d.career.phase === 'postseason') && (d.next_game.week === d.career.week ? <WatchOrSim gameId={d.next_game.game_id} /> : <SimToGameWeek />)}
            {d.next_game && (d.career.phase === 'regular' || d.career.phase === 'postseason') && d.next_game.week === d.career.week && <ScoutingReport gameId={d.next_game.game_id} />}
          </section>
        )}
        <section className="cc-stat-section" aria-labelledby="home-last">
          <h3 className="cc-stat-title" id="home-last">
            Last game
          </h3>
          {d.last_game ? <GameCard game={d.last_game} mine={mine} /> : <p className="cc-stat-empty">No games played yet.</p>}
        </section>
      </div>
      <div className="cc-home-grid">
        <StandingsTable table={d.standings} mine={mine} title={`${d.standings.name} standings`} />
        <section className="cc-stat-section" aria-labelledby="home-top25">
          <h3 className="cc-stat-title" id="home-top25">
            AP Top 25
          </h3>
          {d.top25.length === 0 ? (
            <p className="cc-stat-empty">No poll yet.</p>
          ) : (
            <>
              <ol className="cc-top25">
                {top25.map((team) => (
                  <Top25Row key={team.key} team={team} mine={team.key === mine} />
                ))}
              </ol>
              {d.top25.length > TOP && (
                <Button variant="subtle" color="gray" onClick={() => setAllTop25((all) => !all)} style={{ alignSelf: 'flex-start' }}>
                  {allTop25 ? `Show the top ${TOP}` : `Show all ${d.top25.length}`}
                </Button>
              )}
            </>
          )}
        </section>
      </div>
      <AroundNflCard />
      <section className="cc-stat-section" aria-labelledby="home-news">
        <h3 className="cc-stat-title" id="home-news">
          News
        </h3>
        <NewsSections items={d.news} />
      </section>
    </div>
  )
}

/** What Continue does next, under its label: "Week 1 · vs Montana State". */
function nextStep(d: DashboardOut): string | null {
  const { phase, week } = d.career
  if (d.game_day && d.next_game) return 'Sims your game, then the rest of the day'
  if (phase === 'preseason') return 'Start the season'
  if (phase === 'offseason') return `To the ${d.career.season + 1} preseason`
  if (phase === 'postseason') return d.next_game ? `${d.next_game.name ?? 'Postseason'} next` : 'The postseason'
  if (phase !== 'regular' || week === null) return null
  const game = d.next_game?.week === week ? matchup(d.next_game, d.career.team) : null
  return game ? `${weekLabel(week)} · ${game.where} ${rankPrefix(game.them.rank)}${game.them.school}` : `${weekLabel(week)} · open date`
}

/** The team in its colours: the school, the coach, the record and its ranks. */
function TeamHeader({ d }: { d: DashboardOut }) {
  const { phone } = useDevice()
  const team = d.team
  const colors = bannerColors(briefColors(team))
  const phase = d.career.phase === 'preseason' ? 'Preseason' : d.career.phase === 'regular' ? 'Regular season' : d.career.phase === 'postseason' ? 'Postseason' : 'Offseason'
  const ranks: [string, number | null][] = [
    ['AP', team.ranks.ap],
    ['Coaches', team.ranks.coaches],
    ['CFP', team.ranks.cfp],
  ]
  return (
    <section
      className="cc-team-banner cc-home-banner"
      aria-label={`${team.school} ${team.nickname}`}
      style={{ background: colors.background, color: colors.ink, textShadow: colors.shadow, boxShadow: `inset 0 -6px 0 ${colors.stripe}` }}
    >
      <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={phone ? 64 : 88} />
      <div className="cc-team-banner-text">
        <div className="cc-team-banner-eyebrow" style={{ color: colors.dim }}>
          {d.career.season} · {phase} · {longDate(d.career.game_date)}
        </div>
        <Title order={2} className="cc-team-banner-school">
          {rankPrefix(team.ranks.ap)}
          {team.school}
        </Title>
        <div className="cc-team-banner-nickname">{team.nickname}</div>
        <div className="cc-home-record">
          <span className="cc-home-record-value">{team.record}</span>
          <span style={{ color: colors.dim }}>{team.conference_record} in conference</span>
        </div>
        <div className="cc-team-banner-where" style={{ color: colors.dim }}>
          Coach {d.career.coach}
        </div>
      </div>
      <dl className="cc-home-ranks">
        {ranks.map(([poll, rank]) => (
          <div key={poll} className="cc-home-rank">
            <dt>{poll}</dt>
            <dd>{rank ?? '–'}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function Top25Row({ team, mine }: { team: RankedTeam; mine: boolean }) {
  return (
    <li className="cc-top25-row" data-mine={mine || undefined}>
      <span className="cc-top25-rank">{team.rank}</span>
      <TeamCell team={team} rank={null} />
      <Text component="span" size="sm" c="dimmed" className="cc-top25-record">
        {team.record}
      </Text>
    </li>
  )
}

/** The coming game: watch it live, or sim to it (and through it) at once. */
function WatchOrSim({ gameId }: { gameId: number }) {
  const { run, pending } = useContinue()
  return (
    <div className="cc-game-buttons">
      <WatchButton request={{ game_id: gameId }} />
      <Button size="md" variant="default" loading={pending} onClick={() => run('user_game')}>
        Sim
      </Button>
    </div>
  )
}

/** The user's next game is in a later week (a bye first): Continue goes on to its game day (only the
 * coming week's game can be watched live). */
function SimToGameWeek() {
  const { run, pending } = useContinue()
  return (
    <div className="cc-game-buttons">
      <Button size="md" variant="default" loading={pending} onClick={() => run('week')}>
        Continue to game day
      </Button>
    </div>
  )
}

/** No next game: the season is over, or its postseason isn't set yet. */
function NoNextGame({ phase }: { phase: string }) {
  const post = usePostseason() // shared with the postseason card above
  const text = noNextGame(phase, post.data)
  return text === null ? null : <p className="cc-stat-empty">{text}</p>
}

/** In the postseason and offseason: where the player's team is in it (a playoff seed, its title
 * game, its bowl or its playoff games), and the way to the whole postseason. */
function PostseasonCard({ team }: { team: string }) {
  const post = usePostseason()
  const p = post.data
  if (!p) return null
  const mine = (g: GameLine | null | undefined) => !!g && (g.home.key === team || g.away.key === team)
  const cfpGames = (p.cfp?.rounds ?? []).flatMap((r) => r.games.map((g) => g.game)).filter(mine) as GameLine[]
  const games = [...p.title_games.filter(mine), ...cfpGames, ...p.bowls.filter(mine)].sort((a, b) => a.date.localeCompare(b.date))
  const seed = p.cfp?.field.find((f) => f.team.key === team)
  const status = postseasonStatus(p, team, games, seed)
  return (
    <section className="cc-stat-section" aria-labelledby="home-post">
      <h3 className="cc-stat-title" id="home-post">
        {p.season} postseason
      </h3>
      <Text size="sm" fw={600}>
        {status}
      </Text>
      {games.length > 0 && (
        <div className="cc-game-grid">
          {games.map((g) => (
            <GameCard key={g.game_id} game={g} mine={team} title={g.name ?? undefined} />
          ))}
        </div>
      )}
      <Link to="/postseason" className="cc-text-link">
        The whole postseason ›
      </Link>
    </section>
  )
}

/** The week's practice focus (M6): what the team works on before each of its games, and what that
 * does. */
function PracticeCard() {
  const practice = usePractice()
  const set = useSetPractice()
  const p = practice.data
  if (!p) return null
  const focus = (set.isPending ? set.variables : undefined) ?? p.focus
  const chosen = p.options.find((o) => o.key === focus) ?? p.options[0]
  return (
    <section className="cc-stat-section cc-practice" aria-labelledby="home-practice">
      <h3 className="cc-stat-title" id="home-practice">
        Practice
      </h3>
      <NativeSelect
        className="cc-select"
        label="This week’s focus"
        value={focus}
        onChange={(e) => set.mutate(e.currentTarget.value)}
        data={p.options.map((o) => ({ value: o.key, label: o.name }))}
        size="md"
      />
      {chosen && (
        <ul className="cc-practice-effects" aria-label={`${chosen.name}: what it does`}>
          {practiceEffects(chosen).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {set.error && (
        <Text size="sm" c="red" role="alert">
          {errorText(set.error)}
        </Text>
      )}
      <details className="cc-practice-all">
        <summary>What each focus does</summary>
        <dl>
          {p.options.map((o) => (
            <div key={o.key}>
              <dt>{o.name}</dt>
              <dd>{practiceEffects(o).join('. ')}.</dd>
            </div>
          ))}
        </dl>
      </details>
    </section>
  )
}

/** The Heisman watch (M9): the leaders on the season's stats, or the vote once it's in. */
function HeismanWatch({ mine }: { mine: string }) {
  const watch = useHeismanWatch()
  const w = watch.data
  if (!w || w.players.length === 0) return null
  return (
    <section className="cc-stat-section" aria-labelledby="home-heisman">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="home-heisman">
          {w.final ? `${w.season} Heisman vote` : 'Heisman watch'}
        </h3>
        {w.final ? (
          <Link to="/awards" className="cc-text-link">
            All awards ›
          </Link>
        ) : (
          <Link to="/leaders" search={{ view: 'heisman' }} className="cc-text-link">
            Leaders ›
          </Link>
        )}
      </div>
      <ol className="cc-honours-list" aria-label={w.final ? 'Heisman vote' : 'Heisman watch'}>
        {w.players.slice(0, 5).map((p) => (
          <li key={p.rank}>
            <HonourRow lead={p.rank} player={p.player} team={p.team} line={p.reason ?? p.line} mine={p.team?.key === mine} />
          </li>
        ))}
      </ol>
    </section>
  )
}
