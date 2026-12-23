import { Alert, Skeleton, Stack, Text } from '@mantine/core'

import { errorText } from '../api/client'
import { useStartClubs } from '../api/hooks'
import type { CareerMode, StartClub } from '../api/types'
import { briefColors } from '../lib/games'
import { clubName, dollars } from '../lib/nfl'
import { ratingColor } from '../lib/players'
import TeamCrest from './TeamCrest'

/** A new NFL career's club (docs/NFL.md, N4a): coach mode's few openings, the weaker clubs, or in a
 * classic career all 32 by division; each with its rating and place in the league, last season's
 * real record, its cap room and the wins its owner expects. */
export default function ClubPicker({ mode, value, onPick }: { mode: CareerMode; value: string | null; onPick: (key: string) => void }) {
  const clubs = useStartClubs()
  if (clubs.error) {
    return (
      <Alert color="red" variant="light">
        {errorText(clubs.error)}
      </Alert>
    )
  }
  const data = clubs.data
  if (!data) return <Skeleton h={400} />
  const row = (c: StartClub) => <Club key={c.team.key} club={c} last={data.last_season} active={c.team.key === value} onPick={() => onPick(c.team.key)} />
  if (mode === 'coach') {
    const open = data.divisions.flatMap((d) => d.clubs).filter((c) => c.opening)
    return (
      <Stack gap="sm" p="md">
        <Text size="sm" c="dimmed">
          These clubs are looking for a head coach and general manager. Win, and the better ones will call.
        </Text>
        <div className="cc-openings" role="radiogroup" aria-label="Openings">
          {open.map(row)}
        </div>
      </Stack>
    )
  }
  return (
    <Stack gap="sm" p="md">
      <Text size="sm" c="dimmed">
        You coach the club and run its front office. OVR is the roster’s rating, with its place in the league beside it.
      </Text>
      {data.divisions.map((d) => (
        <section key={d.name} aria-label={d.name}>
          <h3 className="cc-stat-title cc-club-division">{d.name}</h3>
          <div className="cc-openings" role="radiogroup" aria-label={d.name}>
            {d.clubs.map(row)}
          </div>
        </section>
      ))}
    </Stack>
  )
}

const wins = (n: number) => `${Math.round(n)} wins expected`

function Club({ club: c, last, active, onPick }: { club: StartClub; last: number; active: boolean; onPick: () => void }) {
  return (
    <button type="button" role="radio" aria-checked={active} className="cc-team-row cc-pick-option cc-opening" data-active={active || undefined} data-club={c.team.key} onClick={onPick} aria-label={clubName(c.team)}>
      <TeamCrest abbr={c.team.abbr} colors={briefColors(c.team)} size={40} />
      <span className="cc-team-row-name">
        <span className="cc-team-row-school">{clubName(c.team)}</span>
        <span className="cc-club-facts">
          {[c.last_season && `${c.last_season} in ${last}`, c.cap_room !== null && `${dollars(c.cap_room)} cap room`, wins(c.expected_wins)].filter(Boolean).join(' · ')}
        </span>
      </span>
      <Figures club={c} />
    </button>
  )
}

function Figures({ club: c }: { club: StartClub }) {
  return (
    <span className="cc-figures">
      <span className="cc-figure">
        <span className="cc-num" style={{ color: c.team.overall === null ? 'var(--cc-dim)' : ratingColor(c.team.overall) }}>
          {c.team.overall ?? '–'}
        </span>
        <span className="cc-figure-label">OVR</span>
      </span>
      <span className="cc-figure">
        <span className="cc-num">{c.rank}</span>
        <span className="cc-figure-label">OF 32</span>
      </span>
    </span>
  )
}

/** The club picked, on the last step. */
export function PickedClub({ club: key }: { club: string }) {
  const data = useStartClubs().data
  const c = data?.divisions.flatMap((d) => d.clubs).find((x) => x.team.key === key)
  if (!c || !data) return <Skeleton h={64} />
  return (
    <div className="cc-new-school">
      <TeamCrest abbr={c.team.abbr} colors={briefColors(c.team)} size={56} />
      <div className="cc-new-school-text">
        <span className="cc-new-school-name">{clubName(c.team)}</span>
        <span className="cc-dim">
          {c.division} · {wins(c.expected_wins)}
        </span>
      </div>
      <Figures club={c} />
    </div>
  )
}
