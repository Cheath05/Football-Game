// The user as his NFL club's general manager (docs/NFL.md, N4b): /api/nfl/gm/* (backend
// src/cfbcoach/api/nfl_gm.py). Money is in whole dollars. Every change answers with what happened,
// in a sentence; a refusal is an error whose message is the reason.
import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'

import { ApiError, api } from './client'
import { useCareer, useInvalidateAll } from './hooks'
import type { Deal, FrontPlayer, Slot } from './nflFront'
import type { TeamBrief } from './types'

export type GmArea = 'contracts' | 'free_agency' | 'trades' | 'squads' | 'draft'
export type MoveKind = 'release' | 'restructure' | 'option' | 'tag' | 'promote' | 'activate' | 'reserve' | 'minimum' | 'practice'

/** What a move or an offer would do, or why it can't be done. */
export interface Verdict {
  ok: boolean
  reason: string | null
  cap_now: number // added to this league year's cap charge
  cap_next: number // ...and to what is owed next year
  dead: number
  room_after: number | null
}

export interface Answer {
  level: 'yes' | 'maybe' | 'unlikely' | 'no'
  text: string
}

export interface Terms {
  years: number
  average: number
  bonus: number // shares of the whole deal
  guaranteed: number
}

export interface GmTodo {
  key: string
  label: string
  day: string | null
  page: string
  detail: string
  area: GmArea | ''
}

export interface GmRow {
  player: FrontPlayer
  overall: number
  age: number
  years_pro: number
  slot: Slot
  injury_weeks: number
  contract: Deal | null
}

export interface GmNeed {
  position: string
  starters: number
  level: number
  league: number
  rank: number
  count: number
  plan: number
  signed_next: number
  grade: 'need' | 'thin' | 'fine' | 'strong'
  best: (FrontPlayer & { overall: number }) | null
}

export interface GmPick {
  id: number
  year: number
  round: number
  overall: number | null
  from: string | null
  compensatory: boolean
  text: string
}

/** GET /api/nfl/gm/office */
export interface GmOffice {
  team: TeamBrief
  date: string
  season: number // the league year
  offseason: boolean
  phase: string
  years: { season: number; cap: number; rollover: number; limit: number; committed: number; dead: number; room: number; players: number; top: number | null }[]
  roster: { active: number; limit: number; practice: number; practice_limit: number; reserve: number }
  todo: GmTodo[]
  coming: { date: string; text: string }[]
  needs: GmNeed[]
  players: (GmRow & { expiring: boolean; option: boolean })[]
  dead: { player: FrontPlayer | null; season: number; amount: number; reason: string }[]
  picks: GmPick[]
  tag: { open: boolean; used: boolean }
  rookies: { picks: number; cost: number; room_after: number } | null // what his draft picks add on July 1
  assistant: { areas: { key: GmArea; label: string; about: string; on: boolean }[]; log: { date: string; area: GmArea; text: string; forced: boolean }[] }
}

export interface GmAction extends Verdict {
  kind: MoveKind | 'claim'
  label: string
  about: string
  june?: { before: { now: number; next: number }; after: { now: number; next: number } } | null
}

/** GET /api/nfl/gm/players/{id} */
export interface GmPlayer extends GmRow {
  season: number
  mine: boolean
  club: TeamBrief | null
  market: number
  years: { season: number; base: number; bonus: number; guaranteed: number; hit: number; dead: number }[]
  actions: GmAction[]
  deal: { kind: 'resign' | 'bid' | 'sign'; note: string | null; wants: number; terms: Terms; max_years: number; floor: number } | null
  bid: (Terms & { player: number }) | null
}

/** POST /api/nfl/gm/players/{id}/quote */
export interface Quote extends Verdict {
  kind: 'resign' | 'bid' | 'sign'
  wants: number
  answer: Answer
  hits: { season: number; base: number; bonus: number; hit: number; dead: number }[]
}

export type MarketView = 'agents' | 'practice' | 'waivers'

