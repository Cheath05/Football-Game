import { Alert, Button, Card, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useParams } from '@tanstack/react-router'
import { useEffect } from 'react'

import { errorText } from '../api/client'
import { useAskToStay, usePlaybooks, usePlayer, useTeam } from '../api/hooks'
import type { AttributeGroup, PlayerDetail } from '../api/types'
import CompareLink from '../components/CompareLink'
import NflContractCard from '../components/NflContractCard'
import PageBack from '../components/PageBack'
import { DraftTag, OverallChange } from '../components/PlayerBits'
import PlayerSeasons from '../components/PlayerSeasons'
import RankTag from '../components/RankTag'
import TeamCrest from '../components/TeamCrest'
import { WorldProblem } from '../components/WorldProblem'
import { DRAFT_WATCH } from '../lib/draftWatch'
import { experienceWords, isPro } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'
import { injuryText, moraleColor, moraleWord, playerFitWord } from '../lib/management'
import { className, height, hometown, ratingColor, weight } from '../lib/players'
import { groupsFor, isKeyGroup } from '../lib/positions'
import { traitWord } from '../lib/potential'
import { playerList, recallPlayerList, type PlayerList } from '../lib/playerList'
import { alpha } from '../lib/teamColors'
import { playerRef } from '../lib/compare'
import { NotFoundPage } from './NotFoundPage'

// A player: who he is, how long he can play (a pro: his age, experience and college, linked when
// it is one of the world's schools), his overall and every rating, the groups that matter most at
// his position first. In a career, his potential as the user's staff see it: an estimate
// and his development trait for the user's own players, a scouted range for anyone else's.
export default function PlayerPage() {
  const { id } = useParams({ from: '/players/$id' })
  const playerId = Number(id)
  const valid = Number.isInteger(playerId) && playerId > 0
  const player = usePlayer(playerId)
  const p = player.data
  const parent = p?.team ? `/teams/${p.team.key}` : p && isPro(p) ? '/world?level=nfl' : '/world'
  usePageHeader(p ? `${p.first_name} ${p.last_name}` : null, parent)

  if (!valid) return <NotFoundPage />
  if (player.error) return <WorldProblem error={player.error} onRetry={() => void player.refetch()} missing="No such player" />
  if (!p) {
    return (
      <Stack gap="md">
        <Skeleton h={190} radius="lg" />
        <Skeleton h={420} radius="lg" />
      </Stack>
    )
  }
  return (
    <Stack gap="md">
      <PageBack parent={parent} />
      <PlayerNav player={p} />
      <Header player={p} />
      <div>
        <CompareLink person={playerRef(p.id)} name={`${p.first_name} ${p.last_name}`} />
      </div>
      <CareerState player={p} />
      {isPro(p) ? (
        <ProCareer player={p} />
      ) : (
        <PlayerSeasons position={p.position} seasons={p.seasons ?? []} career={p.career_stats ?? null} inCareer={p.morale !== null && p.morale !== undefined} />
      )}
      <Ratings player={p} />
    </Stack>
  )
}

/** A pro's contract, honours and seasons: his NFL ones, then the college ones he played in the
 * career. */
function ProCareer({ player: p }: { player: PlayerDetail }) {
  const honours = p.nfl_honours ?? []
  const nfl = p.nfl_seasons ?? []
  const college = p.seasons ?? []
  return (
    <>
      <NflContractCard id={p.id} />
      {honours.length > 0 && (
        <section className="cc-stat-section" aria-label="NFL honours">
          <h3 className="cc-stat-title">NFL honours</h3>
          <ul className="cc-nfl-plain">
            {honours.map((h) => (
              <li key={h}>{h}</li>
            ))}
          </ul>
        </section>
      )}
      <PlayerSeasons position={p.position} seasons={nfl} career={p.nfl_career ?? null} inCareer title="NFL seasons" empty="No NFL stats in this career yet." />
      {college.length > 0 && <PlayerSeasons position={p.position} seasons={college} career={p.career_stats ?? null} inCareer title="College seasons" />}
    </>
  )
}

