import type { Anim, KickFlight } from '../../api/types'
import { buildOf, celebrating, lineman, lineUp, marks, type Marks } from './rig/acts'
import * as pose from './rig/pose'
import type { Build } from './rig/skeleton'

// The players' bodies this frame (docs/LIVE.md, "Players"): which way each faces, what he's doing,
// and the pose that comes of it. Presentation only, from the picture itself. A man faces his job, not
// just the way he's going: a blocker and his man square up even when one is driven back, a quarterback
// drops with his eyes downfield, a defender gives ground facing the ball. He's down when the
// choreography says so (`anim.down`), lying the way he was hit, and gets up after the whistle.
// Short-yardage tackles pile bodies up around the ball. Both cameras draw what comes out of here.

const HITS = new Set(['tackle', 'broken_tackle', 'sack', 'big_hit', 'qb_hit'])
const TURN = 11 // how quickly a man turns (the share of the way each second, 1 - e^(-TURN·dt))
const ENGAGED = 1.5 // yards: an opponent this close is one he can be locked up with
const RUNS = 2.3 // yd/s: under this he's shuffling on the spot, facing his job, not running somewhere
const BREAKS = 4.4 // yd/s: faster than this away from the man he's blocking, he's left the block
const FAST = 5 // yd/s: faster than this away from the ball he turns and runs
const FALLS = 0.32 // seconds to hit the ground
const GET_UP = 0.6 // seconds to get up
const LIE_AFTER = 0.35 // seconds after the whistle before they start getting up
const MIX = 0.16 // seconds from one act into the next
export const SIZE = 1.4 // the players are drawn this many times life size, to read on a phone

export type Act = 'stand' | 'ready' | 'set' | 'run' | 'carry' | 'hold' | 'throw' | 'give' | 'catch' | 'block' | 'dive' | 'fall' | 'rise' | 'kick' | 'hands' | 'kneel' | 'cheer'

export interface Figure {
  heading: number // field angle (radians, atan2 of field dy, dx) he faces
  stride: number // the stride's phase (radians)
  speed: number // yards a second
  swing: number // 0 standing … 1 running
  lie: number // 0 standing … 1 flat on the ground
  lieAngle: number // field angle his body lies along (head end)
  dive: boolean // a tackler stretched out toward the carrier
  kick: number // the kicking leg: -1 drawn back, 0 none, 1 swung through (a kicker or punter)
  hands: number // 0-1: arms out in front (a punter with the ball, a holder)
  kneel: boolean // a holder down on one knee
  act: Act
  foe: number // the man he's locked up with, or -1
  pose: pose.Pose
  yaw: number // the field angle to draw him at (his heading, or the way he's lying)
  ball: '' | 'tuck' | 'hands' | 'right' // the ball, if it's in his hands
  build: Build
}

/** A down interval: [who, from, to] in snap seconds, and the way he falls. */
interface Down {
  who: number
  from: number
  to: number
  angle: number | null
}

/** What the picture has, besides where everyone is. */
export interface Scene {
  t: number | null // snap seconds (null between snaps)
  dt: number // game seconds since the last frame
  after: number | null // seconds since the play ended (the men on the ground get up)
  still: boolean // less motion
  stage: 'between' | 'set' | 'play'
  ball: ArrayLike<number> | null // x, y, height
  carrier: number
}

interface Track {
  vx: number
  vy: number
  af: number // speeding up, eased (yd/s²)
  as: number // turning
  beat: number
  from: pose.Pose
  mix: number // seconds into the change of act
  stiff: number
  look: number
}

const UP = Math.PI / 2

export class Bodies {
  readonly figures: Figure[] = Array.from({ length: 22 }, (_, i) => ({
    heading: i < 11 ? UP : -UP, stride: (i * 1.7) % (Math.PI * 2), speed: 0, swing: 0, lie: 0, lieAngle: 0, dive: false, kick: 0, hands: 0, kneel: false,
    act: 'stand' as Act, foe: -1, pose: new Float64Array(pose.POSE_SIZE), yaw: i < 11 ? UP : -UP, ball: '' as const, build: { wide: 1, tall: 1 },
  }))
  private tracks: Track[] = Array.from({ length: 22 }, (_, i) => ({ vx: 0, vy: 0, af: 0, as: 0, beat: i * 0.37, from: new Float64Array(pose.POSE_SIZE), mix: MIX, stiff: 0, look: 0 }))
  private last = new Float64Array(44)
  private seen = false
  private anim: Anim | null = null
  private m: Marks | null = null
  private downs: Down[] = []
  private dives: { who: number; from: number; to: number; at: number }[] = []
  private kick: { flight: KickFlight; kicker: number; holder: number } | null = null

