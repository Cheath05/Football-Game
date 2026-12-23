import type { Anim, LiveTeam, Play, PlayKind, Side } from '../../../api/types'
import type { Figure } from '../bodies'
import { shotFor } from '../broadcast'
import type { Impact } from '../fx'
import { drawOutlined, drawText, textWidth } from './font'
import { kit, lightness, mix, shade, type Kit } from './palette'
import { carrierAt, marks } from '../rig/acts'
import { ramps } from '../rig/kit'
import { Raster } from '../rig/raster'
import type { V3 } from '../rig/skeleton'
import { ballShapes, PlayerSheet, skinFor } from '../rig/sprites'
import { benchMen, FINE, GRASS_A, paintCrowd, paintPost, paintShadow, paintStadium, POST_H, POST_W, SIDE_LOOK, type SceneTeam } from './scene'
import {
  attacksRight,
  FIELD_H,
  FIELD_TOP,
  FIELD_WIDTH,
  FRONT_ROWS,
  leftEnd,
  NEAR_SIDE,
  SCENE_H,
  PPY,
  SCENE_W,
  sceneX,
  sceneY,
  SideRig,
  SKY,
  STANDS,
  worldU,
  worldV,
  type View,
} from './sideCamera'

// The side view's renderer (docs/LIVE.md, "Side view"): each frame it draws the stadium, the
// crowd, the field's lines for this down, the players (deepest first, so the nearer ones stand in
// front), the ball and the big moments into a small native-resolution picture, then scales that up
// with whole pixels. The director hands it the picture as the snap has it (the offense's frame);
// it turns that onto the fixed field by the quarter. Presentation only.

export interface PixelEffect {
  impact: Impact
  age: number // seconds since it went off (wall clock)
  x: number // offense frame
  y: number
  size: number
  key: number // tells one effect from another (when it went off)
}

export interface PixelInput {
  ctx: CanvasRenderingContext2D
  cssW: number
  cssH: number
  ratio: number
  home: LiveTeam
  away: LiveTeam
  offense: Side // whose frame the picture is in
  period: number
  play: Play | null // the snap on screen (null between snaps)
  anim: Anim | null
  stage: 'between' | 'set' | 'play'
  kind: PlayKind | null
  landed: boolean
  t: number // snap seconds
  los: number | null
  firstDown: number | null
  down: number | null
  ball: [number, number, number] | null
  prevBall: [number, number, number] | null // a tenth of a second ago
  carrier: number
  positions: ArrayLike<number> | null
  figures: Figure[]
  jerseys: (number | null)[]
  effects: PixelEffect[]
  puffs: { age: number; x: number; y: number; size: number }[]
  burst: number // the carrier's speed lines (0-1)
  tee: [number, number] | null
  shake: number // the camera shake now (yards)
  inset: { bottom: number; right: number }
  cut: boolean
  dt: number // wall seconds since the last frame
  clock: number // wall seconds the picture has run
  frameDt: number // game seconds since the last frame
  still: boolean // less motion
}

const POP = 1.1
const BURST = 0.45
const PUFF = 0.55
const KICKS = new Set<PlayKind>(['punt', 'kickoff', 'onside', 'fg', 'xp'])
const BALL_RAMPS = ramps(kit('#808080', '#ffffff', true), 0)
const LOS_BLUE = '#58b4ff'
const FIRST_YELLOW = '#ffd23f'

function teamOf(t: LiveTeam, k: Kit): SceneTeam {
  // an NFL team's end zone has its abbreviation (no wordmarks)
  return { abbr: t.abbr, name: (t.level !== 'NFL' && t.nickname) || t.abbr, primary: t.color_primary, secondary: t.color_secondary, kit: k }
}

