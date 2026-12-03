import { useSyncExternalStore } from 'react'

import type { ExhibitionRequest, GameReport, Side } from '../api/types'

// The exhibition screen's state, kept outside the page: the teams and options picked, the last game
// played and which of its tabs is open. A player's name in the box score leads to his page, and
// coming back must find the game as it was left, so it outlives the page. It is kept in the tab's
// session storage too, for a reload; never in the server, as an exhibition changes nothing.

export type PlaybookSlot = 'home_offense' | 'home_defense' | 'away_offense' | 'away_defense'
export const PLAYBOOK_SLOTS: readonly PlaybookSlot[] = ['home_offense', 'home_defense', 'away_offense', 'away_defense']

export type ResultTab = 'box' | 'players' | 'plays' | 'drives' | 'scoring'

export interface ExhibitionSetup {
  home: string | null // a team's key
  away: string | null
  neutral: boolean
  seed: string // as typed; empty for a random one
  playbooks: Partial<Record<PlaybookSlot, string>> // left out: the team's own
}

export interface PlayedGame {
  request: ExhibitionRequest // what was asked for, so a replay asks again with the report's seed
  report: GameReport
}

export interface ExhibitionState {
  setup: ExhibitionSetup
  game: PlayedGame | null
  view: 'setup' | 'result'
  tab: ResultTab
  playersSide: Side // whose players the Players tab shows
}

const INITIAL: ExhibitionState = {
  setup: { home: null, away: null, neutral: false, seed: '', playbooks: {} },
  game: null,
  view: 'setup',
  tab: 'box',
  playersSide: 'away',
}

const KEY = 'cfbcoach.exhibition' // everything but the game
const GAME_KEY = 'cfbcoach.exhibition.game' // the game: large, so written only when it changes

let state: ExhibitionState = restore()
const listeners = new Set<() => void>()

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** The exhibition screen's state; the page re-renders when it changes. */
export function useExhibition(): ExhibitionState {
  return useSyncExternalStore(subscribe, () => state)
}

/** Change some of it. */
export function updateExhibition(patch: Partial<ExhibitionState> | ((current: ExhibitionState) => Partial<ExhibitionState>)) {
  const next = { ...state, ...(typeof patch === 'function' ? patch(state) : patch) }
  persist(state, next)
  state = next
  for (const listener of listeners) listener()
}

/** Change the setup: the teams, the site, the seed or the playbooks. */
export function updateSetup(patch: Partial<ExhibitionSetup>) {
  updateExhibition((current) => ({ setup: { ...current.setup, ...patch } }))
}

function persist(previous: ExhibitionState, next: ExhibitionState) {
  try {
    const { game, ...rest } = next
    sessionStorage.setItem(KEY, JSON.stringify(rest))
    if (game !== previous.game) {
      if (game) sessionStorage.setItem(GAME_KEY, JSON.stringify(game))
      else sessionStorage.removeItem(GAME_KEY)
    }
  } catch {
    // No storage (or it is full): the game is still kept until the page reloads.
  }
}

function restore(): ExhibitionState {
  try {
    const saved = JSON.parse(sessionStorage.getItem(KEY) ?? 'null') as Partial<ExhibitionState> | null
    const game = JSON.parse(sessionStorage.getItem(GAME_KEY) ?? 'null') as PlayedGame | null
    if (!saved || typeof saved !== 'object') return INITIAL
    // A game from another version of the report is dropped rather than shown wrongly.
    const playable = game && game.report?.version === 1 && Array.isArray(game.report.plays) ? game : null
    return {
      ...INITIAL,
      ...saved,
      setup: { ...INITIAL.setup, ...saved.setup, playbooks: { ...saved.setup?.playbooks } },
      game: playable,
      view: playable && saved.view === 'result' ? 'result' : 'setup',
    }
  } catch {
    return INITIAL
  }
}