  /** A new snap on screen: what each man does in it, its intervals on the ground (from `anim.down`,
   * else from the big moments), and a pile around the ball on a short tackle. */
  snap(anim: Anim | null, shortYardage: boolean) {
    this.anim = anim
    this.m = anim ? marks(anim) : null
    this.downs = []
    this.dives = []
    this.kick = null
    if (!anim) return
    for (let i = 0; i < 22; i++) this.figures[i].build = buildOf(anim.roles[i])
    if (anim.kick) {
      const foot = anim.events.find((e) => e.kind === 'kick' || e.kind === 'punt')
      const hold = anim.events.find((e) => e.kind === 'hold')
      this.kick = { flight: anim.kick, kicker: foot?.who ?? 0, holder: hold?.who ?? -1 }
    }
    const hits = anim.events.filter((e) => HITS.has(e.kind))
    const fall = (who: number, t: number): number | null => {
      // the way the hit drove him: the hitter's heading (for the hitter too: he falls on through)
      const hit = hits.find((e) => (e.on === who || e.who === who) && Math.abs(e.t - t) < 0.8 && e.dir)
      return hit?.dir ? Math.atan2(hit.dir[1], hit.dir[0]) : null
    }
    if (anim.down?.length) {
      for (const [who, from, to] of anim.down) this.downs.push({ who, from, to, angle: fall(who, from) })
    } else {
      // older pictures: the big moments only
      for (const e of anim.events) {
        if (e.who === undefined || e.who < 0) continue
        if (e.kind === 'broken_tackle') this.downs.push({ who: e.who, from: e.t, to: e.t + 1.4, angle: null })
      }
    }
    for (const e of anim.events) {
      if ((e.kind === 'sack' || e.kind === 'big_hit' || e.kind === 'tackle' || e.kind === 'broken_tackle') && e.who !== undefined && e.who >= 0) {
        this.dives.push({ who: e.who, from: e.t - 0.28, to: e.t + 0.15, at: e.on ?? -1 })
      }
    }
    if (shortYardage) this.pile(anim)
  }

  /** Who's still on the ground at the end of the picture, and how long after it he's back on his feet. */
  stillDown(end: number): Map<number, number> {
    const out = new Map<number, number>()
    for (const d of this.downs) if (d.to >= end - 0.05) out.set(d.who, LIE_AFTER + (d.who % 4) * 0.12 + GET_UP)
    return out
  }

  /** The ball changed hands: the two teams' halves of the picture swap, and the field turns round. */
  flip() {
    for (let i = 0; i < 11; i++) {
      const j = i + 11
      ;[this.figures[i], this.figures[j]] = [this.figures[j], this.figures[i]]
      ;[this.tracks[i], this.tracks[j]] = [this.tracks[j], this.tracks[i]]
      for (const k of [0, 1]) {
        const a = this.last[2 * i + k]
        this.last[2 * i + k] = this.last[2 * j + k]
        this.last[2 * j + k] = a
      }
    }
    for (let i = 0; i < 22; i++) {
      this.last[2 * i] = 53.3 - this.last[2 * i]
      this.last[2 * i + 1] = 100 - this.last[2 * i + 1]
      const f = this.figures[i]
      f.heading += Math.PI
      f.yaw += Math.PI
      f.lieAngle += Math.PI
      this.tracks[i].vx *= -1
      this.tracks[i].vy *= -1
    }
  }

  /** The kicker: his leg drawn back as he plants, swung through the ball, then following through;
   * he faces the way the ball goes. The punter: hands out from the catch to the drop. The holder:
   * on one knee from the catch, his hands on the ball until it's kicked. */
  private kickPose(i: number, f: Figure, t: number) {
    const { flight: k, kicker, holder } = this.kick!
    if (i === kicker) {
      const back = k.plant - 0.3
      if (t >= back && t < k.plant) f.kick = -(t - back) / 0.3
      else if (t >= k.plant && t < k.contact + 0.1) f.kick = -1 + (2 * (t - k.plant)) / (k.contact + 0.1 - k.plant)
      else if (t >= k.contact + 0.1 && t < k.contact + 0.5) f.kick = 1 - (t - k.contact - 0.1) / 0.4
      if (t >= back && t < k.contact + 0.4) f.heading = Math.atan2(k.to[1] - k.from[1], k.to[0] - k.from[0])
      if (k.kind === 'punt' && k.caught !== undefined) {
        const drop = k.drop ?? k.contact
        if (t >= k.caught - 0.25 && t < drop + 0.1) f.hands = 1
      }
    } else if (i === holder && k.caught !== undefined) {
      if (t >= k.caught - 0.15 && t < k.contact + 0.8) f.kneel = true
      if (t >= k.caught - 0.25 && t < k.contact + 0.05) f.hands = 1
    }
  }