export class PixelView {
  private rig = new SideRig()
  private buffer: HTMLCanvasElement | null = null
  private g: CanvasRenderingContext2D | null = null
  private stadium: HTMLCanvasElement | null = null
  private crowd: (HTMLCanvasElement | null)[] = []
  private stadiumKey = ''
  private teamsKey = ''
  private sheet = new PlayerSheet()
  private lastAnim: Anim | null = null
  private lastT = 0
  private men: ReturnType<typeof benchMen> = []
  private teams: Record<Side, SceneTeam> | null = null
  private posts: [HTMLCanvasElement | null, HTMLCanvasElement | null] = [null, null]
  private ballRaster = new Raster(24, 24)
  private ballCanvas: HTMLCanvasElement | null = null
  private shadow: HTMLCanvasElement | null = null
  private shadowWide: HTMLCanvasElement | null = null
  private ballShadow: HTMLCanvasElement | null = null
  private pops = new Map<string, HTMLCanvasElement | null>()
  private order: number[] = []
  private depth = new Float64Array(24)
  private lastLeft: Side | null = null
  private excite = 0
  private exciteSide: Side = 'home'
  private seenEffects = new Set<number>()
  private drive: { side: Side; id: number | null; yardline: number } | null = null

  /** The crowd reacts: ``side``'s fans on their feet for a moment (``level`` 0-1). */
  cheer(side: Side, level: number) {
    if (level >= this.excite * 0.7 || side === this.exciteSide) {
      this.exciteSide = side
      this.excite = Math.max(this.excite, Math.min(1, level))
    }
  }

  /** The picture changed games or was left: start the camera afresh next time. */
  reset() {
    this.rig = new SideRig()
    this.drive = null
  }

  private ensureTeams(home: LiveTeam, away: LiveTeam) {
    const key = `${home.key}|${home.color_primary}|${home.color_secondary}|${away.key}|${away.color_primary}|${away.color_secondary}`
    if (key === this.teamsKey && this.teams) return
    const hk = kit(home.color_primary, home.color_secondary, true)
    const ak = kit(away.color_primary, away.color_secondary, false, hk)
    this.teams = { home: teamOf(home, hk), away: teamOf(away, ak) }
    this.teamsKey = key
    this.stadiumKey = ''
    this.crowd = paintCrowd(this.teams.home, this.teams.away)
    if (!this.posts[0]) {
      this.posts = [paintPost(-1), paintPost(1)]
      this.shadow = paintShadow(24, 8, 0.36)
      this.shadowWide = paintShadow(40, 10, 0.32)
      this.ballShadow = paintShadow(9, 4, 0.4)
      this.ballCanvas = document.createElement('canvas')
      this.ballCanvas.width = this.ballCanvas.height = this.ballRaster.w
    }
    this.men = [...benchMen(this.teams.home, FIELD_TOP - 4, false, 1), ...benchMen(this.teams.away, FIELD_TOP + FIELD_H + NEAR_SIDE - 3, true, 2)]
  }

  private ensureStadium(period: number) {
    const left = leftEnd(period)
    const key = `${this.teamsKey}|${left}`
    if (key === this.stadiumKey || !this.teams) return
    const right: Side = left === 'home' ? 'away' : 'home'
    this.stadium = paintStadium(this.teams[left], this.teams[right], this.teams.home, this.teams.away)
    this.stadiumKey = key
  }

  private ensureBuffer(w: number, h: number): CanvasRenderingContext2D | null {
    if (typeof document === 'undefined') return null
    if (!this.buffer || this.buffer.width < w || this.buffer.height < h) {
      this.buffer = document.createElement('canvas')
      this.buffer.width = Math.ceil(w / 64) * 64
      this.buffer.height = Math.ceil(h / 64) * 64
      this.g = this.buffer.getContext('2d')
      if (this.g) this.g.imageSmoothingEnabled = false
    }
    return this.g
  }

