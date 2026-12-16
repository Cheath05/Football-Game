import { Card, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useParams, useSearch } from '@tanstack/react-router'
import { useMemo } from 'react'

import { useCareer, useRanks, useTeam, useTeamSeasons } from '../api/hooks'
import type { RosterPlayer, TeamDetail } from '../api/types'
import PageBack from '../components/PageBack'
import { DraftTag, OverallChange } from '../components/PlayerBits'
import RecentMoves from '../components/RecentMoves'
import DepthChart from '../components/DepthChart'
import Segmented from '../components/Segmented'
import TeamCrest from '../components/TeamCrest'
import TeamSeasons from '../components/TeamSeasons'
import { WorldProblem } from '../components/WorldProblem'
import { useDevice } from '../lib/device'
import { DRAFT_WATCH } from '../lib/draftWatch'
import { usePageHeader } from '../lib/pageHeader'
import { injuryTag, injuryText, moraleColor, moraleWord } from '../lib/management'
import { count, height, hometown, ratingColor, weight } from '../lib/players'
import { POSITIONS, UNITS, positionInfo, type Unit } from '../lib/positions'
import { potentialFigure, potentialKey, potentialText, traitWord } from '../lib/potential'
import { playerList, rememberPlayerList } from '../lib/playerList'
import { bannerColors } from '../lib/teamColors'

export type Filter = Unit | 'all'
export type RosterView = 'players' | 'depth'
type RosterSort = 'position' | 'overall' | 'potential'

// A team: a banner in its colours (who, where it plays), its ratings and, for an FBS team, its
// roster by position. FCS teams have no stored roster: a lineup is made up when they play an FBS
// team.
export default function TeamPage() {
  const { key } = useParams({ from: '/teams/$key' })
  const search = useSearch({ from: '/teams/$key' })
  const navigate = useNavigate({ from: '/teams/$key' })
  const setFilter = (next: Filter) => void navigate({ search: { unit: next === 'all' ? undefined : next }, replace: true })
  return <TeamView teamKey={key} filter={search.unit ?? 'all'} onFilter={setFilter} />
}

/** A team's page, here or as the career's own Roster (``own``: no way back, titled Roster). */
export function TeamView({ teamKey, filter, onFilter, own = false, view = 'players', onView }: {
  teamKey: string
  filter: Filter
  onFilter: (f: Filter) => void
  own?: boolean
  view?: RosterView // the career's own roster: its players, or its depth chart (M6)
  onView?: (view: RosterView) => void
}) {
  const team = useTeam(teamKey)
  const t = team.data
  const parent = t?.level === 'FCS' ? '/world?level=fcs' : '/world'
  usePageHeader(own ? 'Roster' : (t?.school ?? null), own ? null : parent)
  const setFilter = onFilter

  if (team.error) return <WorldProblem error={team.error} onRetry={() => void team.refetch()} missing="No such team" />
  if (!t) {
    return (
      <Stack gap="md">
        <Skeleton h={150} radius="lg" />
        <Skeleton h={76} radius="lg" />
        <Skeleton h={480} radius="lg" />
      </Stack>
    )
  }
  return (
    <Stack gap="md">
      {!own && <PageBack parent={parent} />}
      <Banner team={t} />
      <Ratings team={t} />
      {t.level === 'FCS' ? (
        <Card withBorder padding="lg">
          <Stack gap={6}>
            <Title order={3}>No stored roster</Title>
            <Text size="sm" c="dark.1">
              FCS rosters are generated when they play an FBS team: a lineup at this team’s strength, with names that stay the same all season.
            </Text>
          </Stack>
        </Card>
      ) : (
        <Roster team={t} filter={filter} onFilter={setFilter} view={own ? view : 'players'} onView={own ? onView : undefined} />
      )}
      <RecentMoves teamKey={t.key} />
      <Seasons teamKey={t.key} />
    </Stack>
  )
}