  /** A short tackle: the men nearest the ball at the end go down in a heap around it. */
  private pile(anim: Anim) {
    const last = anim.frames[anim.frames.length - 1]
    if (!last) return
    const end = last[0]
    const tackle = anim.events.find((e) => e.kind === 'tackle' || e.kind === 'sack')
    if (!tackle) return
    const bx = last[1]
    const by = last[2]
    const near: [number, number][] = []
    for (let i = 0; i < 22; i++) {
      const d = Math.hypot(last[5 + 2 * i] - bx, last[6 + 2 * i] - by)
      if (d < 2.6 && !this.downs.some((x) => x.who === i && x.to >= end - 0.05)) near.push([d, i])
    }
    near.sort((a, b) => a[0] - b[0])
    near.slice(0, 5).forEach(([, i], k) => {
      const angle = Math.atan2(by - last[6 + 2 * i], bx - last[5 + 2 * i]) // falling in on the ball
      this.downs.push({ who: i, from: Math.min(end, tackle.t + 0.12 * (k + 1)), to: end, angle })
    })
  }

  /** The man ``i`` is locked up with at ``t``: who the picture says he's blocking (or is blocked by),
   * else (older pictures) an opponent he's up against. */
  private partner(i: number, positions: ArrayLike<number>, t: number, carrier: number): number {
    if (i === carrier) return -1
    const blocks = this.anim?.blocks
    if (blocks) {
      for (const [o, d, from, to] of blocks) {
        if ((o === i || d === i) && t >= from - 0.05 && t <= to + 0.05) {
          const j = o === i ? d : o
          if (j !== carrier && gap(positions, i, j) < 2.7) return j
        }
      }
      return -1
    }
    const roles = this.anim?.roles
    const foe = nearest(positions, i)
    if (foe.j < 0 || foe.j === carrier || foe.d > ENGAGED) return -1
    return lineman(roles?.[i]) || lineman(roles?.[foe.j]) ? foe.j : -1
  }

  /** Which way he should face, or null to stay as he is. */
  private facing(i: number, f: Figure, tr: Track, positions: ArrayLike<number>, s: Scene): number | null {
    const x = positions[2 * i]
    const y = positions[2 * i + 1]
    // (once he's running he stays turned a little below it, so he doesn't twitch)
    const quick = s.stage !== 'play' || s.after !== null ? 1.2 : f.act === 'run' || f.act === 'carry' ? RUNS - 0.6 : RUNS
    const moving = f.speed > quick
    const going = Math.atan2(tr.vy, tr.vx)
    const front = i < 11 ? UP : -UP
    const toward = (px: number, py: number) => (Math.hypot(px - x, py - y) > 0.3 ? Math.atan2(py - y, px - x) : null)
    if (s.stage === 'set') return moving ? going : front
    if (s.stage === 'between' || s.t === null) {
      if (moving) return going
      // in the huddle, they face the middle of it
      const lo = i < 11 ? 0 : 11
      let mx = 0
      let my = 0
      for (let j = lo; j < lo + 11; j++) {
        mx += positions[2 * j] / 11
        my += positions[2 * j + 1] / 11
      }
      return Math.hypot(mx - x, my - y) < 6 ? toward(mx, my) : null
    }
    if (s.after !== null) return moving && s.after > 0.3 ? going : null
    const m = this.m
    const t = s.t
    if (f.foe >= 0) return toward(positions[2 * f.foe], positions[2 * f.foe + 1])
    // the quarterback, till he throws, runs or goes down: eyes downfield, dropping side-on
    if (m && i === 0 && t < m.dropUntil) {
      if (m.throwAt >= 0 && t > m.throwAt - 0.5) return toward(m.aim[0], m.aim[1])
      if (f.speed > 3 && Math.abs(tr.vx) > Math.abs(tr.vy) * 1.3) return turnToward(going, UP, 0.35) // rolling out
      return f.speed > 2 && tr.vy < 0 ? UP - 0.7 : UP
    }
    if (i === s.carrier) return moving ? going : null
    const ball = s.ball ? toward(s.ball[0], s.ball[1]) : null
    const live = m !== null && m.throwAt >= 0 && t < (m.catchAt >= 0 ? m.catchAt : m.throwAt + 0.4)
    const role = this.anim?.roles[i]
    if (moving) {
      // going away from the ball: a defender gives ground facing it, till he has to turn and run; a
      // lineman never turns his back on the rush
      const away = ball !== null && Math.abs(angleBetween(going, ball)) > 1.75
      if (away && lineman(role) && f.speed < FAST) return i < 11 && t < (m?.throwAt ?? 0) ? UP : ball
      if (away && f.speed < FAST && (i >= 11 || !live)) return ball
      return going
    }
    return ball
  }

