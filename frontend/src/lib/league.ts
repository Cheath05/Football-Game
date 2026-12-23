// Which league the user coaches in (CareerMeta.league), and what the pages say differently for it:
// an NFL user has an owner, a division and byes where a college coach has an athletic director, a
// conference and open dates.
import { useCareer } from '../api/hooks'
import type { GameLine, League, LiveStartRequest, SaveMeta } from '../api/types'

/** The league a save's career coaches in (a save from before the NFL careers is college's). */
export function careerLeague(meta: SaveMeta | undefined): League {
  const row = meta?.career as { league?: unknown } | null | undefined
  return row?.league === 'nfl' ? 'nfl' : 'ncaa'
}

/** The league the user coaches in now ("ncaa" without a career). */
export function useLeague(): League {
  return careerLeague(useCareer().data?.meta)
}

/** Whom he answers to. */
export function bossOf(league: League | undefined): string {
  return league === 'nfl' ? 'owner' : 'athletic director'
}

/** A game's page: the two leagues' games have their own ids. */
export function gamePath(game: Pick<GameLine, 'league'>): '/nfl/games/$id' | '/games/$id' {
  return game.league === 'nfl' ? '/nfl/games/$id' : '/games/$id'
}

/** What POST /api/live takes to watch the coming game. */
export function watchRequest(game: Pick<GameLine, 'game_id' | 'league'>): LiveStartRequest {
  return game.league === 'nfl' ? { game_id: game.game_id, league: 'nfl' } : { game_id: game.game_id }
}

const ROUNDS: Record<number, string> = { 19: 'Wild Card', 20: 'Divisional Round', 21: 'Conference Championships', 22: 'Super Bowl' }

/** A week's name: "Week 5"; the NFL's playoff rounds by name. */
export function weekName(week: number, league: League | undefined): string {
  return (league === 'nfl' && ROUNDS[week]) || `Week ${week}`
}

/** "9-7", or "9-7-1" with a tie. */
export function recordText(r: { wins: number; losses: number; ties?: number }): string {
  return r.ties ? `${r.wins}-${r.losses}-${r.ties}` : `${r.wins}-${r.losses}`
}
