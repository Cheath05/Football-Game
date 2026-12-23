import { describe, expect, it } from 'vitest'

import { cameraOf } from '../settings'
import { glyph, textWidth } from './font'
import { distance, kit, lightness, skinOf, WHITE } from './palette'
import { insertionSort, popFill } from './render'
import {
  attacksRight,
  FIELD_TOP,
  FIELD_WIDTH,
  leftEnd,
  pixelScale,
  place,
  PPY,
  SCENE_H,
  sceneX,
  sceneY,
  SideRig,
  snapScale,
  worldU,
  worldV,
} from './sideCamera'

describe('the side view’s ends', () => {
  it('has the home team attack right in the 1st and 3rd quarters and overtime, left in the 2nd and 4th', () => {
    expect([1, 2, 3, 4, 5, 6].map((q) => attacksRight('home', q))).toEqual([true, false, true, false, true, true])
    expect([1, 2, 3, 4, 5].map((q) => attacksRight('away', q))).toEqual([false, true, false, true, false])
    // the team attacking right defends the left end zone
    expect(leftEnd(1)).toBe('home')
    expect(leftEnd(2)).toBe('away')
    expect(leftEnd(5)).toBe('home')
  })

  it('puts the offense’s frame on the fixed field, turned end for end when it attacks left', () => {
    expect(worldU(25, true)).toBe(25)
    expect(worldU(25, false)).toBe(75)
    expect(worldU(110, false)).toBe(-10) // the end line it attacks is the left one
    expect(worldV(10, true)).toBe(10)
    expect(worldV(10, false)).toBeCloseTo(FIELD_WIDTH - 10)
    // a change of possession doesn't move anyone on the fixed field: the new offense's frame is the
    // old one turned round (huddle.ts's toFrame), and it attacks the other way
    const [x, y] = [12, 40]
    expect(worldU(100 - y, false)).toBe(worldU(y, true))
    expect(worldV(FIELD_WIDTH - x, false)).toBeCloseTo(worldV(x, true))
  })
})

describe('the side view’s projection and camera', () => {
  it('draws the field across the screen, its width foreshortened, height upward', () => {
    expect(sceneX(10) - sceneX(0)).toBe(10 * PPY)
    expect(sceneY(0)).toBe(FIELD_TOP)
    const across = sceneY(FIELD_WIDTH) - sceneY(0)
    expect(across).toBeGreaterThan(FIELD_WIDTH * PPY * 0.3)
    expect(across).toBeLessThan(FIELD_WIDTH * PPY * 0.6)
    // a ball in the air is drawn above its spot
    expect(sceneY(20, 5)).toBeLessThan(sceneY(20))
  })

  it('scales by whole device pixels, closer on a tall phone, wider for passes and kicks', () => {
    for (const shot of ['tight', 'normal', 'wide'] as const) {
      const s = pixelScale(956, 440, shot, 3)
      expect(Math.abs(s * 3 - Math.round(s * 3))).toBeLessThan(1e-9)
    }
    expect(pixelScale(956, 440, 'tight', 3)).toBeGreaterThan(pixelScale(956, 440, 'wide', 3))
    // the yards along the width: fewer upright than sideways
    const along = (w: number, h: number) => w / pixelScale(w, h, 'normal', 3) / PPY
    expect(along(440, 956)).toBeLessThan(along(956, 440))
    expect(snapScale(2.9, 2)).toBe(3)
    // the players' finer pixels, two to a native one, are whole device pixels too
    expect((snapScale(2.4, 3) * 3) % 2).toBeCloseTo(0)
  })

  it('keeps the view on the scene, with the ball in the part a panel leaves', () => {
    const v = place(956, 440, sceneX(-30), 0, 3, { bottom: 0, right: 0 })
    expect(v.left).toBeGreaterThanOrEqual(sceneX(-14) - 1e-9)
    expect(v.top).toBe(0)
    const cx = sceneX(50)
    const panel = place(956, 440, cx, sceneY(26), 3, { bottom: 0, right: 400 })
    expect(panel.left + (956 - 400) / 3 / 2).toBeCloseTo(cx)
    // a view taller than the scene is centred on it
    const tall = place(440, 2000, cx, 0, 2, { bottom: 0, right: 0 })
    expect(tall.top).toBeCloseTo(SCENE_H / 2 - 500)
  })

  it('frames the line with the field ahead of the offense, whichever way it goes', () => {
    const rig = new SideRig()
    const target = { stage: 'set' as const, shot: 'normal' as const, los: 30, ball: [26, 30, 0] as [number, number, number], speed: 0 }
    const right = rig.update(1 / 60, 956, 440, 3, { ...target, right: true }, { bottom: 0, right: 0 }, true)
    expect(right.left + right.width / 2).toBeGreaterThan(sceneX(30))
    const left = rig.update(1 / 60, 956, 440, 3, { ...target, right: false }, { bottom: 0, right: 0 }, true)
    expect(left.left + left.width / 2).toBeLessThan(sceneX(70))
    // easing: a frame after the ball jumps 30 yards the camera is only part of the way
    const before = rig.cx
    rig.update(1 / 60, 956, 440, 3, { ...target, right: false, stage: 'play', ball: [26, 0, 0] }, { bottom: 0, right: 0 })
    expect(rig.cx).toBeGreaterThan(before)
    expect(rig.cx).toBeLessThan(sceneX(100))
  })
})

