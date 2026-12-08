import { useQuery } from '@tanstack/react-query'

import { api } from './client'

// The play-call sheet's pictures (docs/LIVE.md, "Play diagrams"): yards from the ball, x across
// (negative: the offense's left), y downfield from the line (positive: toward the defense).

export type OffenseIntent = 'run_inside' | 'run_outside' | 'short_pass' | 'medium_pass' | 'deep' | 'screen' | 'play_action'
export type DefenseIntent = 'run' | 'balanced' | 'pass' | 'blitz'

export interface FormationSpots {
  name: string
  spots: number[] // x0, y0 … x10, y10: QB, LT, LG, C, RG, RT, X, Z, SLOT, Y, RB
  labels: string[]
}

export interface PlayInfo {
  name: string
  tag: 'RUN' | 'RPO' | 'PASS' | 'PA' | 'SCREEN' | 'SHOT'
  intent: OffenseIntent
  text: string // what the play is, in a line
  good: string[] // what it's good against: "the blitz", "two deep safeties" …
}

export interface PlayDiagramData {
  play: string
  formation: string
  routes: number[][] // [spot, primary (1/0), x1, y1, x2, y2 …] from the player's spot
  keep?: number[] // spots kept in to block
  drop?: number[] // the QB's set-up spot [x, y]
  fake?: number[] // play action: the back's fake [x0, y0, x1, y1]
  run?: {
    carrier: number
    path: number[] // from the carrier's spot through the mesh and the hole
    dir: number
    blocks: 'reach' | 'pull' | 'drive'
    pull: number[] // linemen who pull
    lead: number // a lead blocker's spot, or -1
    pitch?: number[] // the option's pitch man: [spot, x0, y0, …]
  }
}

export interface OffenseDiagrams {
  book: string
  formations: Record<string, FormationSpots>
  plays: Record<string, PlayInfo>
  diagrams: PlayDiagramData[]
}

export interface DefensePicture {
  spots: number[] // the eleven, in the front's order
  labels: string[]
  off: number[] // the formation they line up against
  rush: number[][] // [slot, tx, ty]: who rushes, and where to
  zones: number[][] // [slot, x, y, deep (1/0)]: each zone dropper's landmark
  man: number[][] // [slot, receiver spot]
  intent: DefenseIntent
  words: string // "Safe: two deep safeties …"
}

/** A playbook's diagrams: fixed while the server runs, so fetched once. */
export const useOffenseDiagrams = (book: string | null | undefined) =>
  useQuery({
    queryKey: ['live-diagrams', book],
    queryFn: () => api.get<OffenseDiagrams>(`/live/diagrams/${book}`),
    enabled: !!book,
    staleTime: Infinity,
    gcTime: Infinity,
  })

/** A defensive call's picture against the coming snap's formation (the sheet's "All calls"). */
export const useDefensePicture = (liveId: string, call: { front: string; coverage: string; blitz: string } | null) =>
  useQuery({
    queryKey: ['live-defense', liveId, call?.front, call?.coverage, call?.blitz],
    queryFn: () => api.get<DefensePicture>(`/live/${liveId}/defense?front=${encodeURIComponent(call!.front)}&coverage=${encodeURIComponent(call!.coverage)}&blitz=${encodeURIComponent(call!.blitz)}`),
    enabled: !!call,
    staleTime: Infinity,
  })