function Header({ player: p }: { player: PlayerDetail }) {
  const pro = isPro(p)
  const town = hometown(p.home_town, p.home_state)
  const eligibility =
    p.seasons_left > 0 ? `eligible through ${p.last_season}` : `eligibility ran out in ${p.last_season}`
  const primary = p.team?.colors[0] ?? '#2a3644'
  const ea = p.ea_position && p.ea_position !== p.position ? p.ea_position : null
  return (
    <section className="cc-player-head" aria-label={`${p.first_name} ${p.last_name}`} style={{ background: `linear-gradient(135deg, ${alpha(primary, 0.34)} 0%, ${alpha(primary, 0.08)} 55%, rgba(0, 0, 0, 0) 100%), var(--cc-surface)`, borderColor: alpha(primary, 0.55) }}>
      <div className="cc-player-id">
        <div className="cc-label">
          {p.jersey !== null && <span className="cc-player-jersey">#{p.jersey}</span>}
          {p.position_label}
          {ea && ` · ${ea}`}
        </div>
        <Title order={2} className="cc-player-name">
          <span className="cc-player-first">{p.first_name}</span> {p.last_name}
        </Title>
        {pro ? (
          <Text className="cc-player-line" fw={600}>
            {[p.age !== null && p.age !== undefined ? `Age ${p.age}` : null, experienceWords(p.years_pro ?? 0)].filter(Boolean).join(' · ')}
          </Text>
        ) : (
          <Text className="cc-player-line" fw={600}>
            {className(p.class_label)}
            {p.redshirted && <span className="cc-dim"> (redshirted)</span>} · {eligibility}
          </Text>
        )}
        <Text className="cc-player-line" c="dark.1">
          {height(p.height_in)} {weight(p.weight_lb)}
          {!pro && town && ` · ${town}`}
        </Text>
        {pro && <College player={p} />}
        {p.team ? (
          <Link to="/teams/$key" params={{ key: p.team.key }} className="cc-team-link">
            <TeamCrest abbr={p.team.abbr} colors={p.team.colors} size={32} />
            <span>
              <RankTag team={p.team.key} />
              {p.team.school}
            </span>
            <ChevronGlyph />
          </Link>
        ) : (
          <Text size="sm" c="dimmed">
            {pro ? (p.free_agent === false ? 'Retired' : 'NFL free agent') : 'Not on a roster'}
          </Text>
        )}
      </div>
      <div className="cc-ovr-box" style={{ color: ratingColor(p.overall) }} aria-label={`Overall ${p.overall}`}>
        <span className="cc-ovr-value">{p.overall}</span>
        <span className="cc-ovr-label">OVR</span>
        <OverallChange now={p.overall} start={p.overall_start} />
      </div>
      <div className="cc-player-facts">
        {pro ? (
          <>
            <Fact label="Born" value={p.birth_date ? bornText(p.birth_date) : 'Unknown'} />
            <Fact label="Experience" value={p.years_pro ? `${p.years_pro} ${p.years_pro === 1 ? 'season' : 'seasons'}` : 'Rookie'} />
            <Fact label="Ratings" value={p.source === 'generated' ? 'Generated by the game' : 'EA SPORTS Madden NFL 27'} wide />
          </>
        ) : (
          <>
            <Fact label="Seasons left" value={p.seasons_left > 0 ? String(p.seasons_left) : 'None'} />
            <Fact label="Enrolled" value={String(p.enrolled_season)} />
            <Fact label="Ratings" value={p.source === 'generated' ? 'Generated by the game' : 'EA SPORTS College Football 27'} wide />
          </>
        )}
      </div>
    </section>
  )
}

/** A pro's college: a link to the school's page when it is one of the world's teams. */
function College({ player: p }: { player: PlayerDetail }) {
  if (!p.college) return null
  const school = p.college_team
  if (!school) {
    return (
      <Text className="cc-player-line" c="dark.1">
        College: {p.college}
      </Text>
    )
  }
  return (
    <Link to="/teams/$key" params={{ key: school.key }} className="cc-team-link" aria-label={`College: ${school.school}`} data-testid="player-college">
      <TeamCrest abbr={school.abbr} colors={school.colors} size={32} />
      <span>
        <span className="cc-dim">College · </span>
        {school.school}
      </span>
      <ChevronGlyph />
    </Link>
  )
}

/** "1995-09-17" as "Sep 17, 1995" (read as a calendar date, not an instant). */
function bornText(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  if (!y || !m || !d) return iso
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' })
}

function Fact({ label, value, wide = false }: { label: string; value: string; wide?: boolean }) {
  return (
    <div data-wide={wide || undefined}>
      <div className="cc-label">{label}</div>
      <Text size="sm" fw={600} mt={2}>
        {value}
      </Text>
    </div>
  )
}

/** In a career (M6): his morale, how he fits his team's playbook (and the one he'd fit best), and
 * any injury. The base world has none of these. */
function CareerState({ player: p }: { player: PlayerDetail }) {
  const books = usePlaybooks().data
  const bookName = (key: string) => books?.offense.find((b) => b.key === key)?.name ?? books?.defense.find((b) => b.key === key)?.name ?? key
  const morale = p.morale ?? null
  const fit = p.scheme_fit ?? null
  const hurt = injuryText(p.injury, p.injury_weeks, p.season_ending)
  const pot = p.potential ?? null
  if (morale === null && fit === null && !hurt && !pot && !p.draft_watch) return null
  return (
    <section className="cc-career-state" aria-label="This season">
      {p.draft_watch && <DraftWatchTile key={p.id} player={p} />}
      {pot && (
        <div className="cc-career-tile" data-testid="player-potential">
          <div className="cc-label">{pot.own ? 'Potential (staff estimate)' : 'Potential (scouted)'}</div>
          <div className="cc-career-value" style={{ color: ratingColor(pot.value) }}>
            {pot.own ? (
              <>
                <span className="cc-num">{pot.value}</span> <span className="cc-potential-range">({pot.low}-{pot.high})</span>
              </>
            ) : (
              <span className="cc-num">
                {pot.low}-{pot.high}
              </span>
            )}
          </div>
          <div className="cc-career-sub">
            {pot.own
              ? `${traitWord(pot)} development. His projected peak overall${pot.value > p.overall ? `, ${pot.value - p.overall} above today` : ''}; the estimate sharpens the longer he is in your program.`
              : 'His projected peak overall as your staff scout it from outside his program.'}
          </div>
        </div>
      )}
      {hurt && (
        <div className="cc-career-tile" data-hurt>
          <div className="cc-label">Injury</div>
          <div className="cc-career-value">{hurt}</div>
        </div>
      )}
      {morale !== null && (
        <div className="cc-career-tile">
          <div className="cc-label">Morale</div>
          <div className="cc-career-value" style={{ color: moraleColor(morale) }}>
            {moraleWord(morale)} <span className="cc-num">{morale}</span>
          </div>
          <div className="cc-career-sub">Wins, playing time and his coach’s discipline move it.</div>
        </div>
      )}
      {fit && (
        <div className="cc-career-tile">
          <div className="cc-label">Scheme fit</div>
          <div className="cc-career-value" style={{ color: fit.fit === null ? undefined : ratingColor(fit.fit) }}>
            {fit.fit === null ? 'Not a factor' : (
              <>
                {playerFitWord(fit.fit)} <span className="cc-num">{fit.fit}</span>
              </>
            )}
          </div>
          <div className="cc-career-sub">
            {fit.fit === null ? `The ${bookName(fit.playbook)} doesn’t lean on his position.` : `In the ${bookName(fit.playbook)}.`}
            {fit.best && fit.best !== fit.playbook && fit.best_fit !== null && ` Best in the ${bookName(fit.best)} (${fit.best_fit}).`}
          </div>
        </div>
      )}
    </section>
  )
}

/** Previous and Next through the list he was opened from (a roster as sorted, the depth chart),
 * or else his team's roster. Each step replaces the page in the history, so Back still returns to
 * the list. On a computer the left and right arrow keys step too. */
function PlayerNav({ player: p }: { player: PlayerDetail }) {
  const remembered = recallPlayerList()
  if (remembered && remembered.ids.includes(p.id)) return <Steps id={p.id} list={remembered} />
  if (p.team) return <TeamSteps id={p.id} teamKey={p.team.key} />
  return null
}

function TeamSteps({ id, teamKey }: { id: number; teamKey: string }) {
  const team = useTeam(teamKey)
  if (!team.data || !team.data.roster.some((r) => r.id === id)) return null
  return <Steps id={id} list={playerList(team.data.roster, team.data.school)} />
}

function Steps({ id, list }: { id: number; list: PlayerList }) {
  const navigate = useNavigate()
  const at = list.ids.indexOf(id)
  const previous = at > 0 ? list.ids[at - 1] : undefined
  const next = at >= 0 && at < list.ids.length - 1 ? list.ids[at + 1] : undefined
  const go = (to: number | undefined) => {
    if (to !== undefined) void navigate({ to: '/players/$id', params: { id: String(to) }, replace: true })
  }
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return
      if (target && (['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable)) return
      if (document.querySelector('[role="dialog"]')) return
      if (event.key === 'ArrowLeft') go(previous)
      else if (event.key === 'ArrowRight') go(next)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
  if (list.ids.length < 2 || at < 0) return null
  const name = (to: number | undefined) => (to === undefined ? undefined : list.names[to])
  return (
    <nav className="cc-player-nav" aria-label="Players in this list">
      <Button variant="default" className="cc-player-step" disabled={previous === undefined} onClick={() => go(previous)} aria-label={previous === undefined ? 'Previous player' : `Previous: ${name(previous)}`} data-testid="player-prev">
        <span aria-hidden="true">‹</span>
        <span className="cc-player-step-name">{name(previous) ?? 'Previous'}</span>
      </Button>
      <span className="cc-player-nav-at">
        {at + 1} of {list.ids.length}
        {list.label && <span className="cc-player-nav-from">{list.label}</span>}
      </span>
      <Button variant="default" className="cc-player-step" data-next disabled={next === undefined} onClick={() => go(next)} aria-label={next === undefined ? 'Next player' : `Next: ${name(next)}`} data-testid="player-next">
        <span className="cc-player-step-name">{name(next) ?? 'Next'}</span>
        <span aria-hidden="true">›</span>
      </Button>
    </nav>
  )
}

/** A player of the user's who may leave early for the NFL Draft, is next in line, agreed to stay or
 * declared; with "Ask him to stay" (once a season) for one who may leave. */
function DraftWatchTile({ player: p }: { player: PlayerDetail }) {
  const ask = useAskToStay(p.id)
  const watch = p.draft_watch
  if (!watch) return null
  const stay = p.stay ?? null
  const pct = (x: number) => `${Math.round(x * 100)}%`
  const answered = ask.data ?? null
  return (
    <div className="cc-career-tile cc-draft-tile" data-status={watch.status} data-testid="player-draft-watch">
      <div className="cc-label">NFL Draft</div>
      <div className="cc-career-value">
        <DraftTag status={watch.status} />
      </div>
      <div className="cc-career-sub">
        {DRAFT_WATCH[watch.status].about}
        {watch.status === 'likely' && ` (${pct(watch.chance)} if he stays among the top prospects).`}
        {watch.status === 'watch' && '.'}
      </div>
      {stay?.can_ask && !answered && (
        <div className="cc-stay-ask">
          <Text size="sm">
            Ask him to stay another season: about a <b>{pct(stay.chance)}</b> chance he agrees. More playing time and a stronger program help; the bigger a prospect he is, the harder it gets. You can ask once a season.
          </Text>
          <Button onClick={() => ask.mutate()} loading={ask.isPending} data-testid="ask-to-stay">
            Ask him to stay
          </Button>
        </div>
      )}
      {answered && (
        <Alert color={answered.stays ? 'green' : 'orange'} variant="light" role="status" data-testid="stay-answer">
          {answered.message}
        </Alert>
      )}
      {!answered && stay?.asked && (
        <Text size="sm" c="dimmed" data-testid="stay-answer">
          {stay.asked === 'stays' ? 'He agreed to stay this season.' : `You asked him to stay this season (a ${pct(stay.chance)} chance); he still means to test the draft.`}
        </Text>
      )}
      {ask.error && (
        <Alert color="red" variant="light" role="alert">
          {errorText(ask.error)}
        </Alert>
      )}
    </div>
  )
}

function Ratings({ player: p }: { player: PlayerDetail }) {
  if (p.attributes.length === 0) {
    return (
      <Card withBorder padding="lg">
        <Text c="dimmed">No ratings for this player yet.</Text>
      </Card>
    )
  }
  return (
    <Stack component="section" gap="sm" aria-labelledby="ratings-title">
      <Title order={3} id="ratings-title">
        Ratings
      </Title>
      <div className="cc-attr-grid">
        {groupsFor(p.position, p.attributes).map((g) => (
          <AttributeCard key={g.group} group={g} highlight={isKeyGroup(p.position, g.group)} />
        ))}
      </div>
    </Stack>
  )
}

function AttributeCard({ group, highlight }: { group: AttributeGroup; highlight: boolean }) {
  const id = `group-${group.group}`
  return (
    <section className="cc-attr-card" data-key={highlight || undefined} aria-labelledby={id}>
      <h4 className="cc-attr-title" id={id}>
        {group.label}
      </h4>
      <ul className="cc-attr-list">
        {group.items.map((a) => (
          <li key={a.key} className="cc-attr-row">
            <span className="cc-attr-label">
              {a.label}
              <span className="cc-attr-abbr" aria-hidden="true">
                {a.abbr}
              </span>
            </span>
            <span className="cc-bar" aria-hidden="true">
              <span className="cc-bar-fill" style={{ width: `${Math.max(0, Math.min(99, a.value)) / 0.99}%`, background: ratingColor(a.value) }} />
            </span>
            <span className="cc-attr-value cc-num" style={{ color: ratingColor(a.value) }}>
              {a.value}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function ChevronGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ flexShrink: 0, opacity: 0.7 }}>
      <path d="m9 5.5 6.5 6.5L9 18.5" />
    </svg>
  )
}
