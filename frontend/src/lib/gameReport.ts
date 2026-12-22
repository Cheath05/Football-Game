import type { Drive, DriveResult, GameReport, Play, ScoringPlay, Side, TeamLine } from '../api/types'

// How the pages show a game's report (docs/ENGINE.md, "GameReport JSON"): periods, clocks, downs,
// tags, drive results, and the play-by-play grouped by period and drive.

/** The order a scoreboard lists the teams: the visitors first, the home team second. */
export const SIDES: readonly Side[] = ['away', 'home']

export function otherSide(side: Side): Side {
  return side === 'home' ? 'away' : 'home'
}

/** A team's colours as the crest and banner helpers take them. */
export function teamColors(team: TeamLine): [string, string] {
  return [team.color_primary, team.color_secondary]
}

/** FINAL, FINAL/OT, FINAL/2OT … */
export function finalLabel(overtimes: number): string {
  if (overtimes <= 0) return 'FINAL'
  return overtimes === 1 ? 'FINAL/OT' : `FINAL/${overtimes}OT`
}

/** A period's column in a line score: 1 2 3 4, then OT, 2OT, 3OT … */
export function periodLabel(period: number): string {
  if (period <= 4) return String(period)
  const ot = period - 4
  return ot === 1 ? 'OT' : `${ot}OT`
}

/** 1 → 1st, 2 → 2nd, 11 → 11th */
export function ordinal(n: number): string {
  const tens = n % 100
  const suffix = tens >= 11 && tens <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th'
  return `${n}${suffix}`
}

/** A period in words: "1st quarter", "Overtime", "2nd overtime". */
export function periodName(period: number): string {
  if (period <= 4) return `${ordinal(period)} quarter`
  const ot = period - 4
  return ot === 1 ? 'Overtime' : `${ordinal(ot)} overtime`
}

/** Seconds as minutes and seconds: 1912 → 31:52. */
export function clockTime(seconds: number): string {
  const whole = Math.max(0, Math.round(seconds))
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}

/** A figure as a box score prints it: whole numbers as they are, anything else (a half sack, a
 * passer rating) to one decimal. */
export function stat(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(1)
}

/** Yards per attempt, catch or punt, to one decimal; a dash with none. */
export function average(yards: number, count: number): string {
  return count > 0 ? (yards / count).toFixed(1) : '–'
}

/** A conversion rate as a whole percentage: "42%"; a dash with no attempts. */
export function rate(made: number, attempts: number): string {
  return attempts > 0 ? `${Math.round((100 * made) / attempts)}%` : '–'
}

/** "3rd & 7", "1st & Goal": null for a play without a down (kicks, tries, timeouts). */
export function downAndDistance(play: Pick<Play, 'down' | 'distance' | 'yardline'>): string | null {
  if (play.down === null || play.distance === null) return null
  const goal = play.distance >= 100 - play.yardline
  return `${ordinal(play.down)} & ${goal ? 'Goal' : play.distance}`
}

const KIND_NAMES: Partial<Record<Play['kind'], string>> = {
  kickoff: 'Kickoff',
  onside: 'Onside kick',
  punt: 'Punt',
  fg: 'Field goal',
  xp: 'Extra point',
  two_point: '2-point try',
  penalty: 'Penalty',
  timeout: 'Timeout',
  kneel: 'Kneel',
  spike: 'Spike',
}

/** Where a play starts and on what down: "3rd & 7 · UGA 34", or for a kick or a try what it is:
 * "Kickoff · MTST 35". */
export function situation(play: Play): string {
  const down = downAndDistance(play) ?? KIND_NAMES[play.kind] ?? null
  return [down, play.ball_on].filter(Boolean).join(' · ')
}

const TAG_LABELS: Record<string, string> = {
  td: 'TD',
  turnover: 'Turnover',
  first_down: '1st down',
  big: 'Big play',
  sack: 'Sack',
  fg: 'FG',
  punt: 'Punt',
  penalty: 'Penalty',
  fourth_down: '4th down',
  two_point: '2-pt',
  safety: 'Safety',
  blocked: 'Blocked',
  missed: 'Missed',
  injury: 'Injury',
}

/** A play's tag as its badge reads: "1st down", "Big play"; an unknown one as it came. */
export function tagLabel(tag: string): string {
  return TAG_LABELS[tag] ?? tag.replace(/_/g, ' ')
}

export type Tone = 'score' | 'bad' | 'good' | 'plain'

/** How a tag's badge is coloured: points (amber), the ball lost or a play gone wrong (red), a gain
 * worth noticing (green), the rest grey. */
export function tagTone(tag: string): Tone {
  if (tag === 'td' || tag === 'fg' || tag === 'safety' || tag === 'two_point') return 'score'
  if (tag === 'turnover' || tag === 'blocked' || tag === 'missed' || tag === 'injury' || tag === 'sack') return 'bad'
  if (tag === 'big' || tag === 'first_down' || tag === 'fourth_down') return 'good'
  return 'plain'
}

