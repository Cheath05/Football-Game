// An NFL user's Home (docs/NFL.md, N4a): GET /api/nfl/home (backend nfl/home.py). Its own file, like
// api/nfl.ts.
import { useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import type { Clinched, NflGame, NflGameTeam, NflStandingsRow, NflTeamSeasonOut } from './nfl'
import type { Career, Coach, KeyDate } from './types'
import { careerLeague, useLeague } from '../lib/league'

export interface OfficeStop {
  key: string
  label: string
  day: string
  page: string
}

export interface NflHomeOut {
  season: number
  phase: string
  week: number | null
  team: NflGameTeam
  place: string | null // "1st in the NFC North"; null before his first game
  power: { rank: number; previous: number | null } | null
  seed: number | null // where he would be seeded today, or his seed
  seeds_final: boolean
  clinched: Clinched
  bye_week: number | null
  weeks_played: number
  division: { name: string; rows: NflStandingsRow[] }
  recent: NflGame[] // newest first
  upcoming: NflGame[]
  injuries: { player: { id: number; name: string; position: string }; overall: number; injury: string | null; injury_weeks: number }[]
  leaders: NflTeamSeasonOut['leaders']
  staff: { role: string; role_name: string; coach: Coach | null }[]
  office: OfficeStop[]
  key_dates: KeyDate[]
}

export function useNflHome() {
  const client = useQueryClient()
  const league = useLeague()
  return useQuery({
    queryKey: ['nfl', 'home'],
    queryFn: () => api.get<NflHomeOut>('/nfl/home'),
    retry: (count, error) => !(error instanceof ApiError && error.answered && error.status < 500) && count < 2,
    // Asked again as it's about to fetch: after a move to a college the page is still on screen for a
    // moment, and a college coach has no NFL Home.
    enabled: league === 'nfl' && (() => careerLeague(client.getQueryData<Career>(['career'])?.meta) === 'nfl'),
  })
}