  draw(p: PixelInput) {
    this.ensureTeams(p.home, p.away)
    this.ensureStadium(p.period)
    const right = attacksRight(p.offense, p.period)
    const left = leftEnd(p.period)
    // the teams change ends at a quarter: the camera cuts to the new side
    const flipped = this.lastLeft !== null && this.lastLeft !== left
    this.lastLeft = left
    const cut = p.cut || flipped
    this.noteDrive(p)

    // the camera
    const ball = p.ball ?? [FIELD_WIDTH / 2, p.los ?? 50, 0]
    const speed = p.prevBall && p.ball ? (p.ball[1] - p.prevBall[1]) / 0.1 : 0
    const shot = shotFor({ kind: p.kind, stage: p.stage, landed: p.landed })
    const view = this.rig.update(p.dt, p.cssW, p.cssH, p.ratio, { stage: p.stage, shot, right, los: p.los ?? ball[1], ball, speed }, p.inset, cut)
    const g = this.ensureBuffer((view.width + 2) * FINE, (view.height + 2) * FINE)
    if (!g) return
    const ox = Math.floor(view.left)
    const oy = Math.floor(view.top)
    const W = view.width + 1
    const H = view.height + 1

    // the stadium, the lines and the words in its own pixels; the players in finer ones
    g.imageSmoothingEnabled = false
    g.setTransform(FINE, 0, 0, FINE, 0, 0)
    this.backdrop(g, ox, oy, W, H, p)
    g.setTransform(1, 0, 0, 1, 0, 0)
    for (const m of this.men) if (m.image) g.drawImage(m.image, Math.round((m.x - ox) * FINE) - SIDE_LOOK.footX, Math.round((m.y - oy) * FINE) - SIDE_LOOK.footY)
    g.setTransform(FINE, 0, 0, FINE, 0, 0)
    this.marks(g, ox, oy, p, right)
    this.players(g, ox, oy, p, right)
    g.setTransform(FINE, 0, 0, FINE, 0, 0)
    this.effects(g, ox, oy, p, right, view)

    // up to the screen: whole device pixels per native pixel, scrolled by whole device pixels
    const dev = view.scale * p.ratio
    const ctx = p.ctx
    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.imageSmoothingEnabled = false
    const shake = p.shake ? Math.round(Math.sin(p.clock * 71) * p.shake * 8 * dev * 0.3) : 0
    const fx = -Math.round((view.left - ox) * dev) + shake
    const fy = -Math.round((view.top - oy) * dev)
    ctx.drawImage(this.buffer!, 0, 0, W * FINE, H * FINE, fx, fy, W * dev, H * dev)
  }

  /** The current drive's start: the first scrimmage snap of a possession (in the offense's frame). */
  private noteDrive(p: PixelInput) {
    const play = p.play
    if (!play || KICKS.has(play.kind) || play.down === null) return
    if (!this.drive || this.drive.side !== play.offense || this.drive.id !== play.drive) {
      this.drive = { side: play.offense, id: play.drive, yardline: play.yardline }
    }
  }

  // --- The stadium and the crowd -----------------------------------------------------------------

  private backdrop(g: CanvasRenderingContext2D, ox: number, oy: number, W: number, H: number, p: PixelInput) {
    // past the scene's edges (a view taller than it): the night sky above, the dark below
    g.fillStyle = '#0b1230'
    g.fillRect(0, 0, W, Math.max(0, -oy))
    g.fillStyle = '#14161d'
    g.fillRect(0, Math.max(0, SCENE_H - oy), W, H)
    if (this.stadium) blit(g, this.stadium, ox, oy, W, H, 0, 0)
    // the crowd: still, shuffling now and then; on its feet for a big moment
    this.excite = Math.max(0, this.excite - p.dt * 0.45)
    let frame = Math.floor(p.clock / 0.7) % 2
    if (this.excite > 0.08 && !p.still) {
      const up = this.exciteSide === 'home' ? 2 : 3
      frame = Math.floor(p.clock * (6 + 6 * this.excite)) % 2 ? up : 0
    }
    const crowd = this.crowd[frame]
    if (crowd) {
      blit(g, crowd, ox, oy, W, H, SKY, 0, STANDS)
      blit(g, crowd, ox, oy, W, H, SCENE_H - FRONT_ROWS, STANDS, FRONT_ROWS)
    }
  }

