// Adapted from footsim frontend/src/pages/HallOfFamePage.tsx @124b08b
import { NativeSelect, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { useMemo, useState } from 'react'

import { useAlumni, useFavourite, type Alumnus } from '../api/manage'
import PageBack from '../components/PageBack'
import QueryProblem from '../components/QueryProblem'
import Segmented from '../components/Segmented'
import { usePageHeader } from '../lib/pageHeader'

type Show = 'all' | 'favourites' | 'greats'
type Sort = 'recent' | 'games' | 'stats' | 'honours' | 'draft' | 'name'

const SORTS: { value: Sort; label: string }[] = [
  { value: 'recent', label: 'Most recent' },
  { value: 'games', label: 'Most games' },
  { value: 'stats', label: 'Best stats' },
  { value: 'honours', label: 'Most honours' },
  { value: 'draft', label: 'Highest drafted' },
  { value: 'name', label: 'Name' },
]

const years = (a: Alumnus) => (a.first_season === a.last_season ? `${a.first_season}` : `${a.first_season}–${a.last_season}`)
const honoursCount = (a: Alumnus) => a.honours.length + (a.hall_of_fame ? 2 : 0)

function sorted(list: Alumnus[], sort: Sort): Alumnus[] {
  const by: Record<Sort, (a: Alumnus, b: Alumnus) => number> = {
    recent: (a, b) => b.last_season - a.last_season || b.games - a.games,
    games: (a, b) => b.games - a.games || b.production - a.production,
    stats: (a, b) => b.production - a.production,
    honours: (a, b) => honoursCount(b) - honoursCount(a) || b.production - a.production,
    draft: (a, b) => (a.drafted?.overall ?? 999) - (b.drafted?.overall ?? 999) || b.production - a.production,
    name: (a, b) => a.player.name.localeCompare(b.player.name),
  }
  return [...list].sort((a, b) => by[sort](a, b) || a.player.name.localeCompare(b.player.name))
}

// The program's alumni: everyone who has played for the user's program in the career, with his years,
// games, career line, honours, draft and where he is now, sortable. The greats get cards at the top,
// and so do the user's favourites (☆ stars one; the ★ filter shows only them).
export default function AlumniPage() {
  usePageHeader('Alumni', '/history')
  const alumni = useAlumni()
  const star = useFavourite()
  const [show, setShow] = useState<Show>('all')
  const [sort, setSort] = useState<Sort>('recent')
  const data = alumni.data
  const list = useMemo(() => sorted(data?.alumni ?? [], sort), [data, sort])
  if (alumni.error) return <QueryProblem error={alumni.error} onRetry={() => void alumni.refetch()} />
  if (!data) return <Skeleton h={480} radius="lg" />
  const favourites = list.filter((a) => a.favourite)
  const greats = list.filter((a) => a.great && !a.favourite)
  const rows = show === 'favourites' ? favourites : show === 'greats' ? list.filter((a) => a.great) : list
  const onStar = (a: Alumnus) => star.mutate({ id: a.player.id, on: !a.favourite })
  return (
    <Stack gap="lg" className="cc-honours cc-alumni">
      <PageBack parent="/history" />
      <div className="cc-section-head">
        <Title order={2}>{data.team.school} alumni</Title>
        <Link to="/hall-of-fame" className="cc-alumni-link">
          Hall of Fame
        </Link>
      </div>
      <Text size="sm" c="dimmed">
        Everyone who has played for {data.team.school} in your career. Star (☆) anyone to keep him with your favourites.
      </Text>
      {favourites.length > 0 && <Cards id="alumni-favourites" title="★ Favourites" list={favourites} onStar={onStar} />}
      {greats.length > 0 && <Cards id="alumni-greats" title="The greats" list={greats} onStar={onStar} />}
      <section className="cc-stat-section" aria-labelledby="alumni-all">
        <div className="cc-section-head">
          <h3 className="cc-stat-title" id="alumni-all">
            Everyone
          </h3>
          <Text size="sm" c="dimmed">
            {rows.length} {rows.length === 1 ? 'player' : 'players'}
          </Text>
        </div>
        <div className="cc-alumni-tools">
          <Segmented
            label="Show"
            options={[
              { value: 'all', label: 'All', count: list.length },
              { value: 'favourites', label: '★', count: favourites.length },
              { value: 'greats', label: 'Greats', count: list.filter((a) => a.great).length },
            ]}
            value={show}
            onChange={setShow}
          />
          <NativeSelect className="cc-select" label="Sort" size="md" value={sort} onChange={(e) => setSort(e.currentTarget.value as Sort)} data={SORTS} />
        </div>
        {rows.length === 0 ? (
          <p className="cc-stat-empty">
            {list.length === 0 ? 'Nobody yet: players join the list once they have played a game for you.' : show === 'favourites' ? 'No favourites yet: tap ☆ beside a player.' : 'No greats yet.'}
          </p>
        ) : (
          <ul className="cc-staff cc-alumni-list" aria-label="Alumni">
            {rows.map((a) => (
              <Row key={a.player.id} a={a} onStar={() => onStar(a)} />
            ))}
          </ul>
        )}
      </section>
    </Stack>
  )
}

function StarButton({ a, onStar }: { a: Alumnus; onStar: () => void }) {
  return (
    <button type="button" className="cc-star" aria-pressed={a.favourite} aria-label={a.favourite ? `Unstar ${a.player.name}` : `Star ${a.player.name}`} onClick={onStar}>
      {a.favourite ? '★' : '☆'}
    </button>
  )
}

function Row({ a, onStar }: { a: Alumnus; onStar: () => void }) {
  return (
    <li className="cc-staff-row cc-alumni-row" data-great={a.great || undefined}>
      <div className="cc-staff-who">
        <Link to="/players/$id" params={{ id: String(a.player.id) }} className="cc-rec-name">
          {a.player.name}
        </Link>
        <span className="cc-staff-sub">
          {a.player.position} · {years(a)} · {a.games} {a.games === 1 ? 'game' : 'games'}
          {a.line ? ` · ${a.line}` : ''}
        </span>
        {(a.honours.length > 0 || a.hall_of_fame) && (
          <span className="cc-staff-sub cc-alumni-honours">
            {[...(a.hall_of_fame ? ['Hall of Fame'] : []), ...a.honours.slice(0, 3)].join(' · ')}
            {a.honours.length > 3 ? ` · +${a.honours.length - 3} more` : ''}
          </span>
        )}
        <span className="cc-staff-sub" data-now={a.now.status}>
          {a.now.text}
        </span>
      </div>
      <div className="cc-staff-act">
        <StarButton a={a} onStar={onStar} />
      </div>
    </li>
  )
}

function Cards({ id, title, list, onStar }: { id: string; title: string; list: Alumnus[]; onStar: (a: Alumnus) => void }) {
  return (
    <section className="cc-stat-section" aria-labelledby={id}>
      <h3 className="cc-stat-title" id={id}>
        {title}
      </h3>
      <div className="cc-alumni-cards">
        {list.map((a) => (
          <article key={a.player.id} className="cc-alumni-card" aria-label={a.player.name}>
            <div className="cc-alumni-card-head">
              <Link to="/players/$id" params={{ id: String(a.player.id) }} className="cc-rec-name">
                {a.player.name}
              </Link>
              <StarButton a={a} onStar={() => onStar(a)} />
            </div>
            <span className="cc-staff-sub">
              {a.player.position} · {years(a)} · {a.games} games
            </span>
            {a.line && <span className="cc-alumni-line">{a.line}</span>}
            {(a.hall_of_fame || a.honours.length > 0) && <span className="cc-staff-sub">{[...(a.hall_of_fame ? ['Hall of Fame'] : []), ...a.honours.slice(0, 2)].join(' · ')}</span>}
            <span className="cc-staff-sub">{a.now.text}</span>
          </article>
        ))}
      </div>
    </section>
  )
}
