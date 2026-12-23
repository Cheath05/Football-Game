import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { useCoach } from '../api/coach'
import { useHistory, usePostseason } from '../api/hooks'
import { useNflPlayoffs } from '../api/nfl'
import type { ConferenceChampion, HistoryOut, ProgramSummary, TeamBrief } from '../api/types'
import CoachHistory from '../components/CoachHistory'
import QueryProblem from '../components/QueryProblem'
import TeamCell from '../components/TeamCell'
import TeamCrest from '../components/TeamCrest'
import TeamSeasons, { TrophyGlyph } from '../components/TeamSeasons'
import TrophiesSection from '../components/Trophies'
import { briefColors } from '../lib/games'
import { useLeague } from '../lib/league'
import { usePageHeader } from '../lib/pageHeader'

const HONOURS = [
  { to: '/awards', title: 'Awards', about: 'The Heisman, every national award, All-Americans' },
  { to: '/leaders', title: 'Leaders', about: 'The FBS’s stat leaders and the weekly Heisman watch' },
  { to: '/draft', title: 'NFL Draft', about: 'Every pick, and your school’s draft history' },
  { to: '/records', title: 'Records', about: 'Single-game, season and career, yours and the FBS’s' },
  { to: '/hall-of-fame', title: 'Hall of Fame', about: 'The greats, players and coaches' },
  { to: '/alumni', title: 'Alumni', about: 'Everyone who has played for you, and your favourites' },
] as const

// The career's history: the honours (M9: awards, the draft, records, the Hall of Fame), every finished
// season's national and FCS champions and the champion of the user's conference (a season opens to
// every conference champion), and the user's program: its totals, then its seasons, the conference
// titles marked with a trophy.
export default function HistoryPage() {
  usePageHeader('History')
  const league = useLeague()
  return league === 'nfl' ? <NflHistory /> : <CollegeHistory />
}

const NFL_HONOURS = [
  { to: '/nfl/awards', title: 'NFL awards', about: 'The MVP, the other honors and the All-Pro teams' },
  { to: '/nfl/draft', title: 'NFL Draft', about: 'Every pick of every draft' },
  { to: '/nfl/former', title: 'Your players', about: 'The pros from the schools you coached' },
  { to: '/awards', title: 'College awards', about: 'The Heisman, every national award, All-Americans' },
  { to: '/records', title: 'College records', about: 'Single-game, season and career' },
  { to: '/hall-of-fame', title: 'Hall of Fame', about: 'College football’s greats, players and coaches' },
] as const

/** An NFL user's history (docs/NFL.md, N4a): his seasons in both leagues (as the Coach page has
 * them), every Super Bowl, and college football's champions. */
