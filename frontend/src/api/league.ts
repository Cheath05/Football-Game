// The wider world: the national leaders (GET /api/leaders), the rivalry trophies (GET
// /api/trophies) and the quick-results setting (GET/PUT /api/settings/quick-results). Its own file,
// so the shared types and hooks stay as they are. The AD's goals come with GET /api/coach (coach.ts).
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import { useCareer } from './hooks'
import type { HonourPlayer, TeamBrief } from './types'

export interface LeagueConference {
  key: string
  short_name: string // "Big Ten"
  name: string // "Big Ten Conference"
}

export interface Leader {
  rank: number
  player: HonourPlayer
  team: TeamBrief
  value: number
  shown: string // "3,412", "171.4"
  line: string // "212/318 (66.7%), 27 TD, 6 INT · 10 games"
}

export interface LeaderStat {
  key: string
  label: string
  group: string // Passing, Rushing, Receiving, Defense
  leaders: Leader[]
}

/** GET /api/leaders. */
export interface LeadersOut {
  season: number
  seasons: number[] // newest first
  current: boolean // the season being played
  conference: string | null // null: the whole FBS
  conferences: LeagueConference[]
  min_rating_attempts: number
  categories: LeaderStat[]
}

export interface TrophyMeeting {
  season: number
  game_id: number
  date: string
  home: string
  away: string
  home_score: number | null
  away_score: number | null
  winner: string | null
}

export interface Trophy {
  key: string
  name: string // "Paul Bunyan Trophy"
  rivalry: string | null // the game's own name when it differs ("Big Game")
  teams: TeamBrief[]
  holder: TeamBrief | null // null: not played yet in this career
  held_since: number | null
  series: { team: string; wins: number }[]
  meetings: TrophyMeeting[] // newest first
  next_game: { game_id: number; date: string; season: number } | null
}

export interface TrophyWon {
  key: string
  name: string
  game_id: number
  school: string
  opponent: TeamBrief
}

/** GET /api/trophies. */
export interface TrophiesOut {
  team: TeamBrief
  trophies: Trophy[]
  yours: string[] // keys of the trophies the user's school plays for
  holding: string[] // ...and of those it holds
  won: { season: number; trophies: TrophyWon[] }[] // newest first
}

/** GET /api/settings/quick-results. */
export interface QuickResults {
  on: boolean
  own: string // the user's conference: always followed
  followed: string[]
  conferences: LeagueConference[]
}

const retry = (count: number, error: Error) => !(error instanceof ApiError && error.answered && error.status < 500) && count < 2
const useLoaded = () => useCareer().data !== undefined

/** The FBS leaders, this season (season undefined) or a past one, in all of the FBS or a conference. */
export const useLeaders = (season?: number, conference?: string) =>
  useQuery({
    queryKey: ['leaders', season ?? null, conference ?? null],
    queryFn: () => {
      const q = new URLSearchParams()
      if (season !== undefined) q.set('season', String(season))
      if (conference) q.set('conference', conference)
      const qs = q.toString()
      return api.get<LeadersOut>(`/leaders${qs ? `?${qs}` : ''}`)
    },
    placeholderData: keepPreviousData,
    retry,
    enabled: useLoaded(),
  })

/** Every rivalry trophy, who holds it, and the user's. */
export const useTrophies = () => useQuery({ queryKey: ['trophies'], queryFn: () => api.get<TrophiesOut>('/trophies'), retry, enabled: useLoaded() })

export const useQuickResults = () =>
  useQuery({ queryKey: ['settings', 'quick-results'], queryFn: () => api.get<QuickResults>('/settings/quick-results'), retry, enabled: useLoaded() })

export function useSetQuickResults() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { on: boolean; followed: string[] }) => api.put<QuickResults>('/settings/quick-results', body),
    onSuccess: (out) => client.setQueryData(['settings', 'quick-results'], out),
  })
}

/** A game's trophy, if it is a trophy game: by its id among each trophy's meetings and next game. */
export function trophyOfGame(data: TrophiesOut | undefined, gameId: number): Trophy | undefined {
  return data?.trophies.find((t) => t.next_game?.game_id === gameId || t.meetings.some((m) => m.game_id === gameId))
}

/** "Michigan holds it · series 2-1" (the series in this career), or that it's up for grabs. */
export function trophyStatus(t: Trophy): string {
  if (!t.holder) return 'Up for grabs: not yet played in this career'
  const [a, b] = t.series
  const name = (key: string) => t.teams.find((x) => x.key === key)?.school ?? key
  const lead = a.wins === b.wins ? `series tied ${a.wins}-${b.wins}` : a.wins > b.wins ? `${name(a.team)} leads ${a.wins}-${b.wins}` : `${name(b.team)} leads ${b.wins}-${a.wins}`
  return `${t.holder.school} holds it · ${lead}`
}