  /** What he's doing now. */
  private acting(i: number, f: Figure, positions: ArrayLike<number>, s: Scene): Act {
    const t = s.t
    const m = this.m
    if (f.lie > 0) return f.act === 'rise' || f.act === 'fall' ? f.act : 'fall'
    if (s.stage === 'set') return f.speed > 0.8 ? 'stand' : 'set'
    if (s.stage === 'between' || t === null) return 'stand'
    if (m && celebrating(m, positions, i, t)) return 'cheer'
    if (s.after !== null) return 'stand'
    if (f.dive) return 'dive'
    if (f.kneel) return 'kneel'
    if (Math.abs(f.kick) > 0.02) return 'kick'
    if (f.hands > 0) return 'hands'
    if (m) {
      if (i === m.thrower && t >= m.throwAt - 0.42 && t < m.throwAt + 0.4) return 'throw'
      if (i === 0 && m.handoffAt >= 0 && t > m.handoffAt - 0.35 && t < m.handoffAt + 0.12) return 'give'
      for (const r of m.reaches) if (r.who === i && t > r.at - 0.4 && t < r.at + 0.12) return 'catch'
    }
    if (i === s.carrier && t > 0.12) return m && i === 0 && t < m.dropUntil ? 'hold' : 'carry'
    if (f.foe >= 0) return 'block'
    if (f.speed > (f.act === 'run' ? RUNS - 0.6 : RUNS)) return 'run'
    return m && t > m.whistleAt + 0.1 ? 'stand' : 'ready'
  }