describe('the kits', () => {
  it('dresses the home team in its colours and the visitors in white, told apart', () => {
    const home = kit('#ba0c2f', '#000000', true)
    const away = kit('#1e3a8a', '#c9a227', false, home)
    expect(home.jersey).toBe('#ba0c2f')
    expect(away.jersey).toBe(WHITE)
    expect(away.trim).toBe('#1e3a8a')
    // a home team in white: the visitors wear their colours instead
    const white = kit('#ffffff', '#cc0000', true)
    const visitors = kit('#ffffff', '#003399', false, white)
    expect(distance(visitors.jersey, white.jersey)).toBeGreaterThan(150)
  })

  it('tells every pair of these teams apart, the same way whoever has the ball', () => {
    const all: [string, string][] = [['#241773', '#9e7c0c'], ['#03202f', '#a71930'], ['#e31837', '#ffb81c'], ['#0b162a', '#c83803'], ['#fb4f14', '#002244'], ['#000000', '#a5acaf'], ['#203731', '#ffb612'], ['#125740', '#ffffff'], ['#d3bc8d', '#101820'], ['#003594', '#869397'], ['#ffffff', '#cc0000']]
    for (const h of all) for (const a of all) {
      const home = kit(...h, true)
      const away = kit(...a, false, home)
      expect(distance(home.jersey, away.jersey)).toBeGreaterThanOrEqual(150)
      expect(distance(away.jersey, away.trim)).toBeGreaterThanOrEqual(90) // numbers you can read
    }
  })

  it('gives each player the same skin tone every time', () => {
    expect(skinOf(1234)).toBe(skinOf(1234))
    const seen = new Set(Array.from({ length: 200 }, (_, i) => skinOf(i)))
    expect(seen.size).toBe(5)
  })
})

describe('the pixel font and the little helpers', () => {
  it('has the letters and numbers it needs', () => {
    for (const ch of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!’') expect(glyph(ch).join('')).toContain('#')
    expect(textWidth('10', 2)).toBe(3 + 2 + 5)
    // every glyph a clean block, and no two alike (M and N, O and 0, B and 8, S and 5, I and 1...)
    const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    const seen = new Map<string, string>()
    for (const ch of chars) {
      const rows = glyph(ch)
      expect(rows).toHaveLength(7)
      for (const r of rows) expect(r).toHaveLength(rows[0].length)
      const key = rows.join('/')
      expect(seen.get(key), `${ch} looks like ${seen.get(key)}`).toBeUndefined()
      seen.set(key, ch)
    }
    // M has two peaks with a dip between them; N a single diagonal
    expect(glyph('M')[1]).toBe('###.###')
    expect(glyph('M')[3]).toBe('##.#.##')
    expect(glyph('O')[0].length).toBeGreaterThan(glyph('0')[0].length)
  })

  it('sorts the players deepest first without allocating', () => {
    const order = [0, 1, 2, 3]
    insertionSort(order, [5, 1, 3, 1])
    expect(order).toEqual([1, 3, 2, 0])
  })

  it('moves the old camera choices to the side view once, and keeps a choice made since', () => {
    expect(cameraOf({ camera: 'overhead' })).toBe('side')
    expect(cameraOf({})).toBe('side')
    expect(cameraOf({ camera: 'overhead', cameraV: 2 } as never)).toBe('overhead')
    expect(cameraOf({ camera: 'side', cameraV: 2 } as never)).toBe('side')
  })
})

describe('the words over a play', () => {
  it('are light enough to read for a dark team', () => {
    expect(popFill('#e31837', '#ffb81c')).toBe('#e31837')
    for (const [primary, secondary] of [['#000000', '#a5acaf'], ['#03202f', '#a71930'], ['#0b162a', '#101010']]) expect(lightness(popFill(primary, secondary))).toBeGreaterThanOrEqual(0.25)
  })
})