/** The order a play's badges are shown in: the points and the turnovers first. */
export function sortedTags(tags: readonly string[]): string[] {
  const rank: Record<Tone, number> = { score: 0, bad: 1, good: 2, plain: 3 }
  return [...tags].sort((a, b) => rank[tagTone(a)] - rank[tagTone(b)])
}

const RESULTS: Record<DriveResult, { label: string; short: string; tone: Tone }> = {
  TD: { label: 'Touchdown', short: 'TD', tone: 'score' },
  FG: { label: 'Field goal', short: 'FG', tone: 'score' },
  MISSED_FG: { label: 'Missed field goal', short: 'Missed FG', tone: 'bad' },
  PUNT: { label: 'Punt', short: 'Punt', tone: 'plain' },
  DOWNS: { label: 'Turnover on downs', short: 'Downs', tone: 'bad' },
  INT: { label: 'Interception', short: 'INT', tone: 'bad' },
  FUMBLE: { label: 'Fumble', short: 'Fumble', tone: 'bad' },
  SAFETY: { label: 'Safety', short: 'Safety', tone: 'bad' },
  HALF: { label: 'End of half', short: 'End of half', tone: 'plain' },
  GAME: { label: 'End of game', short: 'End of game', tone: 'plain' },
  BLOCKED_KICK: { label: 'Blocked kick', short: 'Blocked', tone: 'bad' },
}

/** How a drive ended, in words, and its badge's colour. */
export function driveResult(result: DriveResult): { label: string; short: string; tone: Tone } {
  return RESULTS[result] ?? { label: result, short: result, tone: 'plain' }
}

/** Whether a drive had no clock: college football's overtime (the NFL's is timed). */
const untimed = (drive: Drive) => drive.period > 4 && drive.start_clock === null

/** "4 plays, 75 yds, 1:54"; college overtime has no clock, so no time there. */
export function driveSummary(drive: Drive): string {
  const plays = `${drive.plays} ${drive.plays === 1 ? 'play' : 'plays'}`
  const yards = `${drive.yards} ${Math.abs(drive.yards) === 1 ? 'yd' : 'yds'}`
  return untimed(drive) ? `${plays}, ${yards}` : `${plays}, ${yards}, ${clockTime(drive.seconds)}`
}

/** A drive's time of possession: "1:54", or a dash in college overtime. */
export function driveTime(drive: Drive): string {
  return untimed(drive) ? '–' : clockTime(drive.seconds)
}

/** A play's call, short: "Gun Trips · Mesh vs 4-3 Over, Cover 3". */
export function callText(call: NonNullable<Play['call']>): string {
  const defense = [call.front, call.coverage, call.blitz && !/^(none|no blitz|-)$/i.test(call.blitz) ? call.blitz : null].filter(Boolean)
  const offense = [call.formation, call.play].filter(Boolean).join(' · ')
  return defense.length ? `${offense} vs ${defense.join(', ')}` : offense
}

export const SCORE_KINDS: Record<ScoringPlay['kind'], string> = { TD: 'TD', FG: 'FG', SAFETY: 'Safety', DEF_2PT: 'Def. 2-pt' }

/** Who leads after a score: "UGA leads 14–7", "Tied 24–24". */
export function leader(report: GameReport, home: number, away: number): string {
  if (home === away) return `Tied ${home}–${away}`
  return home > away ? `${report.home.abbr} leads ${home}–${away}` : `${report.away.abbr} leads ${away}–${home}`
}

export interface PlayGroup {
  drive: Drive | null // null: plays outside a drive (kickoffs, the end of a period)
  continued: boolean // the drive began in an earlier period
  plays: Play[]
}

export interface PeriodPlays {
  period: number
  groups: PlayGroup[]
}

/** The play-by-play by period, and within a period by drive, in the order the plays were run. A drive
 * that runs on into the next period shows up in both, the second time as ``continued``. */
export function playsByPeriod(report: GameReport): PeriodPlays[] {
  const drives = new Map(report.drives.map((d) => [d.n, d]))
  const begun = new Set<number>()
  const periods: PeriodPlays[] = []
  let lastDrive: number | null | undefined
  for (const play of report.plays) {
    let period = periods.at(-1)
    if (!period || period.period !== play.period) {
      period = { period: play.period, groups: [] }
      periods.push(period)
      lastDrive = undefined
    }
    if (play.drive !== lastDrive || period.groups.length === 0) {
      const drive = play.drive === null ? null : (drives.get(play.drive) ?? null)
      period.groups.push({ drive, continued: play.drive !== null && begun.has(play.drive), plays: [] })
      if (play.drive !== null) begun.add(play.drive)
      lastDrive = play.drive
    }
    period.groups.at(-1)!.plays.push(play)
  }
  return periods
}

/** The plays that changed the score (a touchdown, a try, a field goal, a safety): their numbers. */
export function scoringPlays(plays: readonly Play[]): Set<number> {
  const scored = new Set<number>()
  let home = 0
  let away = 0
  for (const play of plays) {
    if (play.home !== home || play.away !== away) scored.add(play.n)
    home = play.home
    away = play.away
  }
  return scored
}