  /** Move on to ``positions``. */
  update(positions: ArrayLike<number>, s: Scene) {
    const first = !this.seen
    const { t, dt, still } = s
    const live = s.stage === 'play' && t !== null && s.after === null
    for (let i = 0; i < 22; i++) {
      const f = this.figures[i]
      const tr = this.tracks[i]
      const x = positions[2 * i]
      const y = positions[2 * i + 1]
      const dx = first ? 0 : x - this.last[2 * i]
      const dy = first ? 0 : y - this.last[2 * i + 1]
      const moved = Math.hypot(dx, dy)
      // a jump (a new snap, a new huddle) isn't a run
      const jumped = moved > 3 || (dt > 1e-4 && moved / dt > 25)
      if (dt > 1e-4 || jumped) {
        const vx = jumped || dt <= 1e-4 ? 0 : dx / dt
        const vy = jumped || dt <= 1e-4 ? 0 : dy / dt
        const k = jumped ? 1 : 1 - Math.exp(-14 * dt)
        const nx = tr.vx + (vx - tr.vx) * k
        const ny = tr.vy + (vy - tr.vy) * k
        const speed = Math.hypot(nx, ny)
        // speeding up and turning, eased: he leans into both
        const ax = dt > 1e-4 ? (nx - tr.vx) / dt : 0
        const ay = dt > 1e-4 ? (ny - tr.vy) / dt : 0
        const ease = 1 - Math.exp(-7 * dt)
        const fx = Math.cos(f.heading)
        const fy = Math.sin(f.heading)
        tr.af += ((speed > 0.8 ? ax * fx + ay * fy : 0) - tr.af) * ease
        tr.as += ((speed > 0.8 ? ax * fy - ay * fx : 0) - tr.as) * ease
        tr.vx = nx
        tr.vy = ny
        f.speed = speed
        f.swing = speed > 0.9 ? Math.min(1, speed / 6) : 0
        if (!still && !jumped) {
          f.stride = (f.stride + (moved / pose.cycle(Math.max(1, speed), SIZE)) * pose.TWO_PI) % pose.TWO_PI
          tr.beat += dt
        }
      }
      const had = f.foe >= 0
      f.foe = live ? this.partner(i, positions, t, s.carrier) : -1
      if (f.foe >= 0 && f.speed > (had ? BREAKS : BREAKS - 1)) {
        // off and running, away from his man (chasing the ball, or the two of them downfield): he's
        // left the block, and looks where he's going
        const him = Math.atan2(positions[2 * f.foe + 1] - y, positions[2 * f.foe] - x)
        if (Math.abs(angleBetween(Math.atan2(tr.vy, tr.vx), him)) > 1.2) f.foe = -1
      }
      const face = this.facing(i, f, tr, positions, s)
      if (face !== null) f.heading = still || first ? face : turnToward(f.heading, face, 1 - Math.exp(-TURN * dt))
      // a kicker's leg, a punter's or holder's hands
      f.kick = 0
      f.hands = 0
      f.kneel = false
      if (t !== null && this.kick) this.kickPose(i, f, t)
      // on the ground
      f.lie = 0
      f.dive = false
      let rising = 0
      if (t !== null) {
        for (const d of this.downs) {
          if (d.who !== i) continue
          let k = 0
          let up = 0
          if (t >= d.from && t <= d.to) k = Math.min(1, (t - d.from) / FALLS)
          if (s.after !== null && d.to >= t - 0.05) {
            // the play's over and he's still down: he gets up (straight away, with less motion)
            up = Math.min(1, Math.max(0, (s.after - LIE_AFTER - (i % 4) * 0.12) / GET_UP))
            k = still ? 0 : 1 - up
          } else if (t > d.to && t < d.to + GET_UP * 0.7 && !still) {
            up = (t - d.to) / (GET_UP * 0.7)
            k = 1 - up
          }
          if (k > f.lie) {
            if (f.act !== 'fall' && f.act !== 'rise') f.lieAngle = d.angle ?? f.heading
            f.lie = k
            rising = up
          }
        }
        if (f.lie === 0 && live && !still) {
          for (const d of this.dives) {
            if (d.who === i && t >= d.from && t <= d.to) {
              f.dive = true
              if (d.at >= 0) f.lieAngle = Math.atan2(positions[2 * d.at + 1] - y, positions[2 * d.at] - x)
              else f.lieAngle = f.heading
            }
          }
        }
      }
      const was = f.act
      f.act = f.lie > 0 ? (rising > 0 ? 'rise' : 'fall') : this.acting(i, f, positions, s)
      if (f.act !== was) {
        tr.from.set(f.pose)
        tr.mix = 0
      } else tr.mix += dt
      this.setPose(i, f, tr, positions, s, rising, first || still)
      this.last[2 * i] = x
      this.last[2 * i + 1] = y
    }
    this.seen = true
  }