  // --- The lines for this down ---------------------------------------------------------------------

  private marks(g: CanvasRenderingContext2D, ox: number, oy: number, p: PixelInput, right: boolean) {
    const top = FIELD_TOP - oy
    const column = (y: number, color: string, w: number, dotted = false) => {
      const x = Math.round(sceneX(worldU(y, right))) - ox
      g.fillStyle = color
      if (!dotted) g.fillRect(x - (w > 1 ? 1 : 0), top, w, FIELD_H)
      else for (let k = 0; k < FIELD_H; k += 3) g.fillRect(x, top + k, 1, 1)
      return x
    }
    const kick = p.kind !== null && KICKS.has(p.kind)
    if (this.drive && this.drive.side === p.offense && p.los !== null && Math.abs(this.drive.yardline - p.los) > 0.5 && !kick) {
      column(this.drive.yardline, mix(GRASS_A, '#ffffff', 0.45), 1, true)
    }
    if (p.los !== null) column(p.los, LOS_BLUE, 1)
    if (p.firstDown !== null && p.firstDown < 100 && !kick) column(p.firstDown, FIRST_YELLOW, 2)
    // the chains and the down marker on the near sideline
    if (p.los !== null && p.firstDown !== null && p.down !== null && p.firstDown < 100 && !kick) {
      const y = Math.round(sceneY(FIELD_WIDTH)) + 10 - oy
      const a = Math.round(sceneX(worldU(p.firstDown - 10, right))) - ox
      const b = Math.round(sceneX(worldU(p.firstDown, right))) - ox
      g.fillStyle = '#20232b'
      g.fillRect(Math.min(a, b), y, Math.abs(b - a), 1)
      for (const x of [a, b]) {
        g.fillStyle = '#d8dbe2'
        g.fillRect(x, y - 9, 1, 10)
        g.fillStyle = '#ff7b2e'
        g.fillRect(x - 1, y - 11, 3, 3)
      }
      const x = Math.round(sceneX(worldU(p.los, right))) - ox
      g.fillStyle = '#d8dbe2'
      g.fillRect(x, y - 9, 1, 11)
      g.fillStyle = '#20232b'
      g.fillRect(x - 4, y - 19, 9, 10)
      g.fillStyle = '#ff7b2e'
      g.fillRect(x - 3, y - 18, 7, 8)
      g.fillStyle = '#15171d'
      drawDigit(g, String(Math.min(4, p.down)), x - 1, y - 17)
    }
  }

  // --- The players, the posts and the ball -----------------------------------------------------------

