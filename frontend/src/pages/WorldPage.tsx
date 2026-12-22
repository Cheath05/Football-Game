import { Alert, Button, Skeleton, Stack, Text, Title } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useEffect, useMemo, useState } from 'react'

import { useCareer, useConferences, useNflConferences, useRanks } from '../api/hooks'
import type { Conference, Level, TeamSummary } from '../api/types'
import ConferencePicker from '../components/ConferencePicker'
import SearchBox from '../components/SearchBox'
import Segmented from '../components/Segmented'
import TeamCrest from '../components/TeamCrest'
import { NflTabs } from '../components/NflNav'
import { WorldProblem } from '../components/WorldProblem'
import { careerTeam } from '../lib/career'
import { rankPrefix } from '../lib/games'
import { divisionCards, levelFrom, levelParam } from '../lib/nfl'
import { useInBrowseShell, usePageHeader } from '../lib/pageHeader'
import { count, ratingColor, tierName } from '../lib/players'
import { teamMatcher } from '../lib/teamSearch'

// Every team in the world, conference by conference (the Power Four first), FBS, FCS or the NFL
// (its teams division by division), with a search and a conference picker. The league, the
// conference and the search are kept in the address, so coming back to the page brings the same list.
const LEVELS: Level[] = ['FBS', 'FCS', 'NFL']
export default function WorldPage() {
  usePageHeader('Teams')
  const inShell = useInBrowseShell()
  const search = useSearch({ from: '/world' })
  const navigate = useNavigate({ from: '/world' })
  const college = useConferences()
  const nfl = useNflConferences()
  const level = levelFrom(search.level)
  const data = level === 'NFL' ? nfl : college
  const [query, setQuery] = useState(search.q ?? '')
  const [settled] = useDebouncedValue(query, 250)

  // The address follows the search box once typing pauses (replacing the entry: Back leaves the page).
  useEffect(() => {
    const q = settled.trim() || undefined
    if (q !== search.q) void navigate({ search: (prev) => ({ ...prev, q }), replace: true })
  }, [settled, search.q, navigate])

  const setLevel = (next: Level) => void navigate({ search: (prev) => ({ ...prev, level: levelParam(next), conference: undefined }), replace: true })
  const setConference = (key: string | null) => void navigate({ search: (prev) => ({ ...prev, conference: key ?? undefined }), replace: true })
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null

  // Both leagues' conferences: the search counts matches in the other levels too.
  const conferences = useMemo(() => [...(college.data?.conferences ?? []), ...(nfl.data?.conferences ?? [])], [college.data, nfl.data])
  const matches = useMemo(() => teamMatcher(query), [query])
  const picked = search.conference && conferences.some((c) => c.key === search.conference && c.level === level) ? search.conference : null
  const shown = useMemo(() => {
    const cards = conferences
      .filter((c) => c.level === level && (!picked || c.key === picked))
      .map((c) => ({ ...c, teams: c.teams.filter(matches) }))
      .filter((c) => c.teams.length > 0)
    return level === 'NFL' ? divisionCards(cards) : cards
  }, [conferences, level, matches, picked])
  const inLevel = useMemo(() => conferences.filter((c) => c.level === level), [conferences, level])
  const own = inLevel.find((c) => c.teams.some((t) => t.key === mine))?.key ?? null
  const totals = useMemo(() => {
    const teams = (l: Level) => conferences.filter((c) => c.level === l).reduce((n, c) => n + c.teams.length, 0)
    return { FBS: teams('FBS'), FCS: teams('FCS'), NFL: teams('NFL') }
  }, [conferences])
  const elsewhere = query.trim()
    ? LEVELS.filter((l) => l !== level)
        .map((l) => ({ level: l, count: conferences.filter((c) => c.level === l).reduce((n, c) => n + c.teams.filter(matches).length, 0) }))
        .find((o) => o.count > 0)
    : undefined
  const found = shown.reduce((n, c) => n + c.teams.length, 0)
  const noun = level === 'NFL' ? 'NFL' : level

  return (
    <Stack gap="md">
      {!inShell && <Title order={2}>Teams</Title>}
      {college.data && (
        <Text size="sm" c="dimmed">
          {college.data.season} season · {count(totals.FBS)} FBS teams · {count(totals.FCS)} FCS teams
          {totals.NFL > 0 && ` · ${count(totals.NFL)} NFL teams`}
        </Text>
      )}
      <div className="cc-world-controls">
        <Segmented
          label="League"
          options={[
            { value: 'FBS', label: 'FBS' },
            { value: 'FCS', label: 'FCS' },
            { value: 'NFL', label: 'NFL' },
          ]}
          value={level}
          onChange={setLevel}
          grow
        />
        <SearchBox label="Search teams" value={query} onChange={setQuery} />
      </div>
      {level === 'NFL' && !inShell && totals.NFL > 0 && <NflTabs />}
      {inLevel.length > 1 && <ConferencePicker conferences={inLevel} value={picked} mine={own} onChange={setConference} />}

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
              {found === 0 ? `No ${noun} team matches “${query.trim()}”.` : `${found} ${noun} ${found === 1 ? 'team matches' : 'teams match'} “${query.trim()}”.`}
            </Text>
          )}
          {found === 0 && elsewhere && (
            <Button variant="light" onClick={() => setLevel(elsewhere.level)} style={{ alignSelf: 'flex-start' }}>
              Show {elsewhere.count} {elsewhere.level} {elsewhere.count === 1 ? 'team' : 'teams'}
            </Button>
          )}
          {inLevel.length === 0 && (
            <Alert color="gray" variant="light">
              {level === 'NFL' ? 'This world has no NFL teams. Rebuild it to add the league.' : 'This world has no teams yet.'}
            </Alert>
          )}
          <div className="cc-conf-grid">
            {shown.map((c) => (
              <ConferenceCard key={`${c.key}-${c.short_name}`} conference={c} />
            ))}
          </div>
        </>
      )}
    </Stack>
  )
}

function ConferenceCard({ conference }: { conference: Conference }) {
  const fbs = conference.level !== 'FCS' // FBS and NFL teams: rated from their rosters
  const id = conference.level === 'NFL' ? `conference-${conference.key}-${conference.short_name.toLowerCase().replace(/\W+/g, '-')}` : `conference-${conference.key}` // a division card: one of four in its conference
  return (
    <section className="cc-conf" aria-labelledby={id}>
      <header className="cc-conf-head">
        <div style={{ minWidth: 0 }}>
          <div className="cc-label">{conference.level === 'NFL' ? 'NFL' : tierName(conference.tier)}</div>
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
  const rank = useRanks().get(team.key)
  const r = team.rating
  const label = fbs
    ? `${team.school} ${team.nickname}: ${r ? `overall ${r.overall}, offense ${r.offense}, defense ${r.defense}` : 'not rated yet'}`
    : `${team.school} ${team.nickname}: rating ${team.fcs_rating ?? 'unknown'}`
  return (
    <Link to="/teams/$key" params={{ key: team.key }} className="cc-team-row" aria-label={label}>
      <TeamCrest abbr={team.abbr} colors={team.colors} size={40} />
      <span className="cc-team-row-name">
        <span className="cc-team-row-school">
          {rank && <span className="cc-tc-rank">{rankPrefix(rank).trim()}</span>}
          {team.school}
        </span>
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
