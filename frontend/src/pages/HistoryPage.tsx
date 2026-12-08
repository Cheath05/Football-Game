import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { useHistory, usePostseason } from '../api/hooks'
import type { TeamBrief } from '../api/types'
import QueryProblem from '../components/QueryProblem'
import TeamCrest from '../components/TeamCrest'
import TeamSeasons from '../components/TeamSeasons'
import { briefColors } from '../lib/games'
import { usePageHeader } from '../lib/pageHeader'

const HONOURS = [
  { to: '/awards', title: 'Awards', about: 'The Heisman, every national award, All-Americans' },
  { to: '/draft', title: 'NFL Draft', about: 'Every pick, and your school’s draft history' },
  { to: '/records', title: 'Records', about: 'Single-game, season and career, yours and the FBS’s' },
  { to: '/hall-of-fame', title: 'Hall of Fame', about: 'The greats, players and coaches' },
] as const

// The career's history: the honours (M9: awards, the draft, records, the Hall of Fame), every finished season's national and FCS champions (a season opens to its
// conference champions), and the player's own seasons.
export default function HistoryPage() {
  usePageHeader('History')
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
              <SeasonChampions key={c.season} season={c.season} national={c.national} fcs={c.fcs} />
            ))}
          </div>
        )}
      </section>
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

/** A season's champions, opening to its conference champions (read when opened). */
function SeasonChampions({ season, national, fcs }: { season: number; national: TeamBrief | null; fcs: TeamBrief | null }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="cc-fold cc-history-season" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <span className="cc-history-year">{season}</span>
        <Champ label="National" team={national} />
        <Champ label="FCS" team={fcs} />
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
