import type { Anim, LiveTeam, Play, PlayKind, Side } from '../../../api/types'
import type { Figure } from '../bodies'
import { shotFor } from '../broadcast'
import type { Impact } from '../fx'
import { drawOutlined, drawText, textWidth } from './font'
import { kit, lightness, mix, shade, skinOf, type Kit } from './palette'
import { carrierAt, catching, celebrating, linemen, marks, pickFrame, throwing, type PoseInput } from './pose'
import { BALL_FRAMES, GRASS_A, paintBall, paintCrowd, paintPost, paintShadow, paintStadium, POST_H, POST_W, type SceneTeam } from './scene'
import {
  attacksRight,
  FIELD_H,
  FIELD_TOP,
  FIELD_WIDTH,
  FRONT_ROWS,
  leftEnd,
  SCENE_H,
  SCENE_W,
  sceneX,
  sceneY,
  screenFacing,
  SideRig,
  SKY,
  STANDS,
  worldU,
  worldV,
  type View,
} from './sideCamera'
import { ANCHOR_X, ANCHOR_Y, CELL_W, FRAME, SpriteBank } from './sprites'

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
  private banks: Record<Side, SpriteBank> | null = null
  private teams: Record<Side, SceneTeam> | null = null
  private posts: [HTMLCanvasElement | null, HTMLCanvasElement | null] = [null, null]
  private balls: (HTMLCanvasElement | null)[] = []
  private shadow: HTMLCanvasElement | null = null
  private shadowWide: HTMLCanvasElement | null = null
  private ballShadow: HTMLCanvasElement | null = null
  private pops = new Map<string, HTMLCanvasElement | null>()
  private facing = new Int8Array(22).fill(1)
  private last = new Float64Array(44)
  private seen = false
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
    this.seen = false
    this.drive = null
  }

  private ensureTeams(home: LiveTeam, away: LiveTeam) {
    const key = `${home.key}|${home.color_primary}|${home.color_secondary}|${away.key}|${away.color_primary}|${away.color_secondary}`
    if (key === this.teamsKey && this.banks && this.teams) return
    const hk = kit(home.color_primary, home.color_secondary, true)
    const ak = kit(away.color_primary, away.color_secondary, false, hk)
    this.banks = { home: new SpriteBank(hk), away: new SpriteBank(ak) }
    this.teams = { home: teamOf(home, hk), away: teamOf(away, ak) }
    this.teamsKey = key
    this.stadiumKey = ''
    this.crowd = paintCrowd(this.teams.home, this.teams.away)
    if (!this.posts[0]) {
      this.posts = [paintPost(-1), paintPost(1)]
      this.balls = BALL_FRAMES.map(paintBall)
      this.shadow = paintShadow(11, 3, 0.38)
      this.shadowWide = paintShadow(19, 4, 0.34)
      this.ballShadow = paintShadow(5, 2, 0.4)
    }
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
    const banks = this.banks!
    const right = attacksRight(p.offense, p.period)
    const left = leftEnd(p.period)
    // the teams change ends at a quarter: the camera cuts to the new side
    const flipped = this.lastLeft !== null && this.lastLeft !== left
    this.lastLeft = left
    const cut = p.cut || flipped
    if (flipped) this.seen = false
    this.noteDrive(p)

    // the camera
    const ball = p.ball ?? [FIELD_WIDTH / 2, p.los ?? 50, 0]
    const speed = p.prevBall && p.ball ? (p.ball[1] - p.prevBall[1]) / 0.1 : 0
    const shot = shotFor({ kind: p.kind, stage: p.stage, landed: p.landed })
    const view = this.rig.update(p.dt, p.cssW, p.cssH, p.ratio, { stage: p.stage, shot, right, los: p.los ?? ball[1], ball, speed }, p.inset, cut)
    const g = this.ensureBuffer(view.width + 2, view.height + 2)
    if (!g) return
    const ox = Math.floor(view.left)
    const oy = Math.floor(view.top)
    const W = view.width + 1
    const H = view.height + 1

    this.backdrop(g, ox, oy, W, H, p)
    this.marks(g, ox, oy, p, right)
    this.players(g, ox, oy, p, right, banks)
    this.effects(g, ox, oy, p, right, view)

    // up to the screen: whole device pixels per native pixel, scrolled by whole device pixels
    const dev = view.scale * p.ratio
    const ctx = p.ctx
    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.imageSmoothingEnabled = false
    const shake = p.shake ? Math.round(Math.sin(p.clock * 71) * p.shake * 8 * dev * 0.3) : 0
    const fx = -Math.round((view.left - ox) * dev) + shake
    const fy = -Math.round((view.top - oy) * dev)
    ctx.drawImage(this.buffer!, 0, 0, W, H, fx, fy, W * dev, H * dev)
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

  private players(g: CanvasRenderingContext2D, ox: number, oy: number, p: PixelInput, right: boolean, banks: Record<Side, SpriteBank>) {
    const pos = p.positions
    const defense: Side = p.offense === 'home' ? 'away' : 'home'
    const m = p.anim ? marks(p.anim) : null
    const playing = p.stage === 'play'
    const t = p.t
    const tick = Math.floor(p.clock * 4)
    const scrimmage = p.kind !== null && !KICKS.has(p.kind)
    const passing = p.kind === 'pass' || p.kind === 'sack' || p.kind === 'scramble'
    const throwAt = m && m.throwAt >= 0 ? m.throwAt : Infinity
    // the ball in a carrier's hands is drawn with him
    const carrier = p.carrier
    let ballInHands = false
    // depth order: the players and both goalposts, the farthest first
    const order = this.order
    order.length = 0
    const n = pos ? 22 : 0
    for (let i = 0; i < n; i++) {
      this.depth[i] = worldV(pos![2 * i], right)
      order.push(i)
    }
    this.depth[22] = FIELD_WIDTH / 2
    this.depth[23] = FIELD_WIDTH / 2 + 0.01
    order.push(22, 23)
    insertionSort(order, this.depth)
    for (const i of order) {
      if (i >= 22) {
        const post = this.posts[i - 22]
        if (!post) continue
        const u = i === 22 ? -10 : 110
        g.drawImage(post, Math.round(sceneX(u)) - ox - POST_W / 2, Math.round(sceneY(FIELD_WIDTH / 2)) - oy - (POST_H - 1))
        continue
      }
      const x = pos![2 * i]
      const y = pos![2 * i + 1]
      const f = p.figures[i]
      const team: Side = i < 11 ? p.offense : defense
      const sx = Math.round(sceneX(worldU(y, right))) - ox
      const sy = Math.round(sceneY(worldV(x, right))) - oy
      // which way he faces on the screen (keeping the last way while he goes straight across)
      const dy = this.seen ? y - this.last[2 * i + 1] : 0
      const moving = p.frameDt > 1e-4 ? Math.abs(dy) / p.frameDt : 0
      const backpedal =
        playing && passing && i >= 11 && t < throwAt && t > 0.2 && f.swing > 0.15 && dy > 0 && moving > 1 && moving < 6.5 && !(f.lie > 0)
      let face = screenFacing(f.heading, right)
      if (backpedal) face = right ? -1 : 1
      else if (p.stage === 'set') face = (i < 11) === right ? 1 : -1
      if (face !== 0 && f.lie <= 0) this.facing[i] = face
      const carrying = playing && i === carrier && t > 0.12 && (p.ball?.[2] ?? 0) < 2.2
      const lieFront = f.lie > 0 && screenFacing(f.lieAngle, right, 0) === this.facing[i]
      const pose: PoseInput = {
        lie: f.lie,
        lieFront,
        dive: f.dive,
        kick: f.kick,
        hands: f.hands,
        kneel: f.kneel,
        swing: f.swing,
        stride: f.stride,
        engaged: playing && f.swing < 0.3 && !carrying && this.engaged(pos!, i),
        carrying,
        stance: p.stage === 'set' && scrimmage && f.swing < 0.1 && (i < 11 ? i >= 1 && i <= 5 : linemen(p.anim?.roles[i])),
        throwing: m && playing ? throwing(m, i, t) : 0,
        catching: m && playing ? catching(m, i, t) : false,
        celebrating: m && p.stage === 'play' ? celebrating(m, pos!, i, t) : false,
        backpedal,
        tick: tick + i,
      }
      let frame = pickFrame(pose)
      if (frame === FRAME.lieFront || frame === FRAME.lieBack) {
        // lying, his head the way he fell
        const head = screenFacing(f.lieAngle, right, 0) || this.facing[i]
        this.facing[i] = head > 0 ? 1 : -1
      }
      const flip = this.facing[i] < 0
      const flat = frame === FRAME.lieFront || frame === FRAME.lieBack || frame === FRAME.dive
      // his shadow, then him
      const sh = flat ? this.shadowWide : this.shadow
      if (sh) g.drawImage(sh, sx - (sh.width >> 1), sy - 1)
      const jersey = p.jerseys[i]
      const skin = skinOf((jersey ?? i + 100) * 7 + (team === 'home' ? 1 : 2) + p.home.key.length * 131)
      const sprite = banks[team].get(frame, skin, flip)
      const lift = frame === FRAME.dive ? 3 : 0
      if (sprite) g.drawImage(sprite, sx - (flip ? CELL_W - 1 - ANCHOR_X : ANCHOR_X), sy - ANCHOR_Y - lift)
      const inHands = carrying && frame !== FRAME.lieBack && frame !== FRAME.lieFront && frame !== FRAME.fall && frame !== FRAME.dive && (frame === FRAME.carryStand || (frame >= FRAME.carry0 && frame <= FRAME.carry3))
      if (inHands) ballInHands = true
      // the man with the ball: a small marker over his head while it's live
      if (i === carrier && playing && t > 0.3 && !flat && frame !== FRAME.fall && p.stage === 'play' && (!m || m.tdAt < 0 || t < m.tdAt)) {
        g.fillStyle = '#15171d'
        g.fillRect(sx - 3, sy - 27, 7, 1)
        g.fillRect(sx - 2, sy - 26, 5, 1)
        g.fillStyle = FIRST_YELLOW
        g.fillRect(sx - 2, sy - 28, 5, 1)
        g.fillRect(sx - 1, sy - 27, 3, 1)
        g.fillRect(sx, sy - 26, 1, 1)
      }
    }
    for (let i = 0; i < n; i++) {
      this.last[2 * i] = pos![2 * i]
      this.last[2 * i + 1] = pos![2 * i + 1]
    }
    this.seen = n > 0
    // the kickoff's tee
    if (p.tee) {
      const tx = Math.round(sceneX(worldU(p.tee[1], right))) - ox
      const ty = Math.round(sceneY(worldV(p.tee[0], right))) - oy
      g.fillStyle = '#ff7a1a'
      g.fillRect(tx - 1, ty - 1, 3, 1)
      g.fillStyle = '#c95500'
      g.fillRect(tx, ty - 2, 1, 1)
    }
    if (p.ball && !ballInHands) this.ball(g, ox, oy, p, right)
  }

  /** Whether player ``i`` is squared up to an opponent (close and slow: a block). */
  private engaged(pos: ArrayLike<number>, i: number): boolean {
    const lo = i < 11 ? 11 : 0
    const x = pos[2 * i]
    const y = pos[2 * i + 1]
    for (let j = lo; j < lo + 11; j++) {
      const dx = pos[2 * j] - x
      const dy = pos[2 * j + 1] - y
      if (dx * dx + dy * dy < 1.4 * 1.4) return true
    }
    return false
  }

  private ball(g: CanvasRenderingContext2D, ox: number, oy: number, p: PixelInput, right: boolean) {
    const [bx, by, bh] = p.ball!
    const u = worldU(by, right)
    const v = worldV(bx, right)
    const sx = Math.round(sceneX(u)) - ox
    const groundY = Math.round(sceneY(v)) - oy
    const sy = Math.round(sceneY(v, Math.max(0, bh))) - oy
    if (this.ballShadow && bh > 0.4) g.drawImage(this.ballShadow, sx - 2, groundY - 1)
    // which way it's turned: a spiral points along its flight (laces rolling round), a kick
    // tumbles end over end, a dead or carried ball lies along the field
    let k = 0
    const mode = flightOf(p)
    if (mode === 'spiral' && p.prevBall) {
      const du = worldU(by, right) - worldU(p.prevBall[1], right)
      const dh = bh - p.prevBall[2]
      const slope = Math.abs(du) > 0.05 ? dh / Math.abs(du) : 0
      if (slope > 0.35) k = du >= 0 ? 2 : 4
      else if (slope < -0.35) k = du >= 0 ? 4 : 2
      else k = Math.floor(p.t * 14) % 2
    } else if (mode === 'tumble') {
      k = [0, 2, 3, 4][Math.floor(p.t * 9) % 4]
    }
    const sprite = this.balls[k]
    if (sprite) g.drawImage(sprite, sx - (sprite.width >> 1), sy - sprite.height - (bh > 0.4 ? 0 : -1))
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
    // the carrier's speed lines, bursting away from a missed tackle
    if (p.burst > 0 && p.carrier >= 0 && p.positions && p.prevBall && p.ball) {
      const i = p.carrier
      const [sx, sy] = at(p.positions[2 * i], p.positions[2 * i + 1])
      const dir = Math.sign(worldU(p.ball[1], right) - worldU(p.prevBall[1], right)) || 1
      g.fillStyle = '#ffffff'
      const len = Math.round(4 + 10 * p.burst)
      for (const [dy, extra] of [[-16, 0], [-11, 3], [-6, 1]] as const) {
        g.fillRect(dir > 0 ? sx - 8 - len - extra : sx + 8 + extra, sy + dy, len, 1)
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
