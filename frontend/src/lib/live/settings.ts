import { useSyncExternalStore } from 'react'

// The viewer's own preferences (docs/LIVE.md, "Field view"): kept on this device, not in the
// career. The pre-game sheet starts from them and saves what was chosen; Settings edits them.

export type CallChoice = 'offense' | 'defense' | 'both' | 'watch'
export type ClockChoice = 'realtime' | 'stopped'
export type ViewChoice = 'field' | 'detailed'
// the side view (lib/live/pixel: the field across the screen from the sideline, the ends fixed by
// the quarter) or the coach's view from above (the classic overhead drawing, draw.ts)
export type CameraChoice = 'side' | 'overhead'
export const CAMERAS: { value: CameraChoice; label: string }[] = [
  { value: 'side', label: 'Side view' },
  { value: 'overhead', label: 'Coach’s view (overhead)' },
]

export interface LivePrefs {
  calls: CallChoice | null // null: the game's own default (an exhibition: offense; a career game: the AI)
  askFourth: boolean
  askTry: boolean
  clock: ClockChoice // "Real time" or "Stopped"
  mode: 'full' | 'highlights'
  delayOfGame: boolean // letting the play clock run out costs 5 yards (else the OC's call is snapped)
  view: ViewChoice | null // null: Field view on a phone, Detailed on a computer
  rotateHint: boolean // the "rotate your phone" hint, until it's dismissed
  camera: CameraChoice // the side view (the default) or the coach's view from above
  sound: boolean // the crowd, the whistle and the hits (lib/live/sound.ts)
  volume: number // 0-100
  vibration: boolean // taps on big moments (lib/live/haptics.ts)
}

const KEY = 'cfbcoach.live.prefs'
export const DEFAULT_PREFS: LivePrefs = { calls: null, askFourth: true, askTry: true, clock: 'realtime', mode: 'full', delayOfGame: false, view: null, rotateHint: true, camera: 'side', sound: true, volume: 70, vibration: true }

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
  cached = { ...DEFAULT_PREFS, ...stored, camera: cameraOf(stored) }
  return cached
}

/** The camera a stored choice means. Before the side view (version 1.11) the choices were Auto,
 * Overhead and Broadcast, and every saved setting carried one (Auto by default): those all move to
 * the new side view once, so everyone sees it; a choice made since is kept. */
export function cameraOf(stored: Partial<LivePrefs> & { cameraV?: number }): CameraChoice {
  if (stored.cameraV === 2 && (stored.camera === 'side' || stored.camera === 'overhead')) return stored.camera
  return 'side'
}

export function getPrefs(): LivePrefs {
  return read()
}

export function setPrefs(patch: Partial<LivePrefs>) {
  cached = { ...read(), ...patch }
  try {
    globalThis.localStorage?.setItem(KEY, JSON.stringify({ ...cached, cameraV: 2 }))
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