function Banner({ team }: { team: TeamDetail }) {
  const { phone } = useDevice()
  const rank = useRanks().get(team.key) // "#12" while it's in the AP top 25
  const colors = bannerColors(team.colors)
  const where = [team.stadium && (team.capacity ? `${team.stadium} (${count(team.capacity)})` : team.stadium), `${team.city}, ${team.state}`].filter(Boolean)
  return (
    <section
      className="cc-team-banner"
      aria-label={`${team.school} ${team.nickname}`}
      style={{ background: colors.background, color: colors.ink, textShadow: colors.shadow, boxShadow: `inset 0 -6px 0 ${colors.stripe}` }}
    >
      <TeamCrest abbr={team.abbr} colors={team.colors} size={phone ? 72 : 96} />
      <div className="cc-team-banner-text">
        <div className="cc-team-banner-eyebrow" style={{ color: colors.dim }}>
          {[team.conference?.short_name, team.level].filter(Boolean).join(' · ')}
        </div>
        <Title order={2} className="cc-team-banner-school">
          {rank && <span className="cc-team-banner-rank">#{rank} </span>}
          {team.school}
        </Title>
        <div className="cc-team-banner-nickname">{team.nickname}</div>
        <div className="cc-team-banner-where" style={{ color: colors.dim }}>
          {where.map((w, i) => (
            <span key={w}>
              {i > 0 && <span aria-hidden="true"> · </span>}
              {w}
            </span>
          ))}
        </div>
      </div>
    </section>
  )
}

function Ratings({ team }: { team: TeamDetail }) {
  const r = team.rating
  const tiles: { label: string; title: string; value: number | null }[] =
    team.level === 'FCS'
      ? [{ label: 'FCS rating', title: 'Strength on the FBS team-rating scale', value: team.fcs_rating }]
      : [
          { label: 'OVR', title: 'Overall', value: r?.overall ?? null },
          { label: 'OFF', title: 'Offense', value: r?.offense ?? null },
          { label: 'DEF', title: 'Defense', value: r?.defense ?? null },
          { label: 'ST', title: 'Special teams', value: r?.special ?? null },
        ]
  return (
    <div className="cc-tiles" data-single={tiles.length === 1 || undefined} role="list" aria-label="Team ratings">
      {tiles.map((tile) => (
        <div key={tile.label} className="cc-tile" role="listitem" title={tile.title} aria-label={`${tile.title}: ${tile.value ?? 'not rated'}`}>
          <div className="cc-label">{tile.label}</div>
          <div className="cc-tile-value" style={{ color: tile.value === null ? 'var(--cc-dim)' : ratingColor(tile.value) }}>
            {tile.value ?? '–'}
          </div>
        </div>
      ))}
    </div>
  )
}

function Roster({ team, filter, onFilter, view, onView }: { team: TeamDetail; filter: Filter; onFilter: (f: Filter) => void; view: RosterView; onView?: (view: RosterView) => void }) {
  const groups = useMemo(() => {
    const byPosition = new Map<string, RosterPlayer[]>()
    for (const p of team.roster) byPosition.set(p.position, [...(byPosition.get(p.position) ?? []), p])
    return [...byPosition].map(([position, players]) => ({ info: positionInfo(position), players }))
  }, [team.roster])
  const inUnit = (unit: Unit) => groups.filter((g) => g.info.unit === unit).reduce((n, g) => n + g.players.length, 0)
  const shown = groups.filter((g) => filter === 'all' || g.info.unit === filter)
  const missing = POSITIONS.filter((p) => (filter === 'all' || p.unit === filter) && !team.position_counts[p.key])
  const career = team.roster.some((p) => p.morale !== null && p.morale !== undefined) // a career's: fit, morale, injuries
  const scouted = team.roster.some((p) => p.potential) // a career's: the staff's view of potential
  // The sort is kept in the address (?sort=overall), so Back from a player returns to it.
  const navigate = useNavigate()
  const asked = useSearch({ strict: false }).sort
  const sort: RosterSort = asked === 'overall' || asked === 'potential' ? asked : 'position'
  const setSort = (next: RosterSort) => void navigate({ to: '.', search: (s) => ({ ...s, sort: next === 'position' ? undefined : next }), replace: true })
  const sorted = useMemo(() => {
    if (sort === 'position') return null
    const value = (p: RosterPlayer) => (sort === 'overall' ? p.overall : potentialKey(p.potential))
    return shown.flatMap((g) => g.players).sort((a, b) => value(b) - value(a) || b.overall - a.overall || a.last_name.localeCompare(b.last_name))
  }, [shown, sort])
  // The players as listed (sorted, or by position), for Previous and Next on a player's page.
  const remember = () => rememberPlayerList(playerList(sorted ?? shown.flatMap((g) => g.players), team.school))

  return (
    <Stack component="section" gap="sm" aria-labelledby="roster-title">
      <div className="cc-section-head">
        <Title order={3} id="roster-title">
          {view === 'depth' ? 'Depth chart' : 'Roster'}
        </Title>
        <Text size="sm" c="dimmed">
          {team.roster.length} players
        </Text>
      </div>
      {onView && (
        <Segmented
          label="Roster view"
          grow
          options={[
            { value: 'players' as RosterView, label: 'Players' },
            { value: 'depth' as RosterView, label: 'Depth chart' },
          ]}
          value={view}
          onChange={onView}
        />
      )}
      <Segmented
        label="Show"
        variant="chips"
        grow
        options={[{ value: 'all' as Filter, label: 'All', count: team.roster.length }, ...UNITS.map((u) => ({ value: u.value as Filter, label: u.label, count: inUnit(u.value) }))]}
        value={filter}
        onChange={onFilter}
      />
      {view !== 'depth' && scouted && (
        <Segmented
          label="Sort roster"
          grow
          options={[
            { value: 'position' as RosterSort, label: 'Position' },
            { value: 'overall' as RosterSort, label: 'Overall' },
            { value: 'potential' as RosterSort, label: 'Potential' },
          ]}
          value={sort}
          onChange={setSort}
        />
      )}
      {view === 'depth' ? (
        <DepthChart teamKey={team.key} filter={filter} />
      ) : (
        <>
      <div className="cc-roster" data-career={career || undefined} data-scouted={scouted || undefined}>
        <div className="cc-roster-row cc-roster-cols" aria-hidden="true">
          <span>#</span>
          <span>Name</span>
          <span className="cc-wide">Pos</span>
          <span className="cc-wide">Class</span>
          <span className="cc-wide">Size</span>
          <span className="cc-wide">Hometown</span>
          {career && (
            <>
              <span className="cc-wide cc-num-col" title="Scheme fit: how well he suits the team's playbook (0-100)">
                Fit
              </span>
              <span className="cc-wide" title="Morale">
                Morale
              </span>
            </>
          )}
          <span className="cc-ovr">OVR</span>
          {scouted && (
            <span className="cc-pot" title="Potential: your staff's estimate of his peak overall (a scouted range for other teams' players)">
              POT
            </span>
          )}
        </div>
        {sorted && (
          <div role="group" aria-label={`Sorted by ${sort}`}>
            {sorted.map((p) => (
              <RosterRow key={p.id} player={p} career={career} scouted={scouted} onOpen={remember} />
            ))}
          </div>
        )}
        {!sorted && shown.map(({ info, players }) => (
          <div key={info.key} role="group" aria-label={info.plural}>
            <div className="cc-roster-group">
              <span>{info.plural}</span>
              <span className="cc-roster-group-count">{players.length}</span>
            </div>
            {players.map((p) => (
              <RosterRow key={p.id} player={p} career={career} scouted={scouted} onOpen={remember} />
            ))}
          </div>
        ))}
        {shown.length === 0 && (
          <Text size="sm" c="dimmed" p="md">
            Nobody here.
          </Text>
        )}
      </div>
      {missing.length > 0 && (
        <Text size="xs" c="dimmed">
          No {missing.map((p) => p.plural.toLowerCase()).join(', ')} on the roster.
        </Text>
      )}
        </>
      )}
    </Stack>
  )
}

/** EA's side-specific position, when it says more than ours ("LT" for an OT). */
function eaPosition(p: RosterPlayer): string | null {
  return p.ea_position && p.ea_position !== p.position ? p.ea_position : null
}

/** The player's position, with EA's own small after it: "OT · LT". */
function Position({ player: p }: { player: RosterPlayer }) {
  const ea = eaPosition(p)
  return (
    <>
      {p.position}
      {ea && <span className="cc-ea-pos"> · {ea}</span>}
    </>
  )
}

function RosterRow({ player: p, career, scouted, onOpen }: { player: RosterPlayer; career: boolean; scouted: boolean; onOpen: () => void }) {
  const name = `${p.first_name} ${p.last_name}`
  const town = hometown(p.home_town, p.home_state)
  const hurt = injuryText(p.injury, p.injury_weeks, p.season_ending)
  const fit = p.scheme_fit ?? null
  const morale = p.morale ?? null
  const classText = (
    <>
      {p.class_label}
      {p.redshirted && (
        <span className="cc-rs" title="Redshirted before">
          RS
        </span>
      )}
      {p.seasons_left !== undefined && <span className="cc-dim"> · {p.seasons_left} left</span>}
    </>
  )
  return (
    <Link
      to="/players/$id"
      params={{ id: String(p.id) }}
      className="cc-roster-row"
      onClick={onOpen}
      aria-label={`${name}, ${[p.position, eaPosition(p)].filter(Boolean).join(' ')}, ${p.class_label}, overall ${p.overall}${changeText(p.overall, p.overall_start)}${p.potential ? `, ${potentialText(p.potential)}` : ''}${hurt ? `, ${hurt}` : ''}${p.draft_watch ? `, ${DRAFT_WATCH[p.draft_watch].tag}` : ''}`}
    >
      <span className="cc-jersey">{p.jersey ?? '–'}</span>
      <span className="cc-roster-name">
        <span className="cc-roster-player">
          {name}
          {p.injury && (
            <span className="cc-injury" title={hurt ?? undefined}>
              {' '}
              {injuryTag(p.injury_weeks, p.season_ending)}
            </span>
          )}
          {p.draft_watch && (
            <>
              {' '}
              <DraftTag status={p.draft_watch} />
            </>
          )}
        </span>
        <span className="cc-roster-sub cc-narrow">
          <Position player={p} /> · {classText}
          {traitWord(p.potential) && p.potential?.trait !== 'normal' && (
            <>
              {' · '}
              <span className="cc-trait" data-trait={p.potential?.trait}>
                {traitWord(p.potential)}
              </span>
            </>
          )}
          {career && fit !== null && ` · Fit ${fit}`}
          {career && morale !== null && (
            <>
              {' · '}
              <span style={{ color: moraleColor(morale) }}>{moraleWord(morale)} morale</span>
            </>
          )}
        </span>
      </span>
      <span className="cc-wide cc-dim">
        <Position player={p} />
      </span>
      <span className="cc-wide">{classText}</span>
      <span className="cc-wide cc-dim">
        {height(p.height_in)} {weight(p.weight_lb)}
      </span>
      <span className="cc-wide cc-dim cc-ellipsis">{town ?? '–'}</span>
      {career && (
        <>
          <span className="cc-wide cc-num cc-num-col" style={{ color: fit === null ? 'var(--cc-dim)' : ratingColor(fit) }}>
            {fit ?? '–'}
          </span>
          <span className="cc-wide" style={{ color: morale === null ? 'var(--cc-dim)' : moraleColor(morale) }} title={morale === null ? undefined : `Morale ${morale}`}>
            {morale === null ? '–' : moraleWord(morale)}
          </span>
        </>
      )}
      <span className="cc-ovr cc-num" style={{ color: ratingColor(p.overall) }}>
        {p.overall}
        <OverallChange now={p.overall} start={p.overall_start} stacked />
      </span>
      {scouted && (
        <span className="cc-pot cc-num" data-range={(p.potential && !p.potential.own) || undefined} style={{ color: p.potential ? ratingColor(p.potential.value) : undefined }} title={p.potential ? potentialText(p.potential) : undefined}>
          {p.potential ? potentialFigure(p.potential) : '–'}
        </span>
      )}
    </Link>
  )
}

/** ", up 3 since the season began", for a row's spoken label. */
function changeText(now: number, start: number | null | undefined): string {
  if (start === null || start === undefined || start === now) return ''
  return `, ${now > start ? 'up' : 'down'} ${Math.abs(now - start)} since the season began`
}

/** The team's finished seasons, in a career (the base world has none). */
function Seasons({ teamKey }: { teamKey: string }) {
  const career = useCareer()
  const seasons = useTeamSeasons(teamKey)
  if (!career.data || !seasons.data) return null
  return <TeamSeasons seasons={seasons.data.seasons} />
}