  private players(g: CanvasRenderingContext2D, ox: number, oy: number, p: PixelInput, right: boolean) {
    const pos = p.positions
    const defense: Side = p.offense === 'home' ? 'away' : 'home'
    const m = p.anim ? marks(p.anim) : null
    const playing = p.stage === 'play'
    const { t, carrier } = p
    let ballInHands = false
    // a jump in the picture (a scrub, a new snap) repaints everyone; else each man in his turn
    const jump = p.cut || p.anim !== this.lastAnim || Math.abs(t - this.lastT) > 0.4
    this.lastAnim = p.anim
    this.lastT = t
    this.sheet.fit(SIDE_LOOK)
    // depth order: the players and both goalposts, the farthest first
    const order = this.order
    order.length = 0
    const n = pos ? 22 : 0
    for (let i = 0; i < n; i++) {
      // the men on the ground lie under the ones standing over them
      this.depth[i] = worldV(pos![2 * i], right) - (p.figures[i].lie > 0.5 ? 0.9 : 0)
      order.push(i)
    }
    this.depth[22] = FIELD_WIDTH / 2
    this.depth[23] = FIELD_WIDTH / 2 + 0.01
    order.push(22, 23)
    insertionSort(order, this.depth)
    // the shadows first: nobody stands in front of his own team-mate's feet
    g.setTransform(1, 0, 0, 1, 0, 0)
    for (let i = 0; i < n; i++) {
      const f = p.figures[i]
      const wide = f.lie > 0.5 || f.dive
      const sh = wide ? this.shadowWide : this.shadow
      const [sx, sy] = this.spot(pos!, i, ox, oy, right)
      if (sh) g.drawImage(sh, sx - (sh.width >> 1), sy - (sh.height >> 1))
    }
    this.speedLines(g, ox, oy, p, right)
    for (const i of order) {
      if (i >= 22) {
        const post = this.posts[i - 22]
        if (!post) continue
        const u = i === 22 ? -10 : 110
        g.setTransform(FINE, 0, 0, FINE, 0, 0)
        g.drawImage(post, Math.round(sceneX(u)) - ox - POST_W / 2, Math.round(sceneY(FIELD_WIDTH / 2)) - oy - (POST_H - 1))
        g.setTransform(1, 0, 0, 1, 0, 0)
        continue
      }
      const f = p.figures[i]
      const team: Side = i < 11 ? p.offense : defense
      const [sx, sy] = this.spot(pos!, i, ox, oy, right)
      const jersey = p.jerseys[i] ?? null
      // his facing on the screen: along the field is across it, the near sideline toward us
      const way = right ? 1 : -1
      const yaw = Math.atan2(way * Math.cos(f.yaw), way * Math.sin(f.yaw))
      this.sheet.paint(i, f, yaw, { kit: this.teams![team].kit, skin: skinFor(jersey, i, team === 'home', p.home.key), number: jersey }, p.clock, jump)
      this.sheet.stamp(g, i, sx, sy)
      if (f.ball) ballInHands = true
      // the man with the ball: a small marker over his head while it's live
      if (i === carrier && playing && t > 0.3 && f.lie < 0.3 && !f.dive && (!m || ((m.tdAt < 0 || t < m.tdAt) && t < m.whistleAt))) {
        const top = sy - 53
        g.fillStyle = '#15171d'
        for (let k = 0; k < 6; k++) g.fillRect(sx - 6 + k, top + k, 12 - 2 * k, 1)
        g.fillStyle = FIRST_YELLOW
        for (let k = 0; k < 4; k++) g.fillRect(sx - 4 + k, top + 1 + k, 8 - 2 * k, 1)
      }
    }
    g.setTransform(FINE, 0, 0, FINE, 0, 0)
    // the kickoff's tee
    if (p.tee) {
      const tx = Math.round(sceneX(worldU(p.tee[1], right))) - ox
      const ty = Math.round(sceneY(worldV(p.tee[0], right))) - oy
      g.fillStyle = '#ff7a1a'
      g.fillRect(tx - 1, ty - 1, 3, 1)
      g.fillStyle = '#c95500'
      g.fillRect(tx, ty - 2, 1, 1)
    }
    g.setTransform(1, 0, 0, 1, 0, 0)
    if (p.ball && !ballInHands) this.ball(g, ox, oy, p, right)
  }

  /** The carrier's speed lines, bursting away from a missed tackle: low and faint behind him, under
   * everyone (in the players' pixels). */
  private speedLines(g: CanvasRenderingContext2D, ox: number, oy: number, p: PixelInput, right: boolean) {
    if (p.burst <= 0 || p.carrier < 0 || !p.positions || !p.prevBall || !p.ball) return
    const [sx, sy] = this.spot(p.positions, p.carrier, ox, oy, right)
    const dir = Math.sign(worldU(p.ball[1], right) - worldU(p.prevBall[1], right)) || 1
    const len = Math.round(8 + 18 * p.burst)
    g.fillStyle = '#ffffff'
    for (const [dy, extra] of [[-34, 2], [-26, 9], [-17, 4], [-9, 11]] as const) {
      // fading out behind him
      for (let k = 0; k < 3; k++) {
        g.globalAlpha = 0.6 * p.burst * (1 - k / 3)
        const w = Math.round(len / 3)
        g.fillRect(dir > 0 ? sx - 14 - extra - w * (k + 1) : sx + 14 + extra + w * k, sy + dy, w, 1)
      }
    }
    g.globalAlpha = 1
  }