  private setPose(i: number, f: Figure, tr: Track, positions: ArrayLike<number>, s: Scene, rising: number, cut: boolean) {
    const t = s.t ?? 0
    const m = this.m
    const fx = Math.cos(f.heading)
    const fy = Math.sin(f.heading)
    const v = Math.max(0.01, f.speed)
    const motion: pose.Motion = {
      phase: f.stride,
      speed: s.still ? 0 : f.speed,
      mf: (tr.vx * fx + tr.vy * fy) / v,
      ms: (tr.vx * fy - tr.vy * fx) / v,
      leanF: Math.max(-0.22, Math.min(0.25, tr.af * 0.018)),
      leanS: Math.max(-0.32, Math.min(0.32, tr.as * 0.022)),
      beat: tr.beat,
    }
    const role = this.anim?.roles[i]
    const has = s.stage === 'play' && i === s.carrier && t > 0.12 && (s.ball?.[2] ?? 0) < 2.2
    f.ball = has ? 'tuck' : ''
    f.yaw = f.heading
    let p: pose.Pose
    switch (f.act) {
      case 'fall': {
        const front = Math.cos(f.lieAngle - f.heading) >= 0
        p = pose.falling(f.lie, front, i, has)
        f.yaw = turnToward(f.heading, front ? f.lieAngle : f.lieAngle + Math.PI, Math.min(1, f.lie * 2))
        break
      }
      case 'rise': {
        const front = Math.cos(f.lieAngle - f.heading) >= 0
        f.yaw = front ? f.lieAngle : f.lieAngle + Math.PI
        f.heading = f.yaw
        const flat = pose.falling(1, front, i, has)
        const knees = pose.rising(Math.max(0, (rising - 0.4) / 0.6))
        p = rising < 0.4 ? pose.blend(flat, knees, rising / 0.4) : knees
        break
      }
      case 'dive': {
        const d = this.dives.find((k) => k.who === i && t >= k.from && t <= k.to)
        p = pose.diving(d ? Math.min(1, (t - d.from) / 0.3) : 1)
        f.yaw = f.lieAngle
        f.heading = f.lieAngle
        break
      }
      case 'kneel':
        p = pose.kneeling()
        break
      case 'kick':
        p = pose.kicking(f.kick)
        break
      case 'hands':
        p = pose.offering(motion)
        if (has) f.ball = 'hands'
        break
      case 'throw': {
        const k = (t - m!.throwAt) / (t < m!.throwAt ? 0.42 : 0.4)
        p = pose.throwing(k)
        f.ball = has ? 'right' : ''
        break
      }
      case 'give':
        p = pose.offering(motion)
        if (has) f.ball = 'hands'
        break
      case 'catch': {
        const r = m!.reaches.find((k) => k.who === i)!
        p = pose.catching(motion, (t - r.at + 0.4) / 0.3, r.high)
        if (has) f.ball = 'hands'
        break
      }
      case 'cheer':
        p = pose.celebrating(motion, i, has)
        break
      case 'hold':
        p = pose.holding(motion)
        if (has) f.ball = 'hands'
        break
      case 'carry': {
        // a stiff arm for a man closing on him from in front
        let want = 0
        const foe = nearest(positions, i)
        if (foe.j >= 0 && foe.d < 2.1 && f.speed > 3) {
          const a = angleBetween(f.heading, Math.atan2(positions[2 * foe.j + 1] - positions[2 * i + 1], positions[2 * foe.j] - positions[2 * i]))
          if (a > -0.4 && a < 1.7) want = 1 // ahead, or on his free side (his left)
        }
        tr.stiff += (want - tr.stiff) * (1 - Math.exp(-12 * s.dt))
        p = f.speed > 0.6 ? pose.running(motion, true, tr.stiff) : pose.blend(pose.ready(motion), pose.running(motion, true), 0.6)
        break
      }
      case 'block':
        p = pose.blocking(motion, 0.6 + 0.4 * Math.sin(tr.beat * 5))
        break
      case 'run':
        p = pose.running(motion)
        break
      case 'set': {
        const how = lineUp(role)
        p = how === 'one' || how === 'two' ? pose.stance(motion, how === 'two') : how === 'ready' ? pose.ready({ ...motion, speed: 0 }) : pose.crouch(motion, how)
        break
      }
      case 'ready':
        p = pose.ready(motion)
        break
      default:
        p = f.speed > 2.6 ? pose.running(motion, has) : pose.relaxed(motion, i)
    }
    // his eyes: on the ball, as far as his neck turns
    let look = 0
    if (s.ball && s.stage === 'play' && f.act !== 'fall' && f.act !== 'rise' && i !== s.carrier && f.foe < 0) {
      const d = Math.hypot(s.ball[0] - positions[2 * i], s.ball[1] - positions[2 * i + 1])
      if (d > 0.5) look = Math.max(-1.15, Math.min(1.15, -angleBetween(f.heading, Math.atan2(s.ball[1] - positions[2 * i + 1], s.ball[0] - positions[2 * i]))))
    }
    tr.look += (look - tr.look) * (cut ? 1 : 1 - Math.exp(-9 * s.dt))
    p[pose.P.look] += tr.look
    if (cut || tr.mix >= MIX) f.pose.set(p)
    else pose.blend(tr.from, p, tr.mix / MIX, f.pose)
  }
}

function gap(positions: ArrayLike<number>, i: number, j: number): number {
  return Math.hypot(positions[2 * j] - positions[2 * i], positions[2 * j + 1] - positions[2 * i + 1])
}

function nearest(positions: ArrayLike<number>, i: number): { j: number; d: number } {
  let best = { j: -1, d: Infinity }
  const lo = i < 11 ? 11 : 0
  for (let j = lo; j < lo + 11; j++) {
    const d = gap(positions, i, j)
    if (d < best.d) best = { j, d }
  }
  return best
}

/** The turn from ``a`` to ``b`` (radians, -π to π; positive to the left). */
export function angleBetween(a: number, b: number): number {
  let d = b - a
  while (d > Math.PI) d -= Math.PI * 2
  while (d < -Math.PI) d += Math.PI * 2
  return d
}

/** ``from`` turned part of the way toward ``to`` (the short way round). */
export function turnToward(from: number, to: number, k: number): number {
  return from + angleBetween(from, to) * k
}
