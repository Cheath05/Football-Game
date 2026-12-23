import { Button, Card, NativeSelect, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useParams, useSearch } from '@tanstack/react-router'
import { useMemo, useState, type MouseEvent } from 'react'

import { useCareer, usePotentialTiers, useRanks, useTeam, useTeamSeasons } from '../api/hooks'
import type { RosterPlayer, TeamDetail } from '../api/types'
import PageBack from '../components/PageBack'
import { DraftTag, OverallChange } from '../components/PlayerBits'
import RecentMoves from '../components/RecentMoves'
import DepthChart from '../components/DepthChart'
import Segmented from '../components/Segmented'
import TeamCrest from '../components/TeamCrest'
import TeamSeasons from '../components/TeamSeasons'
import ThinWarnings from '../components/ThinWarnings'
import { WorldProblem } from '../components/WorldProblem'
import { useDevice } from '../lib/device'
import { DRAFT_WATCH } from '../lib/draftWatch'
import NflClubBooks from '../components/NflClubBooks'
import NflTeamSeason from '../components/NflTeamSeason'
import { dollars, experience, experienceWords, isPro, slotTag } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'
import { injuryTag, injuryText, moraleColor, moraleWord } from '../lib/management'
import { count, height, hometown, ratingColor, weight } from '../lib/players'
import { POSITIONS, UNITS, positionInfo, type Unit } from '../lib/positions'
import { potentialFigure, potentialText, traitWord } from '../lib/potential'
import { playerList, rememberPlayerList } from '../lib/playerList'
import { CLASSES, filterCount, filterRoster, leavingWhy, sortRoster, type RosterFilters, type RosterSort } from '../lib/rosterFilter'
import { playerRef } from '../lib/compare'
import { bannerColors } from '../lib/teamColors'

export type Filter = Unit | 'all'
export type RosterView = 'players' | 'depth'