  /** Where player ``i``'s feet are in the buffer (the players' pixels). */
  private spot(pos: ArrayLike<number>, i: number, ox: number, oy: number, right: boolean): [number, number] {
    return [Math.round((sceneX(worldU(pos[2 * i + 1], right)) - ox) * FINE), Math.round((sceneY(worldV(pos[2 * i], right)) - oy) * FINE)]
  }

  private ball(g: CanvasRenderingContext2D, ox: number, oy: number, p: PixelInput, right: boolean) {
    const [bx, by, bh] = p.ball!
    const u = worldU(by, right)
    const v = worldV(bx, right)
    const sx = Math.round((sceneX(u) - ox) * FINE)
    const groundY = Math.round((sceneY(v) - oy) * FINE)
    const sy = Math.round((sceneY(v, Math.max(0.15, bh)) - oy) * FINE)
    if (this.ballShadow) g.drawImage(this.ballShadow, sx - 4, groundY - 2)
    // which way it's turned: a spiral's nose follows its flight, the laces rolling round; a kick
    // tumbles end over end; a dead ball lies along the field
    let d: V3 = [1, 0, 0]
    let roll = 0.5
    const mode = flightOf(p)
    if (p.prevBall && mode !== 'carried') {
      const du = u - worldU(p.prevBall[1], right)
      const dv = v - worldV(p.prevBall[0], right)
      const dh = bh - p.prevBall[2]
      const n = Math.hypot(du, dv, dh)
      if (n > 0.05) d = [du / n, (dv * 0.35 - dh * 0.94) / n, (dv * 0.94 + dh * 0.35) / n]
      if (mode === 'tumble') {
        const a = p.t * 11
        d = [Math.cos(a) * (du >= 0 ? 1 : -1), Math.sin(a), 0.2]
      } else roll = p.t * 24
    }
    const c = this.ballRaster.w / 2
    this.ballRaster.paint(ballShapes(d, roll, 0.36), PPY * FINE, c, c, BALL_RAMPS, null, 'pixel')
    const canvas = this.ballCanvas
    const own = canvas?.getContext('2d')
    if (!canvas || !own) return
    own.putImageData(this.ballRaster.image(), 0, 0)
    g.drawImage(canvas, sx - c, sy - c - (bh > 0.4 ? 0 : 1))
  }

  // --- The big moments -------------------------------------------------------------------------

