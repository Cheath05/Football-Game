// The NFL season's pages (docs/NFL.md "What's built", N2b): GET /api/nfl/* (backend
// src/cfbcoach/api/nfl.py, nfl/queries.py). Its own file, like api/league.ts.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import { useCareer } from './hooks'
import type { LeadersOut } from './league'
import type { GameLine, GameReport, GameTeam, TeamBrief } from './types'

/** An NFL team in a game: its record ("10-6-1") and its playoff seed once the field is set. */
export type NflGameTeam = GameTeam & { seed: number | null }

/** An NFL game in a list (a GameLine, so GameCard shows it), with its playoff round and site. */
export interface NflGame extends Omit<GameLine, 'home' | 'away'> {
  kind: 'regular' | 'playoff'
  round: 'wild-card' | 'divisional' | 'conference' | 'super-bowl' | null
  site: string | null
  division_game: boolean
  watch: 'live' | 'again' | null // the coming game day's can be watched, a finished one again
  home: NflGameTeam
  away: NflGameTeam
}

export interface NflWeek {
  week: number
  label: string // "Week 7", "Wild Card", "Super Bowl LXI"
  date: string
  played: boolean
}

/** GET /api/nfl/scoreboard?season=&week= */
export interface NflScoreboardOut {
  season: number
  seasons: number[]
  week: number | null // null: no NFL games this season (see note)
  weeks: NflWeek[]
  games: NflGame[]
  byes: TeamBrief[]
  coming: { date: string; week: number } | null // the game day whose games can be watched now
  game_of_week: number | null // the week's best game, by the power rankings going into it
  favorite: string | null // the user's favourite team
  note: string | null // e.g. the NFL starts next season in a save from before it
}

export type Clinched = 'division' | 'playoffs' | null

export interface NflStandingsRow {
  team: TeamBrief
  w: number
  l: number
  t: number
  pct: number
  record: string
  division: string
  conference: string
  home: string
  away: string
  pf: number
  pa: number
  diff: number
  streak: string
  seed: number | null
  clinched: Clinched
}

export interface NflSeed {
  seed: number
  team: TeamBrief
  record: string
  division_winner?: boolean
}

export interface NflPowerRow {
  rank: number
  team: TeamBrief
  rating: number
  record: string
  previous: number | null
}

/** GET /api/nfl/standings?season= */
export interface NflStandingsOut {
  season: number
  seasons: number[]
  final: boolean // the regular season is over: the seeds are set
  conferences: {
    key: string
    name: string
    divisions: { name: string; rows: NflStandingsRow[] }[]
    seeds: NflSeed[]
  }[]
  power: NflPowerRow[]
  note: string | null
}

export interface NflAwardEntry {
  rank: number
  slot: string
  player: { id: number; name: string; position: string }
  team: TeamBrief | null
  line: string
}

/** GET /api/nfl/playoffs?season= */
export interface NflPlayoffsOut {
  season: number
  seasons: number[]
  provisional: boolean // the seeds as they stand (the regular season isn't over)
  seeds: Record<string, NflSeed[]>
  rounds: { key: string; name: string; dates: string[]; games: NflGame[] }[]
  super_bowl: {
    name: string
    number: number
    date: string
    stadium: string
    city: string
  }
  champion: TeamBrief | null
  mvp: NflAwardEntry[]
  history: {
    season: number
    name: string
    game_id: number
    champion: TeamBrief
    runner_up: TeamBrief
    score: string
    site: string | null
  }[]
  note: string | null
}

/** GET /api/nfl/teams/{key}?season= */
export interface NflTeamSeasonOut {
  team: NflGameTeam
  season: number
  seasons: number[]
  record: string
  place: string // "2nd in the AFC West"
  seed: number | null
  clinched: Clinched
  division: { name: string; rows: NflStandingsRow[] }
  games: NflGame[]
  stats: { key: string; label: string; value: number }[]
  leaders: {
    group: string
    player: { id: number; name: string; position: string }
    value: number
    shown: string
    line: string
  }[]
  note: string | null
}

/** GET /api/nfl/awards?season= */
export interface NflAwardsOut {
  season: number
  seasons: number[]
  awards: {
    key: string
    name: string
    winner: NflAwardEntry
    finalists: NflAwardEntry[]
  }[]
  all_pro: { team: number; players: NflAwardEntry[] }[]
  all_pro_date: string
  honors_date: string
}

