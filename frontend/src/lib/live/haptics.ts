import { getPrefs } from './settings'

// Taps on the phone for the live viewer's big moments (docs/LIVE.md, "Sound and vibration"). In
// the iOS app the web view has no navigator.vibrate, so the app listens on a script-message
// handler named "haptic" (ios/CFBCoach/GameViewController.swift) and plays the system's own
// feedback; a browser that can vibrate gets a short buzz; anything else, nothing. Settings'
// "Vibration" turns it off.

export type HapticKind = 'light' | 'medium' | 'heavy' | 'success' | 'warning'

declare global {
  interface Window {
    webkit?: { messageHandlers?: Record<string, { postMessage: (message: unknown) => void } | undefined> }
  }
}

/** The buzz (milliseconds on, off, on…) for navigator.vibrate. */
export function vibration(kind: HapticKind): number[] {
  switch (kind) {
    case 'light':
      return [12]
    case 'medium':
      return [22]
    case 'heavy':
      return [40]
    case 'success':
      return [30, 60, 30]
    case 'warning':
      return [60, 80, 60]
  }
}

/** A tap of this kind, if the player wants them and the device can. */
export function haptic(kind: HapticKind | null | undefined) {
  if (!kind || typeof window === 'undefined' || !getPrefs().vibration) return
  const handler = window.webkit?.messageHandlers?.haptic
  if (handler) {
    handler.postMessage(kind)
    return
  }
  const nav = globalThis.navigator as Navigator | undefined
  if (nav && typeof nav.vibrate === 'function') {
    try {
      nav.vibrate(vibration(kind))
    } catch {
      // some browsers refuse without a recent tap: nothing to do
    }
  }
}
