import { describe, expect, it } from 'vitest'

import { kit } from '../pixel/palette'
import { ramps } from './kit'
import * as pose from './pose'
import { Raster } from './raster'
import { shapes } from './skeleton'

const motion = (extra: Partial<pose.Motion> = {}): pose.Motion => ({ phase: 0, speed: 0, mf: 1, ms: 0, leanF: 0, leanS: 0, beat: 0, ...extra })

const POSES: Record<string, pose.Pose> = {
  relaxed: pose.relaxed(motion(), 0),
  ready: pose.ready(motion()),
  run: pose.running(motion({ speed: 7, phase: 1 })),
  backpedal: pose.running(motion({ speed: 3, mf: -1 })),
  shuffle: pose.running(motion({ speed: 3, mf: 0, ms: 1 })),
  carry: pose.running(motion({ speed: 8 }), true, 1),
  hold: pose.holding(motion()),
  windup: pose.throwing(-0.6),
  release: pose.throwing(0.2),
  catch: pose.catching(motion(), 1, 1),
  block: pose.blocking(motion(), 0.5),
  stance: pose.stance(motion(), true),
  kick: pose.kicking(0.8),
  kneel: pose.kneeling(),
  dive: pose.diving(1),
  down: pose.falling(1, true, 3, false),
  up: pose.rising(0.5),
  cheer: pose.celebrating(motion(), 2, false),
}

describe('the players’ bodies', () => {
  const raster = new Raster(80, 80)
  const colors = ramps(kit('#00274c', '#ffcb05', true), 2)
  const paint = (p: pose.Pose, yaw: number, finish: 'pixel' | 'smooth' = 'pixel') => {
    raster.paint(shapes(p, { wide: 1, tall: 1 }, { yaw, pitch: 0.36 }, ''), 22, 40, 66, colors, 12, finish)
    let [n, top, edge] = [0, 80, false]
    for (let y = 0; y < 80; y++) for (let x = 0; x < 80; x++) {
      if (!raster.rgba[(y * 80 + x) * 4 + 3]) continue
      n++
      top = Math.min(top, y)
      if (x === 0 || y === 0 || x === 79 || y === 79) edge = true
    }
    return { n, top, edge, picture: raster.rgba.slice() }
  }

  it('every pose is whole, in its cell, from every side and in both finishes', () => {
    for (const [name, p] of Object.entries(POSES)) {
      expect([...p].every(Number.isFinite), name).toBe(true)
      for (let k = 0; k < 8; k++) for (const finish of ['pixel', 'smooth'] as const) {
        const r = paint(p, (k * Math.PI) / 4, finish)
        expect(r.n, `${name} ${k}`).toBeGreaterThan(250)
        expect(r.edge, `${name} ${k}`).toBe(false)
      }
    }
  })

  it('looks different from the front, the back and each side, and moves through his stride', () => {
    const seen = [0, 1, 2, 3].map((k) => paint(POSES.run, (k * Math.PI) / 2).picture.join())
    expect(new Set(seen).size).toBe(4)
    const strides = [0, 1.5, 3, 4.5].map((phase) => paint(pose.running(motion({ speed: 7, phase })), 0).picture.join())
    expect(new Set(strides).size).toBe(4)
  })

  it('is low in his stance and lying down, and up on his feet running', () => {
    const top = (p: pose.Pose) => paint(p, 0).top
    expect(top(POSES.down)).toBeGreaterThan(top(POSES.stance))
    expect(top(POSES.stance)).toBeGreaterThan(top(POSES.run))
  })
})
