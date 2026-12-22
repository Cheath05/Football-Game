import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useFormerPlayers, type FormerPlayer } from '../api/nflFront'
import { NflTabs } from '../components/NflNav'
import QueryProblem from '../components/QueryProblem'
import { clubName, experienceWords } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'
import { ratingColor } from '../lib/players'

// "Your former players in the NFL": the pros who left college from the user's teams, with their
// clubs, stats and honours, and then the schools' other pros.
export default function NflFormerPage() {
  usePageHeader('Your players in the NFL')
  const former = useFormerPlayers()
  const d = former.data
  if (former.error && !d) return <QueryProblem error={former.error} onRetry={() => void former.refetch()} />
  const mine = d?.players.filter((p) => p.yours) ?? []
  const others = d?.players.filter((p) => !p.yours) ?? []
  const schools = d?.schools.map((s) => s.school).join(', ')
  return (
    <Stack gap="md">
      <Title order={2}>Your former players in the NFL</Title>
      <NflTabs />
      {!d ? (
        <Skeleton h={420} radius="lg" />
      ) : (
        <>
          <List title="You coached them" players={mine} empty="Nobody yet: your players who are drafted, or sign as undrafted free agents, show here from July." />
          <List title={`From ${schools} before you`} players={others} empty="Nobody else from there is in the NFL." />
        </>
      )}
    </Stack>
  )
}

function List({ title, players, empty }: { title: string; players: FormerPlayer[]; empty: string }) {
  return (
    <section className="cc-stat-section" aria-label={title}>
      <h3 className="cc-stat-title">
        {title} <span className="cc-dim cc-count">{players.length}</span>
      </h3>
      {players.length === 0 ? (
        <Text size="sm" c="dimmed">
          {empty}
        </Text>
      ) : (
        <ol className="cc-honours-list" aria-label={title}>
          {players.map((p) => (
            <li key={p.player.id}>
              <Link to="/players/$id" params={{ id: String(p.player.id) }} className="cc-honour" data-lead>
                <span className="cc-honour-lead">{p.player.position}</span>
                <span className="cc-num cc-nfl-ovr" style={{ color: ratingColor(p.overall) }} aria-label={`Overall ${p.overall}`}>
                  {p.overall}
                </span>
                <span className="cc-honour-who">
                  <span className="cc-honour-name">{p.player.name}</span>
                  <span className="cc-honour-sub">
                    {[
                      p.team ? clubName(p.team) : p.status === 'retired' ? 'Retired' : 'Free agent',
                      experienceWords(p.years_pro),
                      p.drafted ? `drafted ${p.drafted.year}, pick ${p.drafted.overall}` : null,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                  {p.season_line && (
                    <span className="cc-honour-line">
                      {p.season}: {p.season_line}
                    </span>
                  )}
                  {p.career_line && <span className="cc-honour-line">NFL career: {p.career_line}</span>}
                  {p.honours.length > 0 && (
                    <span className="cc-honour-line cc-nfl-honours">
                      {p.honours.slice(0, 4).join(' · ')}
                      {p.honours.length > 4 && ` · +${p.honours.length - 4} more`}
                    </span>
                  )}
                </span>
              </Link>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