function NflHistory() {
  const history = useHistory()
  const playoffs = useNflPlayoffs()
  const coach = useCoach()
  if (history.error) return <QueryProblem error={history.error} onRetry={() => void history.refetch()} />
  const h = history.data
  const mine = coach.data?.team
  return (
    <Stack gap="lg">
      <Title order={2}>History</Title>
      <nav className="cc-honours-nav" aria-label="Honours">
        {NFL_HONOURS.map((x) => (
          <Link key={x.to} to={x.to} className="cc-honours-link">
            <span className="cc-honours-link-title">{x.title}</span>
            <span className="cc-honours-link-about">{x.about}</span>
          </Link>
        ))}
      </nav>
      {coach.data && <CoachHistory coach={coach.data} />}
      <section className="cc-stat-section" aria-labelledby="history-bowls">
        <h3 className="cc-stat-title" id="history-bowls">
          Super Bowls
        </h3>
        {!playoffs.data ? (
          <Skeleton h={80} radius="lg" />
        ) : playoffs.data.history.length === 0 ? (
          <p className="cc-stat-empty">No Super Bowl has been played yet: the first is in February.</p>
        ) : (
          <ul className="cc-nfl-seeds">
            {playoffs.data.history.map((b) => (
              <li key={b.season} data-mine={b.champion.key === mine || undefined}>
                <span className="cc-nfl-seed">{b.season}</span>
                <TeamCell team={b.champion} rank={null} />
                <Link className="cc-nfl-link" to="/nfl/games/$id" params={{ id: String(b.game_id) }}>
                  {b.score}
                </Link>
                <span className="cc-dim">over the {b.runner_up.nickname}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="cc-stat-section" aria-labelledby="history-college">
        <h3 className="cc-stat-title" id="history-college">
          College champions
        </h3>
        {!h ? (
          <Skeleton h={80} radius="lg" />
        ) : h.champions.length === 0 ? (
          <p className="cc-stat-empty">No college season has finished yet.</p>
        ) : (
          <div className="cc-history">
            {h.champions.map((c) => (
              <SeasonChampions key={c.season} season={c.season} national={c.national} fcs={c.fcs} conference={null} />
            ))}
          </div>
        )}
      </section>
    </Stack>
  )
}

function CollegeHistory() {
  const history = useHistory()
  if (history.error) return <QueryProblem error={history.error} onRetry={() => void history.refetch()} />
  const h = history.data
  if (!h) return <Skeleton h={360} radius="lg" />
  return (
    <Stack gap="lg">
      <Title order={2}>History</Title>
      <nav className="cc-honours-nav" aria-label="Honours">
        {HONOURS.map((h) => (
          <Link key={h.to} to={h.to} className="cc-honours-link">
            <span className="cc-honours-link-title">{h.title}</span>
            <span className="cc-honours-link-about">{h.about}</span>
          </Link>
        ))}
      </nav>
      <section className="cc-stat-section" aria-labelledby="history-champions">
        <h3 className="cc-stat-title" id="history-champions">
          Champions
        </h3>
        {h.champions.length === 0 ? (
          <p className="cc-stat-empty">No season has finished yet: the first champion is crowned after the playoff.</p>
        ) : (
          <div className="cc-history">
            {h.champions.map((c) => (
              <SeasonChampions key={c.season} season={c.season} national={c.national} fcs={c.fcs} conference={yourConference(h, c.season, c.conferences)} />
            ))}
          </div>
        )}
      </section>
      {h.summary && h.summary.seasons > 0 && <Summary school={h.team.school} summary={h.summary} />}
      <TrophiesSection />
      <TeamSeasons seasons={h.seasons} title={`${h.team.school}: your seasons`} />
    </Stack>
  )
}

function Champ({ label, team }: { label: string; team: TeamBrief | null }) {
  return (
    <span className="cc-history-champ">
      <span className="cc-label">{label}</span>
      {team ? (
        <span className="cc-history-team">
          <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={26} />
          {team.school}
        </span>
      ) : (
        <span className="cc-dim">–</span>
      )}
    </span>
  )
}

/** The champion of the conference the user's team played in that season (else his latest one's). */
function yourConference(h: HistoryOut, season: number, list: ConferenceChampion[] | undefined): ConferenceChampion | null {
  if (!list?.length) return null
  const played = h.seasons.find((s) => s.season === season) ?? h.seasons[0]
  if (!played) return null
  const found = list.find((c) => c.name === played.conference_name)
  return found ? { ...found, name: played.conference ?? found.name } : null
}

/** The user's program over the career: its record and its honours, conference titles first. */
function Summary({ school, summary: s }: { school: string; summary: ProgramSummary }) {
  const tiles = [
    { label: 'Conference titles', value: s.conference_titles, trophy: s.conference_titles > 0 },
    { label: 'Title games', value: s.title_games },
    { label: 'Record', value: `${s.wins}-${s.losses}` },
    { label: 'Playoffs', value: s.playoffs },
    { label: 'Bowl wins', value: s.bowl_wins },
    { label: 'National titles', value: s.national_titles, trophy: s.national_titles > 0 },
  ]
  const titles = `${s.conference_titles} conference title${s.conference_titles === 1 ? '' : 's'}`
  return (
    <section className="cc-stat-section" aria-labelledby="history-program">
      <h3 className="cc-stat-title" id="history-program">
        {school}: your program
      </h3>
      <p className="cc-stat-note">
        {s.seasons} season{s.seasons === 1 ? '' : 's'}, {titles}
      </p>
      <div className="cc-program-tiles" role="list" aria-label="Your program">
        {tiles.map((t) => (
          <div key={t.label} className="cc-program-tile" role="listitem" data-trophy={t.trophy || undefined}>
            <span className="cc-label">{t.label}</span>
            <span className="cc-program-value cc-num">
              {t.trophy && <TrophyGlyph />}
              {t.value}
            </span>
          </div>
        ))}
      </div>
    </section>
  )
}

/** A season's champions, opening to every conference champion (read when opened). */
function SeasonChampions({ season, national, fcs, conference }: { season: number; national: TeamBrief | null; fcs: TeamBrief | null; conference: ConferenceChampion | null }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="cc-fold cc-history-season" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <span className="cc-history-year">{season}</span>
        <Champ label="National" team={national} />
        <Champ label="FCS" team={fcs} />
        {conference && <Champ label={conference.name} team={conference.team} />}
      </summary>
      {open && <Conferences season={season} />}
      {open && (
        <Link to="/postseason" search={{ season }} className="cc-text-link cc-history-link">
          The {season} postseason ›
        </Link>
      )}
    </details>
  )
}

function Conferences({ season }: { season: number }) {
  const post = usePostseason(season)
  if (!post.data) return <Skeleton h={80} m="sm" />
  const list = post.data.champions.conferences
  if (!list.length) return <Text size="sm" c="dimmed" p="sm">No conference champions recorded.</Text>
  return (
    <ul className="cc-champs">
      {list.map((c) => (
        <li key={c.conference}>
          <TeamCrest abbr={c.team.abbr} colors={briefColors(c.team)} size={26} />
          <span className="cc-champs-team">{c.team.school}</span>
          <span className="cc-dim">{c.name}</span>
        </li>
      ))}
    </ul>
  )
}
