import { Text, Title } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useNflHome, type NflHomeOut } from '../api/nflHome'
import { useClubBooks } from '../api/nflFront'
import type { DashboardOut } from '../api/types'
import { useDevice } from '../lib/device'
import { longDate } from '../lib/format'
import { briefColors, matchup, shortDate } from '../lib/games'
import { weekName } from '../lib/league'
import { clubName, dollars, placeName, powerMove } from '../lib/nfl'
import { bannerColors } from '../lib/teamColors'
import AroundNflCard from './AroundNflCard'
import CoachCard from './CoachCard'
import ContinueButton from './ContinueButton'
import GameCard from './GameCard'
import GameDayCard from './GameDayCard'
import { HeismanWatch, PracticeCard, SimToGameWeek, WatchOrSim } from './HomeBits'
import NewsSections from './NewsSections'
import NflDivisionTable from './NflDivisionTable'
import ScoutingReport from './ScoutingReport'
import TeamCell from './TeamCell'
import TeamCrest from './TeamCrest'
import TodoCard from './TodoCard'

const PHASES: Record<string, string> = { preseason: 'Preseason', regular: 'Regular season', postseason: 'Playoffs', offseason: 'Offseason' }

/** Home for a user who coaches in the NFL (docs/NFL.md, N4a): his club and where it stands; game day
 * or the big Continue; what needs him; the next and the last game; his division, the owner's view
 * of him, the injury report and the leaders; the news; and college football, folded away. */
export default function NflHome({ d }: { d: DashboardOut }) {
  const home = useNflHome().data
  const mine = d.career.team
  const gameDay = !!d.game_day && !!d.next_game
  const playing = d.career.phase === 'regular' || d.career.phase === 'postseason'
  const working = d.career.phase !== 'offseason'
  return (
    <div className="cc-home" data-league="nfl">
      <Banner d={d} home={home} />
      {gameDay && d.next_game && <GameDayCard game={d.next_game} mine={mine} />}
      <div className="cc-home-continue">
        <ContinueButton hero detail={nextStep(d, home)} />
      </div>
      <TodoCard />
      <CoachCard />
      <div className="cc-home-games">
        {!gameDay && (working || d.next_game) && (
          <section className="cc-stat-section" aria-labelledby="home-next">
            <h3 className="cc-stat-title" id="home-next">
              Next game
            </h3>
            {d.next_game ? <GameCard game={d.next_game} mine={mine} title={d.next_game.name ?? undefined} /> : <p className="cc-stat-empty">{noGame(d, home)}</p>}
            {d.next_game && playing && (d.next_game.week === d.career.week ? <WatchOrSim game={d.next_game} /> : <SimToGameWeek />)}
            {d.next_game && playing && d.next_game.week === d.career.week && <ScoutingReport gameId={d.next_game.game_id} />}
          </section>
        )}
        <section className="cc-stat-section" aria-labelledby="home-last">
          <h3 className="cc-stat-title" id="home-last">
            Last game
          </h3>
          {d.last_game ? <GameCard game={d.last_game} mine={mine} title={d.last_game.name ?? undefined} /> : <p className="cc-stat-empty">No games played yet.</p>}
        </section>
      </div>
      {home && (
        <div className="cc-home-grid">
          <div>
            <NflDivisionTable name={home.division.name} rows={home.division.rows} mine={mine} full={false} />
            <Link to="/nfl/standings" search={home.team.conference === 'nfc' ? { conference: 'nfc' } : {}} className="cc-text-link">
              Standings and the playoff picture ›
            </Link>
          </div>
          <KeyDates home={home} />
        </div>
      )}
      {working && <PracticeCard />}
      {home && (
        <div className="cc-home-grid">
          <Injuries home={home} />
          <Leaders home={home} />
        </div>
      )}
      <FrontOffice club={mine} />
      <AroundNflCard />
      <section className="cc-stat-section" aria-labelledby="home-news">
        <h3 className="cc-stat-title" id="home-news">
          News
        </h3>
        <NewsSections items={d.news} />
      </section>
      <CollegeFootball d={d} />
    </div>
  )
}

