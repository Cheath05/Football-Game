import { afterEach, describe, expect, it, vi } from 'vitest'

import { haptic, vibration } from './haptics'
import { setPrefs } from './settings'

describe('taps on the phone', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    setPrefs({ vibration: true })
  })

  it('asks the iOS app first, else vibrates, and not at all when turned off', () => {
    const posted: unknown[] = []
    vi.stubGlobal('window', { webkit: { messageHandlers: { haptic: { postMessage: (m: unknown) => posted.push(m) } } } })
    haptic('success')
    haptic(null)
    expect(posted).toEqual(['success'])
    setPrefs({ vibration: false })
    haptic('heavy')
    expect(posted).toEqual(['success'])
    setPrefs({ vibration: true })
    const buzzed: number[][] = []
    vi.stubGlobal('window', {})
    vi.stubGlobal('navigator', { vibrate: (p: number[]) => buzzed.push(p) })
    haptic('warning')
    expect(buzzed).toEqual([vibration('warning')])
  })
})