  private effects(g: CanvasRenderingContext2D, ox: number, oy: number, p: PixelInput, right: boolean, view: View) {
    const at = (x: number, y: number, h = 0): [number, number] => [Math.round(sceneX(worldU(y, right))) - ox, Math.round(sceneY(worldV(x, right), h)) - oy]
    // turf thrown up by hard hits
    if (!p.still) {
      for (const puff of p.puffs) {
        const k = puff.age / PUFF
        if (k >= 1) continue
        const [sx, sy] = at(puff.x, puff.y)
        for (let j = 0; j < 7; j++) {
          const vx = (((j * 37) % 7) - 3) * 2.4 * puff.size
          const vy = (6 + ((j * 53) % 5) * 2) * puff.size
          const tt = k * 0.55
          g.fillStyle = j % 2 ? '#8a6a3a' : '#5c9a42'
          g.fillRect(Math.round(sx + vx * tt * 3), Math.round(sy - (vy * tt * 3 - 40 * tt * tt * 3)), 1, 1)
        }
      }
    }
    // a new big moment gets the crowd up
    for (const e of p.effects) {
      if (this.seenEffects.has(e.key)) continue
      this.seenEffects.add(e.key)
      if (this.seenEffects.size > 64) this.seenEffects.clear()
      const side: Side = e.impact.side === 'offense' ? p.offense : p.offense === 'home' ? 'away' : 'home'
      const level = e.impact.text === 'TOUCHDOWN' ? 1 : e.impact.text === 'PICKED OFF' ? 0.9 : 0.6
      this.cheer(side, level)
    }
    // hit bursts: a pixel star in the team's colour
    for (const e of p.effects) {
      if (!e.impact.burst || e.age >= BURST) continue
      const k = p.still ? 0.5 : e.age / BURST
      const [sx, sy] = at(e.x, e.y, 1.2)
      const team = this.teams![e.impact.side === 'offense' ? p.offense : p.offense === 'home' ? 'away' : 'home']
      const r = Math.round(4 + 9 * k)
      const color = k < 0.5 ? '#ffffff' : team.kit.jersey === '#f3f2ee' ? team.primary : team.kit.jersey
      for (let a = 0; a < 8; a++) {
        const ang = (a / 8) * Math.PI * 2 + 0.2
        const cx = Math.cos(ang)
        const cy = Math.sin(ang) * 0.75
        for (let d = 0; d < 3; d++) {
          g.fillStyle = d === 0 ? FIRST_YELLOW : color
          g.fillRect(Math.round(sx + cx * (r + d)), Math.round(sy + cy * (r + d)), 1, 1)
        }
      }
      if (k < 0.3) {
        g.fillStyle = '#ffffff'
        g.fillRect(sx - 1, sy - 1, 3, 3)
      }
    }
    // the text pop: the newest moment's, dropping in and blinking out
    const pop = p.effects[p.effects.length - 1]
    if (pop && pop.age < POP) {
      const k = pop.age / POP
      if (k > 0.78 && !p.still && Math.floor(pop.age * 16) % 2) return
      const side: Side = pop.impact.side === 'offense' ? p.offense : p.offense === 'home' ? 'away' : 'home'
      const scale = view.width >= 300 ? 3 : 2
      const sprite = this.popSprite(pop.impact.text, side, scale)
      if (!sprite) return
      const showW = (p.cssW - Math.max(0, p.inset.right)) / view.scale
      const showH = (p.cssH - Math.max(0, p.inset.bottom)) / view.scale
      const x = Math.round((view.left - ox) + showW / 2 - sprite.width / 2)
      let y = Math.round((view.top - oy) + Math.max(10, showH * 0.24))
      if (!p.still && k < 0.16) y -= Math.round((1 - k / 0.16) * 30)
      else if (!p.still && k < 0.24) y -= Math.round(Math.sin(((k - 0.16) / 0.08) * Math.PI) * 4)
      g.drawImage(sprite, x, y)
    }
  }

  private popSprite(text: string, side: Side, scale: number): HTMLCanvasElement | null {
    const key = `${text}|${side}|${scale}`
    if (this.pops.has(key)) return this.pops.get(key) ?? null
    if (typeof document === 'undefined' || !this.teams) return null
    const team = this.teams[side]
    const w = textWidth(text) * scale + 6 * scale
    const h = 7 * scale + 6 * scale
    const c = document.createElement('canvas')
    c.width = w
    c.height = h
    const g = c.getContext('2d')
    if (!g) return null
    const fill = popFill(team.kit.jersey === '#f3f2ee' ? team.primary : team.kit.jersey, team.secondary)
    const light = mix(fill, '#ffffff', 0.55)
    // a dark edge two pixels thick, the team colour, a light top half
    g.fillStyle = '#0d0f14'
    for (let dx = -2; dx <= 2; dx++) for (let dy = -2; dy <= 3; dy++) drawText2(g, text, 3 * scale + dx * Math.ceil(scale / 2), 3 * scale + dy * Math.ceil(scale / 2), scale)
    drawOutlined(g, text, 3 * scale, 3 * scale, fill, shade(fill, 0.5), { sx: scale, sy: scale })
    g.save()
    g.beginPath()
    g.rect(0, 0, w, 3 * scale + Math.floor(3.5 * scale))
    g.clip()
    g.fillStyle = light
    drawText2(g, text, 3 * scale, 3 * scale, scale)
    g.restore()
    this.pops.set(key, c)
    return c
  }
}

