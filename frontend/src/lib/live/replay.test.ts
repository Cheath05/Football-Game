import { describe, expect, it } from 'vitest'

import type { Anim, Play } from '../../api/types'
import { animLength, clampTime, keepReplay, rateLabel, REPLAY_KEEP, stepReplay, type Replay } from './replay'

const anim: Anim = { hz: 10, ids: [], roles: [], pre: [], frames: [[0], [1.5], [4.2]], events: [] }
const replay = (n: number): Replay => ({ play: { n, text: `play ${n}` } as Play, anim, short: false })

describe('instant replay', () => {
  it('keeps the last few snaps, newest last, and no snap twice', () => {
    let kept: Replay[] = []
    for (let n = 1; n <= REPLAY_KEEP + 3; n++) kept = keepReplay(kept, replay(n))
    expect(kept).toHaveLength(REPLAY_KEEP)
    expect(kept[0].play.n).toBe(4)
    expect(kept[kept.length - 1].play.n).toBe(REPLAY_KEEP + 3)
    kept = keepReplay(kept, replay(8))
    expect(kept.filter((r) => r.play.n === 8)).toHaveLength(1)
    expect(kept[kept.length - 1].play.n).toBe(8)
  })

  it('runs the snap from its start to its last frame, scrubbed inside it', () => {
    expect(animLength(anim)).toBe(4.2)
    expect(animLength(null)).toBe(0.5)
    expect(clampTime(-1, 4.2)).toBe(0)
    expect(clampTime(9, 4.2)).toBe(4.2)
    expect(clampTime(Number.NaN, 4.2)).toBe(0)
  })

  it('plays at the chosen speed, a big moment slowing it only at full speed', () => {
    expect(stepReplay(1, 0.1, 1, 1, 4.2)).toEqual({ t: 1.1, ended: false })
    expect(stepReplay(1, 0.1, 0.25, 1, 4.2).t).toBeCloseTo(1.025)
    expect(stepReplay(1, 0.1, 1, 0.35, 4.2).t).toBeCloseTo(1.035)
    // already in slow motion: the big moment doesn't slow it further
    expect(stepReplay(1, 0.1, 0.5, 0.35, 4.2).t).toBeCloseTo(1.05)
    expect(stepReplay(4.15, 0.1, 1, 1, 4.2)).toEqual({ t: 4.2, ended: true })
    expect(rateLabel(0.5)).toBe('½×')
    expect(rateLabel(0.25)).toBe('¼×')
    expect(rateLabel(1)).toBe('1×')
  })
})