// A team: a banner in its colours (who, where it plays), its ratings and, for an FBS or NFL team,
// its roster by position (an NFL roster shows age, experience and college where a college one shows
// class and hometown). FCS teams have no stored roster: a lineup is made up when they play an FBS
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
  const parent = t?.level === 'FCS' ? '/world?level=fcs' : t?.level === 'NFL' ? '/world?level=nfl' : '/world'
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
      {t.level === 'NFL' && <NflClubBooks teamKey={t.key} />}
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
      {t.level === 'NFL' ? (
        <NflTeamSeason teamKey={t.key} />
      ) : (
        <>
          <RecentMoves teamKey={t.key} />
          <Seasons teamKey={t.key} />
        </>
      )}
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
          {[team.division ?? team.conference?.short_name, team.level].filter(Boolean).join(' · ')}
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
  const own = !!onView // the career's own team: who's leaving, the depth chart's warnings
  // The sort and the filters are kept in the address (?sort=overall&pos=QB), so Back from a player
  // returns to them.
  const navigate = useNavigate()
  const asked = useSearch({ strict: false })
  const sort: RosterSort = asked.sort === 'overall' || asked.sort === 'potential' || asked.sort === 'class' ? asked.sort : 'position'
  const setSort = (next: RosterSort) => void navigate({ to: '.', search: (s) => ({ ...s, sort: next === 'position' ? undefined : next }), replace: true })
  const filters: RosterFilters = {
    pos: asked.pos && (filter === 'all' || positionInfo(asked.pos).unit === filter) ? asked.pos : undefined, // a position outside the unit shown is set aside
    cls: asked.cls,
    pot: asked.pot,
    leaving: own ? asked.leaving : undefined,
  }
  const setFilters = (change: Partial<RosterFilters>) => void navigate({ to: '.', search: (s) => ({ ...s, ...change }), replace: true })
  const groups = useMemo(() => {
    const byPosition = new Map<string, RosterPlayer[]>()
    for (const p of team.roster) byPosition.set(p.position, [...(byPosition.get(p.position) ?? []), p])
    return [...byPosition].map(([position, players]) => ({ info: positionInfo(position), players }))
  }, [team.roster])
  const inUnit = (unit: Unit) => groups.filter((g) => g.info.unit === unit).reduce((n, g) => n + g.players.length, 0)
  const shown = groups
    .filter((g) => filter === 'all' || g.info.unit === filter)
    .map((g) => ({ ...g, players: filterRoster(g.players, filters) }))
    .filter((g) => g.players.length > 0)
  const filtering = filterCount(filters) > 0
  const listed = shown.reduce((n, g) => n + g.players.length, 0)
  const missing = filtering ? [] : POSITIONS.filter((p) => (filter === 'all' || p.unit === filter) && !team.position_counts[p.key])
  const pro = team.level === 'NFL' // age, experience and college in place of class and hometown
  const career = !pro && team.roster.some((p) => p.morale !== null && p.morale !== undefined) // a career's: fit, morale, injuries
  const paid = pro && team.roster.some((p) => p.contract) // contracts (docs/NFL.md, N3)
  const scouted = team.roster.some((p) => p.potential) // a career's: the staff's view of potential
  const tiers = usePotentialTiers(scouted).data?.tiers
  const sorted = sortRoster(shown.flatMap((g) => g.players), sort)
  // The players as listed (sorted, or by position), for Previous and Next on a player's page.
  const remember = () => rememberPlayerList(playerList(sorted ?? shown.flatMap((g) => g.players), team.school))
  // Compare mode (a career's): tap a player, then another, to see them side by side.
  const [comparing, setComparing] = useState<number | null | false>(false)
  const pickFor = (id: number) =>
    comparing === false
      ? undefined
      : {
          picked: comparing === id,
          onPick: () => {
            if (comparing === null || comparing === id) return setComparing(comparing === id ? null : id)
            void navigate({ to: '/compare', search: { a: playerRef(comparing), b: playerRef(id) } })
          },
        }

  return (
    <Stack component="section" gap="sm" aria-labelledby="roster-title">
      <div className="cc-section-head">
        <Title order={3} id="roster-title">
          {view === 'depth' ? 'Depth chart' : 'Roster'}
        </Title>
        <Text size="sm" c="dimmed">
          {filtering && view !== 'depth' ? `${listed} of ${team.roster.length}` : team.roster.length} players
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
            ...(pro ? [] : [{ value: 'class' as RosterSort, label: 'Class' }]),
          ]}
          value={sort}
          onChange={setSort}
        />
      )}
      {view !== 'depth' && (
        <div className="cc-rec-filters cc-roster-filters" role="group" aria-label="Filter the roster">
          <NativeSelect
            className="cc-select"
            label="Position"
            size="md"
            value={filters.pos ?? ''}
            onChange={(e) => setFilters({ pos: e.currentTarget.value || undefined })}
            data={[{ value: '', label: 'Any' }, ...POSITIONS.filter((p) => filter === 'all' || p.unit === filter).map((p) => ({ value: p.key, label: p.key }))]}
          />
          {!pro && <NativeSelect className="cc-select" label="Class" size="md" value={filters.cls ?? ''} onChange={(e) => setFilters({ cls: e.currentTarget.value || undefined })} data={[{ value: '', label: 'Any' }, ...CLASSES.map((c) => ({ value: c, label: c }))]} />}
          {scouted && tiers && (
            <NativeSelect className="cc-select" label="Potential" size="md" value={filters.pot ?? ''} onChange={(e) => setFilters({ pot: e.currentTarget.value || undefined })} data={[{ value: '', label: 'Any' }, ...tiers.map((t) => ({ value: t.key, label: t.min > 0 ? `${t.label} (${t.min}+)` : t.label }))]} />
          )}
        </div>
      )}
      {view !== 'depth' && ((own && !pro) || career || filtering) && (
        <div className="cc-roster-tools">
          {own && !pro && (
            <button type="button" className="cc-rec-chip" aria-pressed={!!filters.leaving} onClick={() => setFilters({ leaving: filters.leaving ? undefined : true })} title="Out of eligibility after this season, or likely to declare for the NFL Draft">
              Leaving after this season
            </button>
          )}
          {career && (
            <button type="button" className="cc-rec-chip" aria-pressed={comparing !== false} onClick={() => setComparing(comparing === false ? null : false)}>
              Compare two
            </button>
          )}
          {filtering && (
            <Button variant="subtle" color="gray" size="md" onClick={() => setFilters({ pos: undefined, cls: undefined, pot: undefined, leaving: undefined })}>
              Clear filters ({filterCount(filters)})
            </Button>
          )}
        </div>
      )}
      {view !== 'depth' && comparing !== false && (
        <div className="cc-roster-picking" role="status">
          <span>{comparing === null ? 'Tap a player to compare.' : 'Now tap the player to compare him with.'}</span>
          <Button variant="subtle" color="gray" onClick={() => setComparing(false)}>
            Done
          </Button>
        </div>
      )}
      {view === 'depth' ? (
        <>
          {own && !pro && <ThinWarnings filter={filter} />}
          <DepthChart teamKey={team.key} filter={filter} />
        </>
      ) : (
        <>
      <div className="cc-roster" data-career={career || undefined} data-scouted={scouted || undefined} data-pro={pro || undefined} data-paid={paid || undefined}>
        <div className="cc-roster-row cc-roster-cols" aria-hidden="true">
          <span>#</span>
          <span>Name</span>
          <span className="cc-wide">Pos</span>
          {pro ? (
            <>
              <span className="cc-wide">Age</span>
              <span className="cc-wide" title="Experience: seasons in the NFL before this one (R: a rookie)">
                Exp
              </span>
            </>
          ) : (
            <span className="cc-wide">Class</span>
          )}
          <span className="cc-wide">Size</span>
          <span className="cc-wide">{pro ? 'College' : 'Hometown'}</span>
          {paid && (
            <span className="cc-wide" title="His contract: the average a year, and the last season it covers">
              Contract
            </span>
          )}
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
              <RosterRow key={p.id} player={p} career={career} scouted={scouted} paid={paid} onOpen={remember} pick={pickFor(p.id)} own={own} />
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
              <RosterRow key={p.id} player={p} career={career} scouted={scouted} paid={paid} onOpen={remember} pick={pickFor(p.id)} own={own} />
            ))}
          </div>
        ))}
        {shown.length === 0 && (
          <Text size="sm" c="dimmed" p="md">
            {filtering ? 'Nobody matches these filters.' : 'Nobody here.'}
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

function RosterRow({ player: p, career, scouted, paid = false, onOpen, pick, own = false }: { player: RosterPlayer; career: boolean; scouted: boolean; paid?: boolean; onOpen: () => void; pick?: { picked: boolean; onPick: () => void }; own?: boolean }) {
  const name = `${p.first_name} ${p.last_name}`
  const leaving = own && !isPro(p) ? leavingWhy(p) : null
  const open = (e: MouseEvent) => {
    if (!pick) return onOpen()
    e.preventDefault() // compare mode: the tap picks him
    pick.onPick()
  }
  const town = hometown(p.home_town, p.home_state)
  const hurt = injuryText(p.injury, p.injury_weeks, p.season_ending)
  const fit = p.scheme_fit ?? null
  const morale = p.morale ?? null
  const pro = isPro(p)
  const proText = pro ? [p.age !== null && p.age !== undefined ? `Age ${p.age}` : null, experienceWords(p.years_pro ?? 0), p.college].filter(Boolean).join(' · ') : ''
  const classText = pro ? (
    proText
  ) : (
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
      onClick={open}
      data-picked={pick?.picked || undefined}
      aria-pressed={pick ? pick.picked : undefined}
      aria-label={`${pick ? 'Compare ' : ''}${name}, ${[p.position, eaPosition(p)].filter(Boolean).join(' ')}, ${pro ? proText : p.class_label}, overall ${p.overall}${changeText(p.overall, p.overall_start)}${p.potential ? `, ${potentialText(p.potential)}` : ''}${hurt ? `, ${hurt}` : ''}${p.draft_watch ? `, ${DRAFT_WATCH[p.draft_watch].tag}` : ''}`}
    >
      <span className="cc-jersey">{p.jersey ?? '–'}</span>
      <span className="cc-roster-name">
        <span className="cc-roster-player">
          {name}
          {slotTag(p.slot) && (
            <span className="cc-injury" title={p.slot === 'practice' ? 'Practice squad' : 'Injured reserve'}>
              {' '}
              {slotTag(p.slot)}
            </span>
          )}
          {p.injury && p.slot !== 'reserve' && (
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
          {p.contract && ` · ${dollars(p.contract.average)} to ${p.contract.end}`}
          {traitWord(p.potential) && p.potential?.trait !== 'normal' && (
            <>
              {' · '}
              <span className="cc-trait" data-trait={p.potential?.trait}>
                {traitWord(p.potential)}
              </span>
            </>
          )}
          {career && fit !== null && ` · Fit ${fit}`}
          {leaving === 'Last season of eligibility' && <span title={leaving}> · Final season</span>}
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
      {pro ? (
        <>
          <span className="cc-wide cc-num">{p.age ?? '–'}</span>
          <span className="cc-wide cc-num">{experience(p.years_pro)}</span>
        </>
      ) : (
        <span className="cc-wide">{classText}</span>
      )}
      <span className="cc-wide cc-dim">
        {height(p.height_in)} {weight(p.weight_lb)}
      </span>
      <span className="cc-wide cc-dim cc-ellipsis">{(pro ? p.college : town) ?? '–'}</span>
      {paid && <span className="cc-wide cc-num">{p.contract ? `${dollars(p.contract.average)} to ${p.contract.end}` : '–'}</span>}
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