/** GET /api/nfl/around: Home's card (null: the world has no NFL). */
export interface NflAroundOut {
  season: number
  label: string | null
  date: string | null
  results: NflGame[]
  next_date: string | null
  upcoming: NflGame[]
  power: NflPowerRow[]
  champion: { season: number; team: TeamBrief; name: string } | null
  kickoff: string
  super_bowl: string
  today: string
  note: string | null
  started: boolean
  favorite: NflFavoriteCard | null
}

/** The favourite team on Home's card. */
export interface NflFavoriteCard {
  team: NflGameTeam
  place: string | null // "2nd in the AFC West"; null before its first game
  last: NflGame | null
  next: NflGame | null
}

/** GET and PUT /api/nfl/favorite */
export interface NflFavoriteOut {
  team: string | null
  teams: TeamBrief[] // the 32, by city
}

const retry = (count: number, error: Error) => !(error instanceof ApiError && error.answered && error.status < 500) && count < 2
const useLoaded = () => useCareer().data !== undefined

function query(path: string, params: Record<string, number | undefined>): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined) q.set(k, String(v))
  const qs = q.toString()
  return `/nfl/${path}${qs ? `?${qs}` : ''}`
}

export const useNflScoreboard = (week?: number, season?: number) =>
  useQuery({
    queryKey: ['nfl', 'scoreboard', season ?? null, week ?? null],
    queryFn: () => api.get<NflScoreboardOut>(query('scoreboard', { season, week })),
    placeholderData: keepPreviousData,
    retry,
    enabled: useLoaded(),
  })

export const useNflStandings = (season?: number) =>
  useQuery({
    queryKey: ['nfl', 'standings', season ?? null],
    queryFn: () => api.get<NflStandingsOut>(query('standings', { season })),
    placeholderData: keepPreviousData,
    retry,
    enabled: useLoaded(),
  })

export const useNflPlayoffs = (season?: number) =>
  useQuery({
    queryKey: ['nfl', 'playoffs', season ?? null],
    queryFn: () => api.get<NflPlayoffsOut>(query('playoffs', { season })),
    placeholderData: keepPreviousData,
    retry,
    enabled: useLoaded(),
  })

export const useNflTeamSeason = (key: string, enabled = true) =>
  useQuery({
    queryKey: ['nfl', 'team', key],
    queryFn: () => api.get<NflTeamSeasonOut>(`/nfl/teams/${encodeURIComponent(key)}`),
    retry,
    enabled: useLoaded() && enabled,
  })

export const useNflGame = (id: number) =>
  useQuery({
    queryKey: ['nfl', 'game', id],
    queryFn: () => api.get<GameReport>(`/nfl/games/${id}`),
    retry,
    enabled: useLoaded() && Number.isInteger(id) && id > 0,
  })

export const useNflAwards = (season?: number) =>
  useQuery({
    queryKey: ['nfl', 'awards', season ?? null],
    queryFn: () => api.get<NflAwardsOut>(query('awards', { season })),
    placeholderData: keepPreviousData,
    retry,
    enabled: useLoaded(),
  })

export const useNflLeaders = (season?: number, enabled = true) =>
  useQuery({
    queryKey: ['nfl', 'leaders', season ?? null],
    queryFn: () => api.get<LeadersOut>(query('leaders', { season })),
    placeholderData: keepPreviousData,
    retry,
    enabled: useLoaded() && enabled,
  })

export const useNflAround = () =>
  useQuery({
    queryKey: ['nfl', 'around'],
    queryFn: () => api.get<NflAroundOut | null>('/nfl/around'),
    retry,
    enabled: useLoaded(),
  })

export const useNflFavorite = () =>
  useQuery({
    queryKey: ['nfl', 'favorite'],
    queryFn: () => api.get<NflFavoriteOut>('/nfl/favorite'),
    retry,
    enabled: useLoaded(),
  })

/** Pick the favourite NFL team: its card, its news' mark and the Sim to list follow. */
export function useSetNflFavorite() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (team: string | null) => api.put<NflFavoriteOut>('/nfl/favorite', { team }),
    onSuccess: (out) => {
      client.setQueryData(['nfl', 'favorite'], out)
      return client.invalidateQueries()
    },
  })
}
