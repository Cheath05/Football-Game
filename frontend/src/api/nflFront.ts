// The NFL's front offices (docs/NFL.md "What's built", N3): GET /api/nfl/* (backend
// src/cfbcoach/nfl/front_queries.py): caps, contracts, transactions, free agents, the draft and
// the user's former players. Money is in whole dollars.
import { keepPreviousData, useQuery } from '@tanstack/react-query'

import { ApiError, api } from './client'
import { useCareer } from './hooks'
import type { TeamBrief } from './types'

export interface FrontPlayer {
  id: number
  name: string
  position: string
}

/** A pro's deal in brief. */
export interface Deal {
  kind: string // veteran, minimum, rookie, udfa, tag, option or practice
  label: string // "Veteran deal"
  start: number
  end: number // his last season under it
  years: number
  years_left: number // counting this one
  average: number
  total: number
  guaranteed: number // at signing
  hit: number // this season's cap hit
  dead: number // what a cut today would leave on the cap
  signed: string
}

export type Slot = 'active' | 'practice' | 'reserve'

/** GET /api/nfl/teams/{key}/books */
export interface ClubBooks {
  team: TeamBrief
  season: number // the league year
  offseason: boolean
  cap: { cap: number; rollover: number; limit: number; used: number; room: number; dead: number; top: number | null }
  ahead: { season: number; cap: number; committed: number }[]
  roster: { active: number; limit: number; practice: number; reserve: number }
  players: { player: FrontPlayer; overall: number; age: number; slot: Slot; injury_weeks: number; contract: Deal }[]
  dead: { player: FrontPlayer | null; amount: number; reason: string }[]
  picks: { id: number; year: number; round: number; overall: number | null; from: string | null; compensatory: boolean }[]
}

/** GET /api/nfl/players/{id}/contract (null: a college player, or no front offices yet) */
export interface PlayerContract {
  season: number
  slot: Slot
  status: string // active, free_agent or retired
  contract: Deal | null
  years: { season: number; base: number; bonus: number; guaranteed: number; hit: number; dead: number; past: boolean }[]
  market: number | null // what the market would pay him a year
  injury: string | null
  injury_weeks: number
  moves: NflMove[]
}

interface TradePiece {
  player_id: number | null // null: a draft pick
  text: string
}

export interface NflMove {
  id: number
  date: string
  kind: string
  team: TeamBrief | null
  other: TeamBrief | null // a trade's other club, or the one he came from
  player: (FrontPlayer & { overall: number }) | null
  years: number | null
  amount: number | null
  text: string
  trade: { sent: TradePiece[]; received: TradePiece[] } | null // what `team` sent and got
}

export type MoveGroup = 'signings' | 'trades' | 'cuts' | 'tags' | 'retirements' | 'draft' | 'roster'

/** GET /api/nfl/transactions?season=&group=&team=&offset= */
export interface TransactionsOut {
  season: number | null
  seasons: number[]
  group: MoveGroup | null
  total: number
  offset: number
  size: number
  moves: NflMove[]
}

/** GET /api/nfl/free-agents?position= */
export interface FreeAgentsOut {
  season: number
  position: string | null
  counts: Record<string, number>
  total: number
  players: {
    player: FrontPlayer
    overall: number
    age: number
    years_pro: number
    college: string | null
    last_team: TeamBrief | null
    asks: number
  }[]
  opens: string
}

export interface NflDraftPick {
  overall: number
  round_pick: number
  team: TeamBrief
  from: string | null // the club the pick was first, when it was traded
  compensatory: boolean
  player: FrontPlayer | null
  rated: number | null // his overall now, once he has reported
  college: TeamBrief | null
  mine: boolean // from the user's school
}

/** GET /api/nfl/draft?year= */
export interface NflDraftOut {
  year: number | null
  years: number[]
  held: boolean // false: only the order is set
  rounds: { round: number; picks: NflDraftPick[] }[]
  opens: string
  closes: string
}

export interface FormerPlayer {
  player: FrontPlayer
  yours: boolean // he left college from one of your teams
  school: TeamBrief | null
  team: TeamBrief | null
  status: string
  overall: number
  years_pro: number
  age: number | null
  drafted: { year: number; round: number; overall: number } | null
  games: number
  season_line: string
  season: number | null // the season of season_line
  career_line: string
  honours: string[]
}

/** GET /api/nfl/former */
export interface FormerPlayersOut {
  season: number
  schools: TeamBrief[]
  players: FormerPlayer[]
}

const retry = (count: number, error: Error) => !(error instanceof ApiError && error.answered && error.status < 500) && count < 2

function useFront<T>(key: readonly unknown[], path: string, params: Record<string, string | number | undefined> = {}, enabled = true) {
  const loaded = useCareer().data !== undefined
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined) q.set(k, String(v))
  const qs = q.toString()
  return useQuery({
    queryKey: ['nfl', 'front', ...key],
    queryFn: () => api.get<T>(`/nfl/${path}${qs ? `?${qs}` : ''}`),
    retry,
    enabled: loaded && enabled,
    placeholderData: keepPreviousData,
  })
}

export const useClubBooks = (key: string) => useFront<ClubBooks>(['books', key], `teams/${encodeURIComponent(key)}/books`)

export const usePlayerContract = (id: number, enabled: boolean) => useFront<PlayerContract | null>(['contract', id], `players/${id}/contract`, {}, enabled)

export const useTransactions = (p: { season?: number; group?: MoveGroup; team?: string; offset?: number }) =>
  useFront<TransactionsOut>(['transactions', p.season ?? null, p.group ?? null, p.team ?? null, p.offset ?? 0], 'transactions', p)

export const useFreeAgents = (position?: string) => useFront<FreeAgentsOut>(['free-agents', position ?? null], 'free-agents', { position })

export const useNflDraft = (year?: number) => useFront<NflDraftOut>(['draft', year ?? null], 'draft', { year })

export const useFormerPlayers = () => useFront<FormerPlayersOut>(['former'], 'former')