/** What Continue does next, under its label. */
function nextStep(d: DashboardOut, home: NflHomeOut | undefined): string | null {
  const { phase, week } = d.career
  if (d.game_day && d.next_game) return 'Sims your game, then the rest of the day'
  if (phase === 'preseason') return 'To the first week of the season'
  if (phase === 'offseason') return home?.key_dates[0] && home.key_dates[0].key !== 'rollover' ? `Next: ${home.key_dates[0].label}` : `To the ${d.career.season + 1} season`
  if (week !== null && phase === 'regular' && d.last_game?.week === week) {
    const next = d.next_game ? matchup(d.next_game, d.career.team) : null
    return `The rest of ${weekName(week, 'nfl')}${next ? `, then ${next.where} ${placeName(next.them)}` : ''}`
  }
  const m = d.next_game && d.next_game.week === week ? matchup(d.next_game, d.career.team) : null
  if (m && week !== null) return `${weekName(week, 'nfl')} · ${m.where} ${placeName(m.them)}`
  return phase === 'postseason' ? 'The playoffs go on' : week === null ? null : `${weekName(week, 'nfl')} · your bye week`
}

function noGame(d: DashboardOut, home: NflHomeOut | undefined): string {
  if (d.career.phase !== 'postseason') return home?.seed && home.weeks_played >= 18 ? 'The playoff field is set once the week is done.' : 'No more games this season.'
  const lost = d.last_game && d.last_game.kind === 'playoff'
  return home?.seed === 1 && !lost ? 'The first-round bye: your next game is in the Divisional Round.' : home?.seed && !lost ? 'Your next opponent is set once this round is done.' : 'Your season is over.'
}