/** GET /api/nfl/gm/market */
export interface GmMarket {
  team: TeamBrief
  season: number
  view: MarketView
  wave: number | null // the next wave (0: the first), null outside free agency
  waves: number
  next: { date: string; text: string } | null
  opens: string
  assistant: boolean
  squad_assistant: boolean
  cap: { room: number; limit: number; bids: number; after: number }
  roster: { active: number; limit: number; practice: number; practice_limit: number }
  offseason: boolean
  wire: boolean
  counts: Record<string, number>
  total: number
  players: {
    player: FrontPlayer
    overall: number
    age: number
    years_pro: number
    market: number
    wants: number
    how: 'bid' | 'sign' | 'claim' | null
    interest: { clubs: number; low: number | null; high: number | null } | null
    last_team: TeamBrief | null
    bid: Terms | null
    claimed: boolean
    wanted: boolean
    contract: Deal | null
  }[]
  bids: { player: FrontPlayer; overall: number; age: number; terms: Terms; hits: Quote['hits']; answer: Answer }[]
  claims: (FrontPlayer & { drop: FrontPlayer | null })[]
  squad: FrontPlayer[]
  results: { season: number; wave: number; date: string; player: number; name: string; position: string; overall: number; bid: number; years: number; result: 'signed' | 'lost' | 'refused' | 'blocked'; club: TeamBrief | null; average: number | null; text: string }[]
  signings: { id: number; team: TeamBrief | null; player: (FrontPlayer & { overall: number }) | null; text: string }[]
}

export type AssetRow = GmRow & { worth: string; fresh: boolean }
export type AssetPick = GmPick & { worth: string }
export interface Assets {
  players: AssetRow[]
  picks: AssetPick[]
}
export interface Piece {
  player_id: number | null
  text: string
}
export interface TradeAnswer extends Verdict {
  accepts: boolean
  said: string
  share: number // how much of what they want the offer comes to
}
export interface GmOffer {
  id: number
  date: string
  expires: string
  status: 'open' | 'accepted' | 'declined' | 'gone'
  text: string
  club: TeamBrief | null
  send: Piece[]
  get: Piece[]
  answer: TradeAnswer | null
}

/** GET /api/nfl/gm/trades?team= */
export interface GmTrades {
  team: TeamBrief
  season: number
  assistant: boolean
  open: boolean
  deadline: string
  reopens: string | null
  room: number
  clubs: TeamBrief[]
  other: (TeamBrief & { room: number }) | null
  mine: Assets
  theirs: Assets | null
  offers: GmOffer[]
}

export interface TradeIn {
  other: string
  players: number[]
  picks: number[]
  other_players: number[]
  other_picks: number[]
}

/** POST /api/nfl/gm/trades/ask */
export interface TradeAsk {
  text: string
  packages: { players: number[]; picks: number[]; send: Piece[]; get: Piece[]; answer: TradeAnswer }[]
}

export type RoomPick = GmPick & { round_pick: number; team: TeamBrief; mine: boolean; player: FrontPlayer | null }

export interface Prospect {
  player: FrontPlayer
  college: TeamBrief | null
  rank: number
  stats: string
  games: number
  expected: number | null
  need: GmNeed['grade'] | null
  taken_there: number
  wanted: boolean
  grade: number
  overall: [number, number]
  potential: [number, number]
  as_pro: [number, number]
}

/** GET /api/nfl/gm/draft */
export interface GmDraft {
  team: TeamBrief
  year: number
  opens: string
  closes: string
  date: string
  assistant: boolean
  status: 'early' | 'set' | 'live' | 'day_over' | 'over'
  today: number | null // the last round played today
  clock: (RoomPick & { yours: boolean; until_you: number | null }) | null
  picks: RoomPick[]
  mine: RoomPick[]
  needs: GmNeed[]
  counts: Record<string, number>
  board: Prospect[]
  left: number
  offers: { club: TeamBrief; picks: number[]; other_picks: number[]; send: Piece[]; get: Piece[]; worth: string }[]
  wishes: FrontPlayer[]
  wish_limit: number
  advice?: { player: FrontPlayer; text: string }
}

const retry = (count: number, error: Error) => !(error instanceof ApiError && error.answered && error.status < 500) && count < 2

function useGm<T>(key: readonly unknown[], path: string, params: Record<string, string | undefined> = {}, enabled = true) {
  const loaded = useCareer().data !== undefined
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined) q.set(k, v)
  const qs = q.toString()
  return useQuery({
    queryKey: ['nfl', 'gm', ...key],
    queryFn: () => api.get<T>(`/nfl/gm/${path}${qs ? `?${qs}` : ''}`),
    retry,
    enabled: loaded && enabled,
    placeholderData: keepPreviousData,
  })
}

