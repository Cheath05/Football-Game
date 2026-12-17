import { describe, expect, it } from 'vitest'

import type { Anim } from '../../api/types'
import { BroadcastRig, broadcastOn, deadZone, ease, focusAlong, frame, landedBy, shotFor, shotScale, SHOTS } from './broadcast'
import { FIELD_WIDTH } from './draw'

function anim(events: Anim['events'], kick?: Anim['kick']): Anim {
  const frame = (t: number) => [t, 26, 30, 1, 10, ...new Array(44).fill(20)]
  return { hz: 10, ids: [], roles: [], pre: new Array(44).fill(20), frames: [0, 1, 2, 3].map(frame), events, ...(kick ? { kick } : {}) }
}

const PHONE_LANDSCAPE = [956, 440] as const
const PHONE_PORTRAIT = [440, 860] as const

describe('the broadcast camera', () => {
  it('comes on when chosen, or by itself when the field is sideways', () => {
    expect(broadcastOn('broadcast', ...PHONE_PORTRAIT)).toBe(true)
    expect(broadcastOn('overhead', ...PHONE_LANDSCAPE)).toBe(false)
    expect(broadcastOn('auto', ...PHONE_LANDSCAPE)).toBe(true)
    expect(broadcastOn('auto', ...PHONE_PORTRAIT)).toBe(false)
  })

  it('goes wider for passes and kicks, tighter on runs, without giving the call away', () => {
    expect(shotFor({ kind: null, stage: 'between', landed: false })).toBe('normal')
    // before the snap a run and a pass look the same; a kick formation goes wide
    expect(shotFor({ kind: 'run', stage: 'set', landed: false })).toBe('normal')
    expect(shotFor({ kind: 'pass', stage: 'set', landed: false })).toBe('normal')
    expect(shotFor({ kind: 'punt', stage: 'set', landed: false })).toBe('wide')
    expect(shotFor({ kind: 'run', stage: 'play', landed: false })).toBe('tight')
    expect(shotFor({ kind: 'pass', stage: 'play', landed: false })).toBe('wide')
    // after the catch, the run after it
    expect(shotFor({ kind: 'pass', stage: 'play', landed: true })).toBe('normal')
    expect(shotFor({ kind: 'kickoff', stage: 'play', landed: false })).toBe('wide')
    expect(shotFor({ kind: 'kickoff', stage: 'play', landed: true })).toBe('normal')
  })

  it('knows when the ball has come down', () => {
    const pass = anim([
      { t: 0, kind: 'snap' },
      { t: 1.4, kind: 'throw' },
      { t: 2.1, kind: 'catch' },
    ])
    expect(landedBy(pass, 1.8)).toBe(false)
    expect(landedBy(pass, 2.2)).toBe(true)
    const punt = anim([{ t: 1, kind: 'punt' }], { kind: 'punt', plant: 0.9, contact: 1, land: 5, from: [26, 10, 1], to: [26, 50, 1], apex: [3, 20], gravity: 10 })
    expect(landedBy(punt, 4)).toBe(false)
    expect(landedBy(punt, 5.1)).toBe(true)
    expect(landedBy(null, 3)).toBe(false)
  })

  it('zooms by the shot, the tighter of the screen’s two sides deciding', () => {
    const [w, h] = PHONE_LANDSCAPE
    const tight = shotScale(w, h, 'tight')
    const wide = shotScale(w, h, 'wide')
    expect(tight).toBeGreaterThan(shotScale(w, h, 'normal'))
    expect(wide).toBeLessThan(shotScale(w, h, 'normal'))
    // a phone on its side: the height decides (yards across)
    expect(tight).toBeCloseTo(h / SHOTS.tight.across)
    // a tall screen: the width decides (yards along), so it still shows a stretch of the field
    const [pw, ph] = PHONE_PORTRAIT
    expect(shotScale(pw, ph, 'normal')).toBeCloseTo(pw / SHOTS.normal.along)
  })

  it('frames the line with the field ahead before the snap, and leads the ball during the play', () => {
    expect(focusAlong('set', 30, 30, 0, 50)).toBeCloseTo(36)
    expect(focusAlong('play', 30, 40, 8, 50)).toBeCloseTo(43.6)
    // a ball in the air doesn't drag the camera too far ahead
    expect(focusAlong('play', 30, 40, 60, 50)).toBeCloseTo(49)
    expect(focusAlong('play', 30, 40, -60, 50)).toBeCloseTo(31)
  })

  it('stays on the field, and keeps the ball in the part a panel leaves', () => {
    const [w, h] = PHONE_LANDSCAPE
    const scale = shotScale(w, h, 'normal')
    const cam = frame(w, h, 5, 2, scale)
    expect(cam.vertical).toBe(false)
    // the near end line (-10) with a little room: the view's left edge isn't past -12
    expect(cam.center - w / 2 / scale).toBeCloseTo(-12)
    // the sideline's grass: the view's top edge isn't past it
    expect(cam.across - h / 2 / scale).toBeCloseTo(-2.2)
    const far = frame(w, h, 108, FIELD_WIDTH, scale)
    expect(far.center + w / 2 / scale).toBeCloseTo(112)
    // a panel on the right: the middle of what's left is on the ball
    const panel = 400
    const covered = frame(w, h, 50, 26, scale, { bottom: 0, right: panel })
    expect(covered.center - w / 2 / scale + (w - panel) / 2 / scale).toBeCloseTo(50)
    // a view wider than the field shows all of it, centred
    const tall = frame(...PHONE_PORTRAIT, 50, 5, shotScale(...PHONE_PORTRAIT, 'wide'))
    expect(tall.across).toBeCloseTo(FIELD_WIDTH / 2)
  })

  it('holds still while the ball moves about the middle, then keeps it at the window’s edge', () => {
    expect(deadZone(40, 43, 5)).toBe(40)
    expect(deadZone(40, 37, 5)).toBe(40)
    expect(deadZone(40, 52, 5)).toBe(47)
    expect(deadZone(40, 30, 5)).toBe(35)
  })

  it('eases toward where it wants to be, the same at any frame rate, and cuts when told', () => {
    expect(ease(0, 10, 0, 3)).toBe(0)
    // two half-steps land where one whole step does
    expect(ease(ease(0, 10, 0.05, 3), 10, 0.05, 3)).toBeCloseTo(ease(0, 10, 0.1, 3))
    const rig = new BroadcastRig()
    const [w, h] = PHONE_LANDSCAPE
    const at = (y: number) => ({ stage: 'play' as const, shot: 'tight' as const, los: 30, ball: [26, y] as [number, number], speed: 0 })
    rig.update(1 / 60, w, h, at(40), { bottom: 0, right: 0 }, true)
    expect(rig.along).toBeCloseTo(40)
    // the ball runs on 20 yards: a frame later the camera's only part of the way there
    rig.update(1 / 60, w, h, at(60), { bottom: 0, right: 0 })
    expect(rig.along).toBeGreaterThan(40)
    expect(rig.along).toBeLessThan(45)
    for (let i = 0; i < 180; i++) rig.update(1 / 60, w, h, at(60), { bottom: 0, right: 0 })
    // it settles with the ball on the edge of its window (the field ahead in view)
    expect(60 - rig.along).toBeCloseTo((0.15 * w) / rig.scale, 1)
    // the zoom eases too
    const before = rig.scale
    rig.update(1 / 60, w, h, { ...at(60), shot: 'wide' }, { bottom: 0, right: 0 })
    expect(rig.scale).toBeLessThan(before)
    expect(rig.scale).toBeGreaterThan(shotScale(w, h, 'wide'))
  })
})
