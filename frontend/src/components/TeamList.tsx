import { Text } from '@mantine/core'
import { useMemo } from 'react'

import type { Conference, Level, TeamSummary } from '../api/types'
import { ratingColor, tierName } from '../lib/players'
import { teamMatcher } from '../lib/teamSearch'
import TeamCrest from './TeamCrest'

/** Every team of the given divisions, conference by conference (FBS first, then FCS, as the server
 * orders them), narrowed by ``query``: the exhibition's team picker and a new career's school.
 * ``taken`` names a team that can't be picked, and why ("the away team"). */
export default function TeamList({ conferences, levels = ['FBS', 'FCS'], query, value, taken, onPick }: {
  conferences: readonly Conference[]
  levels?: readonly Level[]
  query: string
  value: string | null
  taken?: { key: string; why: string } | null
  onPick: (key: string) => void
}) {
  const matches = useMemo(() => teamMatcher(query), [query])
  const shown = useMemo(
    () =>
      levels
        .map((level) => ({
          level,
          conferences: conferences
            .filter((c) => c.level === level)
            .map((c) => ({ ...c, teams: c.teams.filter(matches) }))
            .filter((c) => c.teams.length > 0),
        }))
        .filter((l) => l.conferences.length > 0),
    [conferences, levels, matches],
  )
  const found = shown.reduce((n, l) => n + l.conferences.reduce((m, c) => m + c.teams.length, 0), 0)
  const prestige = conferences.some((c) => c.teams.some((t) => t.prestige != null))
  return (
    <div className="cc-team-list">
      {shown.map(({ level, conferences: listed }) => (
        <section key={level} aria-label={`${level} teams`}>
          {levels.length > 1 && <h3 className="cc-picker-level">{level}</h3>}
          {listed.map((c) => (
            <div key={c.key} role="group" aria-label={c.short_name}>
              <div className="cc-picker-conf">
                <span>{c.short_name}</span>
                <span className="cc-label">{level === 'FBS' && prestige ? 'OVR · PRS' : tierName(c.tier)}</span>
              </div>
              {c.teams.map((t) => (
                <TeamOption
                  key={t.key}
                  team={t}
                  fbs={level === 'FBS'}
                  prestige={prestige}
                  active={t.key === value}
                  taken={taken?.key === t.key ? taken.why : null}
                  onPick={onPick}
                />
              ))}
            </div>
          ))}
        </section>
      ))}
      {found === 0 && (
        <Text c="dimmed" p="md" aria-live="polite">
          No team matches “{query.trim()}”.
        </Text>
      )}
    </div>
  )
}

function TeamOption({ team, fbs, prestige, active, taken, onPick }: {
  team: TeamSummary
  fbs: boolean
  prestige: boolean // show the program's prestige beside its rating (when the server sends it)
  active: boolean
  taken: string | null // why it can't be picked
  onPick: (key: string) => void
}) {
  const rating = fbs ? (team.rating?.overall ?? null) : team.fcs_rating
  return (
    <button
      type="button"
      className="cc-team-row cc-pick-option"
      data-active={active || undefined}
      aria-pressed={active}
      disabled={taken !== null}
      aria-label={`${team.school} ${team.nickname}${taken ? `: already ${taken}` : ''}`}
      onClick={() => onPick(team.key)}
    >
      <TeamCrest abbr={team.abbr} colors={team.colors} size={40} />
      <span className="cc-team-row-name">
        <span className="cc-team-row-school">{team.school}</span>
        <span className="cc-team-row-nickname">{taken ? `Already ${taken}` : team.nickname}</span>
      </span>
      <span className="cc-pick-figures">
        <span className="cc-num cc-pick-rating" title={fbs ? 'Overall rating' : 'FCS rating'} style={{ color: rating === null ? 'var(--cc-dim)' : ratingColor(rating) }}>
          {rating ?? '–'}
        </span>
        {fbs && prestige && (
          <span className="cc-num cc-pick-prestige" title="Prestige">
            {team.prestige ?? '–'}
          </span>
        )}
      </span>
    </button>
  )
}