/** The club in its colours: its record, place, and where it ranks. */
function Banner({ d, home }: { d: DashboardOut; home: NflHomeOut | undefined }) {
  const { phone } = useDevice()
  const team = d.team
  const colors = bannerColors(briefColors(team))
  const tiles: [string, string][] = [
    ['Power', home?.power ? String(home.power.rank) : '–'],
    ['Seed', home?.seed ? String(home.seed) : '–'],
    ['OVR', team.overall === null ? '–' : String(team.overall)],
  ]
  const clinch = home?.clinched === 'division' ? 'Division champions' : home?.clinched === 'playoffs' ? 'In the playoffs' : null
  const move = home?.power ? powerMove(home.power.rank, home.power.previous) : ''
  return (
    <section
      className="cc-team-banner cc-home-banner"
      aria-label={clubName(team)}
      style={{ background: colors.background, color: colors.ink, textShadow: colors.shadow, boxShadow: `inset 0 -6px 0 ${colors.stripe}` }}
    >
      <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={phone ? 64 : 88} />
      <div className="cc-team-banner-text">
        <div className="cc-team-banner-eyebrow" style={{ color: colors.dim }}>
          {d.career.season} · {PHASES[d.career.phase]} · {longDate(d.career.game_date)}
        </div>
        <Title order={2} className="cc-team-banner-school">
          {team.school}
        </Title>
        <div className="cc-team-banner-nickname">{team.nickname}</div>
        <div className="cc-home-record">
          <span className="cc-home-record-value">{team.record}</span>
          <span style={{ color: colors.dim }}>{home?.place ?? `${team.conference_record} in the division`}</span>
        </div>
        <div className="cc-team-banner-where" style={{ color: colors.dim }}>
          Coach and GM {d.career.coach}
          {clinch && ` · ${clinch}`}
          {move && ` · power ${move}`}
        </div>
      </div>
      <dl className="cc-home-ranks">
        {tiles.map(([label, value]) => (
          <div key={label} className="cc-home-rank" title={label === 'Seed' && home && !home.seeds_final ? 'If the season ended today' : undefined}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

/** The days ahead: his bye, the deadlines, the playoffs, the draft. */
function KeyDates({ home }: { home: NflHomeOut }) {
  if (home.key_dates.length === 0) return null
  return (
    <section className="cc-stat-section" aria-labelledby="home-dates">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="home-dates">
          The days ahead
        </h3>
        <Link to="/calendar" className="cc-text-link">
          Calendar ›
        </Link>
      </div>
      <dl className="cc-kv">
        {home.phase === 'regular' && home.bye_week !== null && home.week !== null && home.bye_week >= home.week && (
          <div>
            <dt>Your bye</dt>
            <dd>Week {home.bye_week}</dd>
          </div>
        )}
        {home.key_dates.map((k) => (
          <div key={k.key}>
            <dt>{k.label}</dt>
            <dd>{shortDate(k.start)}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function Injuries({ home }: { home: NflHomeOut }) {
  return (
    <section className="cc-stat-section" aria-labelledby="home-injuries">
      <h3 className="cc-stat-title" id="home-injuries">
        Injury report
      </h3>
      {home.injuries.length === 0 ? (
        <p className="cc-stat-empty">Everyone is healthy.</p>
      ) : (
        <ul className="cc-nfl-seeds">
          {home.injuries.slice(0, 8).map((i) => (
            <li key={i.player.id}>
              <span className="cc-dim">{i.player.position}</span>
              <Link className="cc-nfl-link" to="/players/$id" params={{ id: String(i.player.id) }}>
                {i.player.name}
              </Link>
              <span className="cc-injury">
                {i.injury ? `${i.injury}, ` : ''}out {i.injury_weeks} {i.injury_weeks === 1 ? 'game' : 'games'}
              </span>
            </li>
          ))}
        </ul>
      )}
      {home.injuries.length > 8 && <p className="cc-stat-note">And {home.injuries.length - 8} more on the Roster page.</p>}
    </section>
  )
}

function Leaders({ home }: { home: NflHomeOut }) {
  if (home.leaders.length === 0) return null
  return (
    <section className="cc-stat-section" aria-labelledby="home-leaders">
      <h3 className="cc-stat-title" id="home-leaders">
        Leaders
      </h3>
      <ul className="cc-nfl-seeds cc-home-leaders">
        {home.leaders.map((l) => (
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
  )
}

/** The books in a line, and the way to the front office. */
function FrontOffice({ club }: { club: string }) {
  const b = useClubBooks(club).data
  if (!b) return null
  return (
    <section className="cc-stat-section" aria-labelledby="home-office">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="home-office">
          Front office
        </h3>
        <Link to="/nfl/office" className="cc-text-link">
          Open ›
        </Link>
      </div>
      <dl className="cc-kv">
        <div>
          <dt>Cap room, {b.season}</dt>
          <dd>{dollars(b.cap.room)}</dd>
        </div>
        <div>
          <dt>Roster</dt>
          <dd>
            {b.roster.active} of {b.roster.limit}
          </dd>
        </div>
      </dl>
    </section>
  )
}

/** College football while he is in the NFL: the top ten and the Heisman watch, a tap away. */
function CollegeFootball({ d }: { d: DashboardOut }) {
  const lead = d.top25[0]
  return (
    <details className="cc-stat-section cc-nfl-around">
      <summary>
        Around college football <span className="cc-dim">&nbsp;· {lead ? `No. 1 ${lead.school} (${lead.record})` : 'no poll yet'}</span>
      </summary>
      <div className="cc-board">
        {d.top25.length > 0 && (
          <ol className="cc-top25" aria-label="AP top 10">
            {d.top25.slice(0, 10).map((t) => (
              <li key={t.key} className="cc-top25-row">
                <span className="cc-top25-rank">{t.rank}</span>
                <TeamCell team={t} rank={null} />
                <Text component="span" size="sm" c="dimmed" className="cc-top25-record">
                  {t.record}
                </Text>
              </li>
            ))}
          </ol>
        )}
        <HeismanWatch mine="" />
        <p className="cc-stat-note">
          <Link className="cc-nfl-link" to="/scoreboard">Scores</Link> · <Link className="cc-nfl-link" to="/standings">Standings</Link> · <Link className="cc-nfl-link" to="/rankings">Rankings</Link> · <Link className="cc-nfl-link" to="/postseason">Playoff</Link>
        </p>
      </div>
    </details>
  )
}