export const useGmOffice = () => useGm<GmOffice>(['office'], 'office')
export const useGmMarket = (view: MarketView, position?: string) => useGm<GmMarket>(['market', view, position ?? null], 'market', { view, position })
export const useGmTrades = (team?: string) => useGm<GmTrades>(['trades', team ?? null], 'trades', { team })
export const useGmDraft = (view: 'board' | 'undrafted', position?: string) => useGm<GmDraft>(['draft', view, position ?? null], 'draft', { view, position })

export const useGmPlayer = (id: number) =>
  useQuery({ queryKey: ['nfl', 'gm', 'player', id], queryFn: () => api.get<GmPlayer>(`/nfl/gm/players/${id}`), retry })

/** What an offer would do, as it is being put together. */
export const useQuote = (id: number, terms: Terms) =>
  useQuery({
    queryKey: ['nfl', 'gm', 'quote', id, terms],
    queryFn: () => api.post<Quote>(`/nfl/gm/players/${id}/quote`, terms),
    retry,
    enabled: terms.average > 0,
    placeholderData: keepPreviousData,
  })

/** The other club's answer to the trade being built. */
export const useTradeCheck = (trade: TradeIn | null) =>
  useQuery({
    queryKey: ['nfl', 'gm', 'check', trade],
    queryFn: () => api.post<TradeAnswer>('/nfl/gm/trades/check', trade),
    retry,
    enabled: trade !== null,
    placeholderData: keepPreviousData,
  })

export const useTradeAsk = () => useMutation({ mutationFn: (trade: TradeIn) => api.post<TradeAsk>('/nfl/gm/trades/ask', trade) })

/** Everything the user can do, as one call: the path under /api/nfl/gm, the method and the body. */
export type GmMove =
  | { do: 'move'; player: number; kind: MoveKind }
  | { do: 'resign' | 'offer'; player: number; terms: Terms }
  | { do: 'withdraw' | 'unclaim' | 'squad' | 'unsquad'; player: number }
  | { do: 'claim'; player: number; drop: number | null }
  | { do: 'trade'; trade: TradeIn }
  | { do: 'answer'; offer: number; accept: boolean }
  | { do: 'switch'; area: GmArea; on: boolean }
  | { do: 'assist'; area: GmArea }
  | { do: 'pick'; player: number }
  | { do: 'go'; to: 'next' | 'mine' | 'finish' }
  | { do: 'wish'; players: number[] }

interface Said {
  text: string
}

function send(m: GmMove): Promise<Said> {
  switch (m.do) {
    case 'move':
      return api.post(`/nfl/gm/players/${m.player}/move`, { kind: m.kind })
    case 'resign':
    case 'offer':
      return api.post(`/nfl/gm/players/${m.player}/${m.do}`, m.terms)
    case 'withdraw':
      return api.delete(`/nfl/gm/players/${m.player}/offer`)
    case 'claim':
      return api.post(`/nfl/gm/players/${m.player}/claim`, { drop: m.drop })
    case 'unclaim':
      return api.delete(`/nfl/gm/players/${m.player}/claim`)
    case 'squad':
      return api.post(`/nfl/gm/players/${m.player}/squad`)
    case 'unsquad':
      return api.delete(`/nfl/gm/players/${m.player}/squad`)
    case 'trade':
      return api.post('/nfl/gm/trades', m.trade)
    case 'answer':
      return api.post(`/nfl/gm/trades/offers/${m.offer}`, { accept: m.accept })
    case 'switch':
      return api.put('/nfl/gm/assistant', { area: m.area, on: m.on })
    case 'assist':
      return api.post('/nfl/gm/assistant/run', { area: m.area })
    case 'pick':
      return api.post('/nfl/gm/draft/pick', { player: m.player })
    case 'go':
      return api.post('/nfl/gm/draft/go', { to: m.to })
    case 'wish':
      return api.put('/nfl/gm/draft/undrafted', { players: m.players })
  }
}

export function useGmMove() {
  const invalidate = useInvalidateAll()
  return useMutation({ mutationFn: send, onSuccess: invalidate })
}
export type GmMover = ReturnType<typeof useGmMove>
