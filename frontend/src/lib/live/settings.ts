import { useSyncExternalStore } from 'react'

// The viewer's own preferences (docs/LIVE.md, "Field view"): kept on this device, not in the
// career. The pre-game sheet starts from them and saves what was chosen; Settings edits them.

export type CallChoice = 'offense' | 'defense' | 'both' | 'watch'
export type ClockChoice = 'realtime' | 'stopped'
export type ViewChoice = 'field' | 'detailed'

export interface LivePrefs {
  calls: CallChoice | null // null: the game's own default (an exhibition: offense; a career game: the AI)
  askFourth: boolean
  askTry: boolean
  clock: ClockChoice // "Real time" or "Stopped while I choose"
  mode: 'full' | 'highlights'
  delayOfGame: boolean // letting the play clock run out costs 5 yards (else the OC's call is snapped)
  view: ViewChoice | null // null: Field view on a phone, Detailed on a computer
  rotateHint: boolean // the "rotate your phone" hint, until it's dismissed
}

const KEY = 'cfbcoach.live.prefs'
export const DEFAULT_PREFS: LivePrefs = { calls: null, askFourth: true, askTry: true, clock: 'realtime', mode: 'full', delayOfGame: false, view: null, rotateHint: true }

const listeners = new Set<() => void>()
let cached: LivePrefs | null = null

function read(): LivePrefs {
  if (cached) return cached
  let stored: Partial<LivePrefs> = {}
  try {
    stored = JSON.parse(globalThis.localStorage?.getItem(KEY) ?? '{}') as Partial<LivePrefs>
  } catch {
    stored = {}
  }
  cached = { ...DEFAULT_PREFS, ...stored }
  return cached
}

export function getPrefs(): LivePrefs {
  return read()
}

export function setPrefs(patch: Partial<LivePrefs>) {
  cached = { ...read(), ...patch }
  try {
    globalThis.localStorage?.setItem(KEY, JSON.stringify(cached))
  } catch {
    // private browsing: they last this visit
  }
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useLivePrefs(): LivePrefs {
  return useSyncExternalStore(subscribe, read, read)
}

/** The callers a "what I call" choice means. */
export function callersOf(calls: CallChoice): { offense: 'ai' | 'user'; defense: 'ai' | 'user' } {
  return { offense: calls === 'offense' || calls === 'both' ? 'user' : 'ai', defense: calls === 'defense' || calls === 'both' ? 'user' : 'ai' }
}

/** The "what I call" choice the callers mean. */
export function callsOf(callers: { offense: 'ai' | 'user'; defense: 'ai' | 'user' }): CallChoice {
  if (callers.offense === 'user') return callers.defense === 'user' ? 'both' : 'offense'
  return callers.defense === 'user' ? 'defense' : 'watch'
}