/** The words' colour: the team's, lighter when it's too dark to read on their dark edge. */
export function popFill(color: string, secondary: string): string {
  if (lightness(color) >= 0.25) return color
  return lightness(secondary) >= 0.3 ? secondary : mix(color, '#ffffff', 0.4)
}

function drawText2(g: CanvasRenderingContext2D, text: string, x: number, y: number, scale: number) {
  drawText(g, text, x, y, { sx: scale, sy: scale })
}

function drawDigit(g: CanvasRenderingContext2D, digit: string, x: number, y: number) {
  // a 3×5 digit for the down marker
  const DIGITS: Record<string, string[]> = {
    '1': ['.#.', '##.', '.#.', '.#.', '###'],
    '2': ['##.', '..#', '.#.', '#..', '###'],
    '3': ['##.', '..#', '.#.', '..#', '##.'],
    '4': ['#.#', '#.#', '###', '..#', '..#'],
  }
  const rows = DIGITS[digit] ?? DIGITS['1']
  rows.forEach((row, r) => row.split('').forEach((ch, c) => ch === '#' && g.fillRect(x + c, y + r, 1, 1)))
}

/** ``image`` (scene pixels, its top at scene row ``sceneTop``; ``srcTop``/``rows``: the band of it
 * to use) into the view at scene offset (ox, oy). */
function blit(g: CanvasRenderingContext2D, image: HTMLCanvasElement, ox: number, oy: number, W: number, H: number, sceneTop: number, srcTop: number, rows = image.height) {
  const x0 = Math.max(0, ox)
  const x1 = Math.min(SCENE_W, ox + W)
  const y0 = Math.max(sceneTop, oy)
  const y1 = Math.min(sceneTop + rows, oy + H)
  if (x1 <= x0 || y1 <= y0) return
  g.drawImage(image, x0, srcTop + (y0 - sceneTop), x1 - x0, y1 - y0, x0 - ox, y0 - oy, x1 - x0, y1 - y0)
}

/** Sorts ``order`` by ``key`` (ascending), in place, without allocating. */
export function insertionSort(order: number[], key: ArrayLike<number>) {
  for (let a = 1; a < order.length; a++) {
    const v = order[a]
    const k = key[v]
    let b = a - 1
    while (b >= 0 && key[order[b]] > k) {
      order[b + 1] = order[b]
      b--
    }
    order[b + 1] = v
  }
}

/** What the ball's doing: thrown (a spiral), kicked (tumbling), or neither. */
function flightOf(p: PixelInput): 'carried' | 'spiral' | 'tumble' {
  const anim = p.anim
  if (!anim || p.stage !== 'play') return 'carried'
  let mode: 'carried' | 'spiral' | 'tumble' = 'carried'
  for (const e of anim.events) {
    if (e.t > p.t + 1e-6) break
    if (e.kind === 'throw' || e.kind === 'snap' || e.kind === 'pitch') mode = 'spiral'
    else if (e.kind === 'kick' || e.kind === 'punt' || e.kind === 'blocked') mode = 'tumble'
    else if (['catch', 'interception', 'incomplete', 'breakup', 'recovery', 'touchback', 'fair_catch', 'good', 'no_good', 'handoff'].includes(e.kind)) mode = 'carried'
  }
  if (mode === 'carried' && carrierAt(anim, p.t) < 0 && (p.ball?.[2] ?? 0) > 0.5) return 'spiral'
  const k = anim.kick
  if (k && k.kind === 'punt' && p.t >= k.contact && mode === 'tumble' && k.to[1] - k.from[1] >= 38) return 'spiral'
  return mode
}
