// The coach career (M9): docs/SEASON.md, "M9 coach career". Its own file, so the shared types and
// hooks stay as they are: GET /api/coach, the offers (accept or decline), retiring, and the
// "allow firing" setting of a classic career.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import { useCareer, useInvalidateAll } from './hooks'
import type { CfpFormat, League } from './types'

export type CoachStatus = 'employed' | 'unemployed' | 'retired'

export interface HotSeat {
  value: number // 0-100
  label: string // Secure, Warm, Hot, On the brink
  expected_wins: number // the athletic director's
  goal: string | null
  wins: number
  losses: number
  ties?: number
  projected_wins: number
  firing: boolean // whether he can be fired
  goals_heat?: number // the AD's goals this season: + hotter, - cooler
  last_goals_heat?: number // last season's goals at this school
}

export type GoalStatus = 'met' | 'missed' | 'on_track' | 'behind' | 'open' | 'not_started' | 'in_progress'

/** One of the athletic director's goals this season, with its progress. */
export interface AdGoal {
  kind: string // wins, playoff, bowl, conference_title, conference_top, rival, recruiting
  text: string // "Win 8 games"
  status: GoalStatus
  progress: string // "6 of 8 wins, 3 games left"
}

/** The AD's goals (GET /api/coach's ``goals``). */
export interface AdGoals {
  season: number
  school: string
  starts_next_season: boolean
  goals: AdGoal[]
  heat: number // on the hot seat now: + hotter, - cooler
  last: { season: number; met: number; total: number; heat: number } | null
  effects: { heat_per_missed: number; heat_per_met: number; heat_cap: number; reputation_per_met: number; reputation_per_missed: number }
}

export interface GoalResult {
  kind: string
  text: string
  met: boolean
  progress: string
}

export interface CoachContract {
  years: number
  salary: number // US cents a year
  buyout: number // what the school would pay to fire him now
}

export interface JobOffer {
  league?: League
  team: string
  school: string
  prestige: number // an NFL club's: its roster's standing in the league, 0-100
  salary: number
  years: number
  expires: string // date
  status: string
}

export interface CoachSeason {
  league?: League
  season: number
  team: string
  school: string
  wins: number
  losses: number
  conf_wins: number
  conf_losses: number
  expected_wins: number | null
  conference_champion: boolean
  bowl: string | null
  bowl_result: string | null
  cfp_seed: number | null
  cfp_result: string | null
  ap_rank: number | null
  reputation: number
  outcome: 'coached' | 'fired' | 'left'
  note: string | null
  goals?: GoalResult[] // the AD's (or owner's) goals that season, and which were met
  // An NFL season's (conf_wins and conf_losses are the division's, conference_champion the AFC's or NFC's)
  ties?: number
  division_champion?: boolean
  playoff_seed?: number | null
  playoff_wins?: number
  playoff_result?: string | null // "Lost in the Divisional Round"
  champion?: boolean // the Super Bowl
}

/** His record in one league. */
export interface LeagueRecord {
  league: League
  name: string // "College", "NFL"
  seasons: number
  wins: number
  losses: number
  ties: number
  titles: number // national titles, or Super Bowls
  teams: string[]
}

export interface CareerSummary {
  seasons: number
  wins: number
  losses: number
  conference_titles: number
  bowls: number
  bowl_wins: number
  playoffs: number
  national_titles: number
  schools: string[]
  fired: number
  ties?: number
  super_bowls?: number
  division_titles?: number
  nfl_playoffs?: number
  nfl_playoff_wins?: number
  leagues?: LeagueRecord[] // by league, once he has coached in the NFL
}

/** GET /api/coach. */
export interface CoachOut {
  name: string
  mode: 'classic' | 'coach'
  league?: League // where he coaches, or coached last
  status: CoachStatus
  team: string | null // his school's key, while employed
  school: string | null
  reputation: number // 0-100
  contract: CoachContract | null
  hot_seat: HotSeat | null
  firing: boolean
  offers: JobOffer[] // the open ones
  history: CoachSeason[] // newest first
  summary: CareerSummary
  goals?: AdGoals | null // the athletic director's goals, while he has a job
}

/** GET /api/settings, with M9's fields. */
export interface CoachSettings {
  cfp_format: CfpFormat
  allow_firing: boolean
  mode: 'classic' | 'coach'
}

const retry = (count: number, error: Error) => !(error instanceof ApiError && error.answered && error.status < 500) && count < 2

/** The user's coach: reputation, contract, hot seat, offers and his seasons. */
export const useCoach = () => {
  const loaded = useCareer().data !== undefined
  return useQuery({ queryKey: ['coach'], queryFn: () => api.get<CoachOut>('/coach'), retry, enabled: loaded })
}

/** Accept or decline a job offer. Accepting moves the career to the new school, so everything is
 * fetched again. */
export function useOfferMove() {
  const client = useQueryClient()
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationKey: ['coach'],
    mutationFn: ({ move, team }: { move: 'accept' | 'decline'; team: string }) => api.post<CoachOut>(`/coach/offers/${encodeURIComponent(team)}/${move}`, {}),
    onSuccess: async () => {
      // The career first: a job in the other league changes the menu and the pages, so the ones
      // that are gone must not be asked for again.
      await client.refetchQueries({ queryKey: ['career'], exact: true })
      return invalidate()
    },
  })
}

/** End the career while out of work. */
export function useRetire() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: ['coach'],
    mutationFn: () => api.post<CoachOut>('/coach/retire', {}),
    onSuccess: (coach) => {
      client.setQueryData(['coach'], coach)
      void client.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })
}

/** A classic career's choice to let the athletic director fire the coach. */
export function useSetAllowFiring() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (settings: { cfp_format: CfpFormat; allow_firing: boolean }) => api.put<unknown>('/settings', settings),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['settings'] })
      void client.invalidateQueries({ queryKey: ['coach'] })
      void client.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })
}

/** The hot seat's colour, by its value. */
export function heatColor(value: number): string {
  return value >= 80 ? '#fa5252' : value >= 60 ? '#fd7e14' : value >= 35 ? '#fab005' : 'var(--cc-good)'
}
