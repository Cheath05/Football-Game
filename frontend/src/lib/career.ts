import type { SaveMeta } from '../api/types'
import { longDate } from './format'

// What a save's metadata says about its career, for the slot cards and the header. The career's
// state is the save's `career` meta row (docs/SEASON.md, CareerMeta); each field is looked for there
// first, then under its likely names at the top (a save from before M3), and left out when it isn't
// there.

function text(value: unknown): string | null {
  if (typeof value === 'string') return value.trim() || null
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  return null
}

/** The career's own row, when the save has one. */
function careerRow(meta: SaveMeta): Record<string, unknown> {
  const row = meta.career
  return row && typeof row === 'object' && !Array.isArray(row) ? (row as Record<string, unknown>) : {}
}

function first(meta: SaveMeta, ...keys: string[]): string | null {
  const row = careerRow(meta)
  for (const key of keys) {
    const found = text(row[key]) ?? text(meta[key])
    if (found) return found
  }
  return null
}

/** The key of the team the career coaches ("ohio-state"), when the save says. */
export function careerTeam(meta: SaveMeta): string | null {
  return text(careerRow(meta).team)
}

/** The season the career is in (2026), when the save says. */
export function careerSeason(meta: SaveMeta): number | null {
  const season = Number(careerRow(meta).season)
  return Number.isInteger(season) && season > 0 ? season : null
}

/** The school the career coaches, when the save says. */
export function careerSchool(meta: SaveMeta): string | null {
  return first(meta, 'school', 'team', 'team_name', 'program')
}

/** The school, or "Career" while the save doesn't say. */
export function careerName(meta: SaveMeta): string {
  return careerSchool(meta) ?? 'Career'
}

/** A short form of it for a crest, when the save has one ("OSU"). */
export function careerAbbr(meta: SaveMeta): string | null {
  return first(meta, 'abbr', 'abbreviation', 'school_abbr', 'team_abbr')
}

/** One line about it: the coach, the season, the record and the date, as far as the save says. */
export function careerDetail(meta: SaveMeta): string {
  const coach = first(meta, 'coach', 'coach_name')
  const season = first(meta, 'season')
  const record = first(meta, 'record')
  const date = first(meta, 'game_date', 'date')
  return [coach, season && `${season} season`, record, date && longDate(date)].filter(Boolean).join(' · ')
}
