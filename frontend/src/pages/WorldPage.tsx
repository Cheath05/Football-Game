import { Alert, Button, Skeleton, Stack, Text, TextInput, Title } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useEffect, useMemo, useState } from 'react'

import { useConferences } from '../api/hooks'
import type { Conference, Level, TeamSummary, Tier } from '../api/types'
import Segmented from '../components/Segmented'
import TeamCrest from '../components/TeamCrest'
import { WorldProblem } from '../components/WorldProblem'
import { useInBrowseShell, usePageHeader } from '../lib/pageHeader'
import { count, ratingColor } from '../lib/players'

const TIERS: Record<Tier, string> = { P4: 'Power Four', G6: 'Group of Six', IND: 'FBS independents', FCS: 'FCS' }

/** Lower case, without accents or punctuation: "Texas A&M" → "texas am", so "a&m" and "am" both find
 * it. */
function plain(text: string): string {
  return text
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9 ]+/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

function matcher(query: string): (team: TeamSummary) => boolean {
  const needle = plain(query)
  if (!needle) return () => true
  return (t) => [t.school, t.short_name, t.nickname, t.abbr, `${t.school} ${t.nickname}`].some((s) => plain(s).includes(needle))
}

// Every team in the world, conference by conference (the Power Four first), FBS or FCS, with a
// search. The division and the search are kept in the address, so coming back to the page brings
// the same list.
export default function WorldPage() {
  usePageHeader('Teams')
  const inShell = useInBrowseShell()
  const search = useSearch({ from: '/world' })
  const navigate = useNavigate({ from: '/world' })
  const data = useConferences()
  const level: Level = search.level === 'fcs' ? 'FCS' : 'FBS'
  const [query, setQuery] = useState(search.q ?? '')
  const [settled] = useDebouncedValue(query, 250)

  // The address follows the search box once typing pauses (replacing the entry: Back leaves the page).
  useEffect(() => {
    const q = settled.trim() || undefined
    if (q !== search.q) void navigate({ search: (prev) => ({ ...prev, q }), replace: true })
  }, [settled, search.q, navigate])

  const setLevel = (next: Level) => void navigate({ search: (prev) => ({ ...prev, level: next === 'FCS' ? 'fcs' : undefined }), replace: true })

  const conferences = useMemo(() => data.data?.conferences ?? [], [data.data])
  const matches = useMemo(() => matcher(query), [query])
  const shown = useMemo(
    () =>
      conferences
        .filter((c) => c.level === level)
        .map((c) => ({ ...c, teams: c.teams.filter(matches) }))
        .filter((c) => c.teams.length > 0),
    [conferences, level, matches],
  )
  const totals = useMemo(() => {
    const teams = (l: Level) => conferences.filter((c) => c.level === l).reduce((n, c) => n + c.teams.length, 0)
    return { FBS: teams('FBS'), FCS: teams('FCS') }
  }, [conferences])
  const other: Level = level === 'FBS' ? 'FCS' : 'FBS'
  const otherMatches = query.trim() ? conferences.filter((c) => c.level === other).reduce((n, c) => n + c.teams.filter(matches).length, 0) : 0
  const found = shown.reduce((n, c) => n + c.teams.length, 0)

  return (
    <Stack gap="md">
      {!inShell && <Title order={2}>Teams</Title>}
      {data.data && (
        <Text size="sm" c="dimmed">
          {data.data.season} season · {count(totals.FBS)} FBS teams · {count(totals.FCS)} FCS teams
        </Text>
      )}
      <div className="cc-world-controls">
        <Segmented
          label="Division"
          options={[
            { value: 'FBS', label: 'FBS' },
            { value: 'FCS', label: 'FCS' },
          ]}
          value={level}
          onChange={setLevel}
          grow
        />
        <TextInput
          className="cc-search"
          size="md"
          radius="xl"
          placeholder="Search teams"
          aria-label="Search teams"
          value={query}
          onChange={(e) => setQuery(e.currentTarget.value)}
          leftSection={<SearchGlyph />}
          rightSection={
            query ? (
              <button type="button" className="cc-clear" aria-label="Clear the search" onClick={() => setQuery('')}>
                <ClearGlyph />
              </button>
            ) : null
          }
          rightSectionPointerEvents="all"
          rightSectionWidth={44}
          enterKeyHint="search"
          autoComplete="off"
          spellCheck={false}
        />
      </div>

      {data.error ? (
        <WorldProblem error={data.error} onRetry={() => void data.refetch()} />
      ) : data.isPending ? (
        <div className="cc-conf-grid">
          {[1, 2].map((n) => (
            <Skeleton key={n} h={420} radius="lg" />
          ))}
        </div>
      ) : (
        <>
          {query.trim() && (
            <Text size="sm" c="dimmed" aria-live="polite">
              {found === 0 ? `No ${level} team matches “${query.trim()}”.` : `${found} ${level} ${found === 1 ? 'team matches' : 'teams match'} “${query.trim()}”.`}
            </Text>
          )}
          {found === 0 && otherMatches > 0 && (
            <Button variant="light" onClick={() => setLevel(other)} style={{ alignSelf: 'flex-start' }}>
              Show {otherMatches} {other} {otherMatches === 1 ? 'team' : 'teams'}
            </Button>
          )}
          {conferences.length === 0 && (
            <Alert color="gray" variant="light">
              This world has no teams yet.
            </Alert>
          )}
          <div className="cc-conf-grid">
            {shown.map((c) => (
              <ConferenceCard key={c.key} conference={c} />
            ))}
          </div>
        </>
      )}
    </Stack>
  )
}

