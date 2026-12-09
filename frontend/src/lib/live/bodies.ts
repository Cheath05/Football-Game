import type { Anim, KickFlight } from '../../api/types'

// How each player's figure looks this frame (docs/LIVE.md, "Players"): which way he faces, his
// stride, and whether he's on the ground. Presentation only, from the picture itself: the way he's
// moving (else toward the other team), squared up to the man he's blocking, and down when the
// choreography says so (`anim.down`: a tackled carrier, a sacked quarterback, a tackler going down
// with him, a man who missed), lying the way he was hit (`dir` on the hit). After the whistle the
// men on the ground get up. Short-yardage tackles pile bodies up around the ball.

const HITS = new Set(['tackle', 'broken_tackle', 'sack', 'big_hit', 'qb_hit'])
const TURN = 0.35 // how far a figure turns toward where it's facing each frame (0-1)
const ENGAGED = 1.4 // yards: an opponent this close, and slow, is the man he's squared up to
const GET_UP = 0.5 // seconds to get up
const LIE_AFTER = 0.45 // seconds after the whistle before they start getting up

export interface Figure {
  heading: number // field angle (radians, atan2 of field dy, dx) he faces
  stride: number // the stride's phase (radians)
  swing: number // how much the arms and legs move (0: standing, 1: running)
  lie: number // 0 standing … 1 flat on the ground
  lieAngle: number // field angle his body lies along (head end)
  dive: boolean // a tackler stretched out toward the carrier
  kick: number // the kicking leg: -1 drawn back, 0 none, 1 swung through (a kicker or punter)
  hands: number // 0-1: arms out in front (a punter with the ball, a holder)
  kneel: boolean // a holder down on one knee
}

/** A down interval: [who, from, to] in snap seconds, and the way he falls. */
interface Down {
  who: number
  from: number
  to: number
  angle: number | null
}

export class Bodies {
  readonly figures: Figure[] = Array.from({ length: 22 }, (_, i) => ({ heading: i < 11 ? Math.PI / 2 : -Math.PI / 2, stride: 0, swing: 0, lie: 0, lieAngle: 0, dive: false, kick: 0, hands: 0, kneel: false }))
  private last = new Float64Array(44)
  private seen = false
  private downs: Down[] = []
  private dives: { who: number; from: number; to: number; at: number }[] = []
  private kick: { flight: KickFlight; kicker: number; holder: number } | null = null

  /** A new snap on screen: its intervals on the ground (from `anim.down`, else from the big moments),
   * and a pile around the ball on a short tackle. */
  snap(anim: Anim | null, shortYardage: boolean) {
    this.downs = []
    this.dives = []
    this.kick = null
    if (!anim) return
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
      if ((e.kind === 'sack' || e.kind === 'big_hit' || e.kind === 'tackle') && e.who !== undefined && e.who >= 0) {
        this.dives.push({ who: e.who, from: e.t - 0.25, to: e.t + 0.15, at: e.on ?? -1 })
      }
    }
    if (shortYardage) this.pile(anim)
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

  /** Move on to ``positions`` at snap time ``t`` (null between snaps), ``dt`` game seconds after the
   * last frame; ``afterWhistle``: seconds since the play ended (the men on the ground get up);
   * ``set``: lined up for the snap (standing, they face the other team). */
  update(positions: ArrayLike<number>, t: number | null, dt: number, afterWhistle: number | null, still: boolean, set = false) {
    const first = !this.seen
    for (let i = 0; i < 22; i++) {
      const f = this.figures[i]
      const x = positions[2 * i]
      const y = positions[2 * i + 1]
      const dx = first ? 0 : x - this.last[2 * i]
      const dy = first ? 0 : y - this.last[2 * i + 1]
      const moved = Math.hypot(dx, dy)
      const speed = dt > 1e-4 ? moved / dt : 0
      // a jump (a new snap, a new huddle) isn't a run
      const running = speed > 1.2 && moved < 3
      let face: number | null = running ? Math.atan2(dy, dx) : null
      if (face === null) {
        const foe = nearest(positions, i)
        if (set) face = i < 11 ? Math.PI / 2 : -Math.PI / 2
        else if (foe.d < ENGAGED) face = Math.atan2(positions[2 * foe.j + 1] - y, positions[2 * foe.j] - x)
      }
      if (face !== null) f.heading = still ? face : turnToward(f.heading, face, TURN)
      f.swing = still || !running ? Math.max(0, f.swing - 0.15) : Math.min(1, speed / 6)
      if (!still) f.stride = (f.stride + moved * 2.4) % (Math.PI * 2)
      // a kicker's leg, a punter's or holder's hands
      f.kick = 0
      f.hands = 0
      f.kneel = false
      if (t !== null && this.kick) this.kickPose(i, f, t)
      // on the ground
      f.lie = 0
      f.dive = false
      if (t !== null) {
        for (const d of this.downs) {
          if (d.who !== i) continue
          let k = 0
          if (t >= d.from && t <= d.to) k = Math.min(1, (t - d.from) / 0.18)
          if (afterWhistle !== null && d.to >= t - 0.05) {
            // the play's over and he's still down: he gets up (straight away, with less motion)
            k = still ? 0 : 1 - Math.min(1, Math.max(0, (afterWhistle - LIE_AFTER) / GET_UP))
          } else if (t > d.to && t < d.to + GET_UP && !still) k = 1 - (t - d.to) / GET_UP
          if (k > f.lie) {
            f.lie = k
            f.lieAngle = d.angle ?? f.heading
          }
        }
        if (f.lie === 0 && afterWhistle === null && !still) {
          for (const d of this.dives) {
            if (d.who === i && t >= d.from && t <= d.to) {
              f.dive = true
              if (d.at >= 0) f.lieAngle = Math.atan2(positions[2 * d.at + 1] - y, positions[2 * d.at] - x)
              else f.lieAngle = f.heading
            }
          }
        }
      }
      this.last[2 * i] = x
      this.last[2 * i + 1] = y
    }
    this.seen = true
  }

  /** Facing the other team, as at the snap (the offense up the field). */
  face() {
    for (let i = 0; i < 22; i++) this.figures[i].heading = i < 11 ? Math.PI / 2 : -Math.PI / 2
  }
}

function nearest(positions: ArrayLike<number>, i: number): { j: number; d: number } {
  let best = { j: -1, d: Infinity }
  const lo = i < 11 ? 11 : 0
  for (let j = lo; j < lo + 11; j++) {
    const d = Math.hypot(positions[2 * j] - positions[2 * i], positions[2 * j + 1] - positions[2 * i + 1])
    if (d < best.d) best = { j, d }
  }
  return best
}

/** ``from`` turned part of the way toward ``to`` (the short way round). */
export function turnToward(from: number, to: number, k: number): number {
  let d = to - from
  while (d > Math.PI) d -= Math.PI * 2
  while (d < -Math.PI) d += Math.PI * 2
  return from + d * k
}
