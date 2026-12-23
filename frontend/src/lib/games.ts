import type { GameLine, GameTeam, Side, TeamBrief, TeamSeason } from '../api/types'
import { periodLabel } from './gameReport'

// How the season's pages show a game in a list: its week and date, the result from one team's side,
// and who's ranked.

/** "Week 5" (the calendar's weeks start at 0). */
export function weekLabel(week: number): string {
  return `Week ${week}`
}

/** An ISO date as a short day: "Sat, Sep 26". Read at noon, so no time zone moves it. */
export function shortDate(iso: string): string {
  const day = new Date(`${iso.slice(0, 10)}T12:00:00`)
  return Number.isNaN(day.getTime()) ? iso : day.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })
}

/** A team's colours as the crest takes them. */
export function briefColors(team: TeamBrief): [string, string] {
  return [team.color_primary, team.color_secondary]
}

/** "#12 ", or nothing for an unranked team. */
export function rankPrefix(rank: number | null | undefined): string {
  return rank ? `#${rank} ` : ''
}

/** Overtime as the result line says it: "", " (OT)", " (2OT)". */
export function overtimeSuffix(overtimes: number): string {
  return overtimes > 0 ? ` (${periodLabel(4 + overtimes)})` : ''
}

/** Which side a team is on in a game, or null if it isn't playing. */
export function sideOf(game: GameLine, team: string | null | undefined): Side | null {
  if (!team) return null
  return game.home.key === team ? 'home' : game.away.key === team ? 'away' : null
}

/** The winner of a final game (null for a tie: the NFL's regular season has them). */
export function winnerOf(game: GameLine): Side | null {
  if (game.status !== 'final' || game.home.score === null || game.away.score === null || game.home.score === game.away.score) return null
  return game.home.score > game.away.score ? 'home' : 'away'
}

export interface Matchup {
  side: Side
  us: GameTeam
  them: GameTeam
  where: 'vs' | 'at' // a neutral site is "vs", with the site flagged
}

/** The game from one team's side: who it plays, home or away. */
export function matchup(game: GameLine, team: string): Matchup | null {
  const side = sideOf(game, team)
  if (!side) return null
  const other: Side = side === 'home' ? 'away' : 'home'
  return { side, us: game[side], them: game[other], where: side === 'home' || game.neutral ? 'vs' : 'at' }
}

/** A final game from one team's side: "W 31–24 (OT)", with the outcome for colouring. */
export function resultFor(game: GameLine, team: string): { outcome: 'W' | 'L' | 'T'; text: string } | null {
  const m = matchup(game, team)
  if (!m || game.status !== 'final' || m.us.score === null || m.them.score === null) return null
  const winner = winnerOf(game)
  const outcome = winner === null ? 'T' : winner === m.side ? 'W' : 'L'
  return { outcome, text: `${outcome} ${m.us.score}–${m.them.score}${overtimeSuffix(game.overtimes)}` }
}

/** How a season ended in a word or two: "Champion", "CFP Quarterfinals", "Won the Rose Bowl". */
export function seasonFinish(s: TeamSeason): string {
  if (s.cfp_result === 'champion') return 'National champion'
  if (s.cfp_result) return `CFP: out in the ${s.cfp_result}`
  if (s.bowl) return `${s.bowl_result === 'W' ? 'Won' : s.bowl_result === 'L' ? 'Lost' : 'Played'} the ${s.bowl}`
  return '–'
}