function ConferenceCard({ conference }: { conference: Conference }) {
  const fbs = conference.level === 'FBS'
  const id = `conference-${conference.key}`
  return (
    <section className="cc-conf" aria-labelledby={id}>
      <header className="cc-conf-head">
        <div style={{ minWidth: 0 }}>
          <div className="cc-label">{TIERS[conference.tier] ?? conference.tier}</div>
          <Title order={3} id={id} className="cc-conf-title">
            {conference.short_name}
          </Title>
          <Text size="xs" c="dimmed" truncate>
            {conference.name}
          </Text>
        </div>
        <div className="cc-rating-cols" data-single={!fbs || undefined} aria-hidden="true">
          {fbs ? (
            <>
              <span>OVR</span>
              <span>OFF</span>
              <span>DEF</span>
            </>
          ) : (
            <span>RTG</span>
          )}
        </div>
      </header>
      <div>
        {conference.teams.map((t) => (
          <TeamRow key={t.key} team={t} fbs={fbs} />
        ))}
      </div>
    </section>
  )
}

function TeamRow({ team, fbs }: { team: TeamSummary; fbs: boolean }) {
  const r = team.rating
  const label = fbs
    ? `${team.school} ${team.nickname}: ${r ? `overall ${r.overall}, offense ${r.offense}, defense ${r.defense}` : 'not rated yet'}`
    : `${team.school} ${team.nickname}: rating ${team.fcs_rating ?? 'unknown'}`
  return (
    <Link to="/teams/$key" params={{ key: team.key }} className="cc-team-row" aria-label={label}>
      <TeamCrest abbr={team.abbr} colors={team.colors} size={40} />
      <span className="cc-team-row-name">
        <span className="cc-team-row-school">{team.school}</span>
        <span className="cc-team-row-nickname">{team.nickname}</span>
      </span>
      <span className="cc-rating-cols cc-team-row-ratings" data-single={!fbs || undefined}>
        {fbs ? (
          <>
            <Rating value={r?.overall ?? null} main />
            <Rating value={r?.offense ?? null} />
            <Rating value={r?.defense ?? null} />
          </>
        ) : (
          <Rating value={team.fcs_rating} main />
        )}
      </span>
    </Link>
  )
}

function Rating({ value, main = false }: { value: number | null; main?: boolean }) {
  return (
    <span className="cc-num" data-main={main || undefined} style={{ color: value === null ? 'var(--cc-dim)' : ratingColor(value) }}>
      {value ?? '–'}
    </span>
  )
}

function ClearGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
      <path d="m7 7 10 10M17 7 7 17" />
    </svg>
  )
}

function SearchGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      <circle cx="10.5" cy="10.5" r="6" />
      <path d="m15 15 5 5" />
    </svg>
  )
}
