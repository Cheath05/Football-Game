import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useHallOfFame } from '../api/hooks'
import type { Inductee } from '../api/types'
import HonourRow from '../components/HonourRow'
import PageBack from '../components/PageBack'
import QueryProblem from '../components/QueryProblem'
import { usePageHeader } from '../lib/pageHeader'

// The Hall of Fame (M9): players inducted once their college careers end, for their awards,
// All-America teams and career stats, and head coaches for their wins and titles. The user's own
// coach's case, against the bar.
export default function HallOfFamePage() {
  usePageHeader('Hall of Fame', '/history')
  const hall = useHallOfFame()
  if (hall.error) return <QueryProblem error={hall.error} onRetry={() => void hall.refetch()} />
  const h = hall.data
  if (!h) return <Skeleton h={480} radius="lg" />
  const you = h.your_coach
  return (
    <Stack gap="lg" className="cc-honours">
      <PageBack parent="/history" />
      <div className="cc-section-head">
        <Title order={2}>Hall of Fame</Title>
        <Link to="/alumni" className="cc-alumni-link">
          Your alumni
        </Link>
      </div>
      {you && (
        <section className="cc-stat-section cc-hall-case" aria-labelledby="hall-you">
          <h3 className="cc-stat-title" id="hall-you">
            Coach {you.name}
          </h3>
          <Text size="sm">{you.inducted ? 'In the Hall of Fame.' : `Your case so far: ${you.summary}.`}</Text>
          <div className="cc-bar cc-hall-bar" role="img" aria-label={`${you.score} of the ${you.bar} points the Hall needs`}>
            <span className="cc-bar-fill" style={{ width: `${Math.min(100, (you.score / you.bar) * 100)}%`, background: you.inducted ? 'var(--cc-good)' : 'var(--cc-accent)' }} />
          </div>
          <Text size="xs" c="dimmed">
            {you.score.toFixed(1)} of {you.bar} points: wins, conference titles, playoffs and national titles count.
          </Text>
        </section>
      )}
      <Inductees title="Players" list={h.players} empty="No players yet: a class is inducted as each season rolls over." />
      <Inductees title="Coaches" list={h.coaches} empty="No coaches yet: head coaches go in when they retire, with the record to show for it." />
    </Stack>
  )
}

function Inductees({ title, list, empty }: { title: string; list: Inductee[]; empty: string }) {
  const years = [...new Set(list.map((i) => i.year))]
  return (
    <section className="cc-stat-section" aria-labelledby={`hall-${title}`}>
      <h3 className="cc-stat-title" id={`hall-${title}`}>
        {title}
      </h3>
      {list.length === 0 ? (
        <p className="cc-stat-empty">{empty}</p>
      ) : (
        years.map((y) => (
          <div key={y} className="cc-hall-class">
            <div className="cc-label">Class of {y}</div>
            <ul className="cc-honours-list" aria-label={`${title}, class of ${y}`}>
              {list
                .filter((i) => i.year === y)
                .map((i) => (
                  <li key={`${i.kind}-${i.id}`}>
                    <HonourRow
                      player={i.kind === 'player' && i.id !== null ? { id: i.id, name: i.name, position: i.position ?? '' } : null}
                      name={i.kind === 'coach' ? i.name : undefined}
                      team={i.team}
                      line={i.summary}
                    />
                  </li>
                ))}
            </ul>
          </div>
        ))
      )}
    </section>
  )
}
