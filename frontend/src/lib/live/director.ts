import type {
  Anim,
  Drive,
  LiveCallers,
  LiveClientMessage,
  LiveDecision,
  LiveMode,
  LiveReport,
  LiveServerMessage,
  LiveState,
  LiveTeam,
  LivePlayer,
  Play,
  PlanKey,
  Side,
} from '../../api/types'
import { camera, drawBall, drawBurst, drawField, drawPlayers, drawPop, type BallLook, type Camera } from './draw'
import { burstAway, flight, impacts, poses, slowFactor, type AnimEvent, type Impact } from './fx'

// The live game's director (docs/LIVE.md, "Viewer"): it takes the server's messages, queues the
// snaps, and shows them at the viewer's pace, drawing every frame straight to the canvas. React
// only hears about what changes a few times a snap (the score the picture has reached, the log,
// the result card, the call the user owes) through a snapshot, so nothing re-renders per frame.
//
// A snap's life: the huddle (the call sheet if the user owes one), then `next` goes out; its play
// arrives; the set (the formation); the play in real time; the result card (touchdowns and
// turnovers hold 3 s at any speed). Then the next huddle, short when the play's `tempo` says no
// huddle. A `next` is answered once `done` comes (in highlights mode, after the skipped snaps).
// Pause and speed live here.

export type Phase = 'connecting' | 'huddle' | 'waiting' | 'set' | 'play' | 'result' | 'ended'

export interface LogEntry {
  play: Play
  highlight: boolean
  animated: boolean
}

export interface ResultCard {
  text: string
  tone: 'score' | 'turnover' | 'plain'
}

export interface LiveView {
  connection: 'connecting' | 'open' | 'reconnecting' | 'closed'
  error: string | null
  home: LiveTeam | null
  away: LiveTeam | null
  userSide: Side | null
  roster: Record<string, LivePlayer>
  shown: LiveState | null // where the picture has got to
  log: LogEntry[] // the plays shown, oldest first
  drives: Drive[]
  phase: Phase
  card: ResultCard | null
  decision: LiveDecision | null // the call the user owes now
  paused: boolean
  speed: number
  mode: LiveMode
  callers: LiveCallers
  ask: { fourth: boolean; try: boolean }
  report: LiveReport | null // once the game is over and the picture has caught up
  gameId: number | null
  finishing: boolean
  plan: Partial<Record<PlanKey, number>> | null // the user's game plan as it stands (his own games)
}

type Item =
  | { kind: 'play'; play: Play; anim: Anim | null; highlight: boolean; state: LiveState }
  | { kind: 'drive'; drive: Drive }
  | { kind: 'state'; state: LiveState }

export const SPEEDS = [1, 2, 4, 8] as const
const HUDDLE = 2.0
const NO_HUDDLE = 0.6
const SET = 1.0
const RESULT = 1.2
const HOLD = 3.0 // a touchdown or a turnover, at any speed
const SHAKE = 0.35 // a camera shake's length (seconds, wall time)
const POP = 1.1 // a text pop's
const BURST = 0.45 // a hit burst's

/** A big moment on screen: when it fired (wall-clock seconds) and where. */
interface Effect {
  impact: Impact
  at: number
  x: number
  y: number
  size: number // 0.6-1.3: how hard, from the players' speeds
}

declare global {
  interface Window {
    webkit?: { messageHandlers?: Record<string, { postMessage: (message: unknown) => void } | undefined> }
  }
}

function reducedMotion(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

export class LiveDirector {
  private view: LiveView
  private listeners = new Set<() => void>()
  private queue: Item[] = []
  private current: Extract<Item, { kind: 'play' }> | null = null
  private pendingDecision: LiveDecision | null = null
  private answered = false
  private awaiting = false
  private tempo: 'huddle' | 'no_huddle' = 'huddle'
  private endMessage: { report: LiveReport; game_id: number | null } | null = null
  private phaseTime = 0
  private phaseLength = 0
  private canvas: HTMLCanvasElement | null = null
  private frame = 0
  private last = 0
  private camY = 25
  private clock = 0 // wall-clock seconds the picture has run (not while paused)
  private moments: { event: AnimEvent; impact: Impact }[] = []
  private fired = 0 // how many of the snap's moments have gone off
  private effects: Effect[] = []
  private readonly send: (message: LiveClientMessage) => void

  constructor(send: (message: LiveClientMessage) => void) {
    this.send = send
    this.view = {
      connection: 'connecting',
      error: null,
      home: null,
      away: null,
      userSide: null,
      roster: {},
      shown: null,
      log: [],
      drives: [],
      phase: 'connecting',
      card: null,
      decision: null,
      paused: false,
      speed: 1,
      mode: 'full',
      callers: { offense: 'ai', defense: 'ai' },
      ask: { fourth: true, try: true },
      report: null,
      gameId: null,
      finishing: false,
      plan: null,
    }
  }

  // --- The snapshot React reads ------------------------------------------------------------

  subscribe = (listener: () => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  getSnapshot = () => this.view

  private publish(patch: Partial<LiveView>) {
    this.view = { ...this.view, ...patch }
    for (const listener of this.listeners) listener()
  }

  // --- The server ---------------------------------------------------------------------------

  /** The socket is (re)connecting: the server's `init` resumes the game from its state. */
  connection(state: LiveView['connection']) {
    if (state === 'reconnecting' || state === 'closed') this.publish({ connection: state })
  }

  receive(message: LiveServerMessage) {
    switch (message.type) {
      case 'init': {
        const first = this.view.home === null
        this.publish({
          connection: 'open',
          error: null,
          home: message.home,
          away: message.away,
          userSide: message.user_side,
          roster: message.roster,
          callers: message.callers,
          ask: message.ask,
          mode: message.mode,
          plan: message.gameplan ?? null,
          shown: first ? message.state : this.view.shown,
          phase: first ? 'huddle' : this.view.phase,
        })
        if (first) {
          this.camY = message.state.yardline
          this.enterHuddle()
        } else if (this.awaiting && message.state.snap <= (this.view.shown?.snap ?? -1) && this.queue.length === 0 && !this.current) {
          // Reconnected while a `next` was out and nothing came back: ask again.
          this.send({ type: 'next' })
        }
        return
      }
      case 'state': {
        const { type: _, ...state } = message
        void _
        this.queue.push({ kind: 'state', state })
        return
      }
      case 'play': {
        this.queue.push({ kind: 'play', play: message.play, anim: message.anim, highlight: message.highlight, state: message.state })
        if (message.tempo) this.tempo = message.tempo
        return
      }
      case 'done': {
        // The answer to the `next` is complete.
        this.awaiting = false
        return
      }
      case 'drive': {
        const { type: _, ...drive } = message
        void _
        this.queue.push({ kind: 'drive', drive })
        return
      }
      case 'decision': {
        const { type: _, ...decision } = message
        void _
        this.pendingDecision = decision.need.length ? decision : null
        this.answered = false
        if (this.view.phase === 'huddle' && this.queue.length === 0) this.publish({ decision: this.pendingDecision })
        return
      }
      case 'gameplan': {
        const { type: _, ...plan } = message
        void _
        this.publish({ plan })
        return
      }
      case 'end':
        this.endMessage = { report: message.report, game_id: message.game_id }
        return
      case 'error':
        this.publish({ error: message.message })
        return
    }
  }

  // --- The viewer's controls ----------------------------------------------------------------

  setPaused(paused: boolean) {
    this.publish({ paused })
  }

  setSpeed(speed: number) {
    this.publish({ speed })
  }

  setMode(mode: LiveMode) {
    this.send({ type: 'mode', mode })
    this.publish({ mode })
  }

  setCallers(callers: LiveCallers) {
    this.send({ type: 'caller', ...callers })
    this.publish({ callers })
  }

  setAsk(ask: { fourth: boolean; try: boolean }) {
    this.send({ type: 'ask', ...ask })
    this.publish({ ask })
  }

  /** The user's calls for the coming snap (none: the AI's suggestion stands). */
  answer(calls: LiveClientMessage[]) {
    for (const call of calls) this.send(call)
    this.answered = true
    this.publish({ decision: null })
  }

  /** A game-plan slider for the rest of the game (from the next snap). */
  setPlan(key: PlanKey, value: number) {
    this.send({ type: 'gameplan', [key]: value })
    this.publish({ plan: { ...(this.view.plan ?? {}), [key]: value } })
  }

  timeout() {
    const side = this.view.userSide
    if (!side) return
    this.send({ type: 'timeout', side })
  }

  /** Play the rest at once: the picture stops, and the final report shows when it comes. */
  finish() {
    this.send({ type: 'finish' })
    this.queue = []
    this.current = null
    this.awaiting = false
    this.pendingDecision = null
    this.publish({ finishing: true, decision: null, card: null })
  }

  // --- The picture ----------------------------------------------------------------------------

  attach(canvas: HTMLCanvasElement) {
    this.canvas = canvas
    if (!this.frame) {
      this.last = performance.now()
      this.frame = requestAnimationFrame(this.tick)
    }
  }

  detach() {
    this.canvas = null
    if (this.frame) cancelAnimationFrame(this.frame)
    this.frame = 0
  }

  private tick = (now: number) => {
    const dt = Math.min(0.25, (now - this.last) / 1000) // a background tab doesn't jump ahead
    this.last = now
    if (!this.view.paused) {
      this.clock += dt
      this.advance(dt)
    }
    this.draw()
    this.frame = requestAnimationFrame(this.tick)
  }

  private enterHuddle() {
    this.current = null
    this.phaseTime = 0
    this.phaseLength = this.tempo === 'no_huddle' ? NO_HUDDLE : HUDDLE
    this.publish({ phase: 'huddle', card: null, decision: this.answered ? null : this.pendingDecision })
  }

  private advance(dt: number) {
    const speed = this.view.speed
    const phase = this.view.phase
    if (phase === 'connecting' || phase === 'ended') return
    if (this.view.finishing) {
      if (this.endMessage) this.end()
      return
    }
    if (phase === 'huddle' || phase === 'waiting') {
      if (this.queue.length) return this.startNext()
      if (this.endMessage) return this.end()
      if (phase === 'waiting') {
        if (!this.awaiting) this.enterHuddle() // `done`: nothing more is coming for this `next`
        return
      }
      if (this.awaiting) return this.enter('waiting', 0)
      this.phaseTime += dt * speed
      const owed = this.pendingDecision !== null && !this.answered
      if (owed) {
        if (this.view.decision !== this.pendingDecision) this.publish({ decision: this.pendingDecision })
        return
      }
      if (this.phaseTime >= this.phaseLength && this.view.connection === 'open') {
        this.pendingDecision = null
        this.answered = false
        this.awaiting = true
        this.send({ type: 'next' })
        this.publish({ phase: 'waiting', decision: null })
      }
      return
    }
    // A snap on screen: the result card holds 3 s for a touchdown or a turnover, whatever the speed.
    const hold = phase === 'result' && this.view.card?.tone !== 'plain'
    // a big moment plays in slow motion for a beat (not for those who'd rather less motion)
    const slow = phase === 'play' && !reducedMotion() ? slowFactor(this.moments, this.phaseTime) : 1
    this.phaseTime += hold ? dt : dt * speed * slow
    if (phase === 'play') this.fire()
    if (this.phaseTime < this.phaseLength) return
    if (phase === 'set') return this.startPlay()
    if (phase === 'play') return this.showResult()
    this.enterHuddle()
  }

  private startPlay() {
    const anim = this.current?.anim ?? null
    this.moments = anim ? impacts(anim) : []
    this.fired = 0
    this.enter('play', playLength(anim))
  }

  /** The moments the play has reached go off: the burst, shake and pop (and a tap on the phone). */
  private fire() {
    const anim = this.current?.anim
    if (!anim) return
    while (this.fired < this.moments.length && this.moments[this.fired].event.t <= this.phaseTime) {
      const { event, impact } = this.moments[this.fired++]
      const pose = interpolate(anim, event.t)
      const who = event.who ?? -1
      const x = who >= 0 ? pose.positions[2 * who] : pose.ball[0]
      const y = who >= 0 ? pose.positions[2 * who + 1] : pose.ball[1]
      this.effects.push({ impact, at: this.clock, x, y, size: hitSize(anim, event) })
      if (impact.haptic) window.webkit?.messageHandlers?.haptic?.postMessage(impact.haptic)
    }
  }

  private enter(phase: Phase, length: number) {
    this.phaseTime = 0
    this.phaseLength = length
    this.publish({ phase })
  }

  /** The next queued item: drives and states show at once, a skipped snap goes into the log, an
   * animated one starts its set. */
  private startNext() {
    while (this.queue.length) {
      const item = this.queue.shift()!
      if (item.kind === 'drive') {
        this.publish({ drives: [...this.view.drives, item.drive] })
        continue
      }
      if (item.kind === 'state') {
        this.publish({ shown: item.state })
        continue
      }
      if (!item.anim) {
        this.publish({ log: [...this.view.log, { play: item.play, highlight: item.highlight, animated: false }], shown: item.state })
        continue
      }
      this.current = item
      this.camY = item.anim.pre[1] ?? item.play.yardline
      this.enter('set', SET)
      return
    }
    // Skipped snaps only: the rest of this `next` is still on its way.
    if (this.awaiting) this.enter('waiting', 0)
    else this.enterHuddle()
  }

  private showResult() {
    const item = this.current
    if (!item) return this.enterHuddle()
    const tags = item.play.tags
    const tone: ResultCard['tone'] = tags.includes('td') || tags.includes('safety') ? 'score' : tags.includes('turnover') ? 'turnover' : 'plain'
    this.phaseTime = 0
    this.phaseLength = tone === 'plain' ? RESULT : HOLD
    this.publish({
      phase: 'result',
      card: { text: item.play.text, tone },
      shown: item.state,
      log: [...this.view.log, { play: item.play, highlight: item.highlight, animated: true }],
    })
  }

  private end() {
    const ended = this.endMessage!
    this.queue = []
    this.current = null
    this.publish({ phase: 'ended', report: ended.report, gameId: ended.game_id, decision: null, card: null, finishing: false })
  }

  private draw() {
    const canvas = this.canvas
    const home = this.view.home
    const away = this.view.away
    if (!canvas || !home || !away) return
    const width = canvas.clientWidth
    const height = canvas.clientHeight
    if (!width || !height) return
    const ratio = Math.min(window.devicePixelRatio || 1, 2)
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio)
      canvas.height = Math.round(height * ratio)
    }
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0)

    const item = this.current
    const offenseSide: Side = item ? item.play.offense : (this.view.shown?.offense ?? 'home')
    const offense = offenseSide === 'home' ? home : away
    const defense = offenseSide === 'home' ? away : home
    const shown = this.view.shown
    let los: number | null = null
    let firstDown: number | null = null
    let ball: [number, number, number] | null = null
    let positions: ArrayLike<number> | null = null
    let carrier = -1
    let t = 0
    let prev: Pose | null = null
    if (item?.anim) {
      los = item.play.yardline
      if (item.play.distance !== null && item.play.down !== null) firstDown = item.play.yardline + item.play.distance
      const phase = this.view.phase
      t = phase === 'set' ? 0 : phase === 'play' ? this.phaseTime : playLength(item.anim)
      if (phase !== 'set' && t > 0.05) prev = interpolate(item.anim, t - 0.1, prevScratch)
      const pose = phase === 'set' ? setPose(item.anim) : interpolate(item.anim, t)
      positions = pose.positions
      ball = pose.ball
      carrier = pose.carrier
    } else if (shown) {
      los = shown.yardline
      if (shown.down !== null && shown.distance !== null) firstDown = shown.yardline + shown.distance
      ball = [26.65, shown.yardline, 0]
    }
    // The camera follows the ball, easing so it never jerks.
    if (ball) this.camY += (ball[1] - this.camY) * 0.12
    const still = reducedMotion()
    this.effects = this.effects.filter((e) => this.clock - e.at < POP)
    let shake = 0
    if (!still) {
      for (const e of this.effects) {
        const age = this.clock - e.at
        if (age < SHAKE) shake = Math.max(shake, e.impact.shake * e.size * (1 - age / SHAKE))
      }
    }
    const cam: Camera = camera(width, height, this.camY + (shake ? Math.sin(this.clock * 71) * shake : 0))
    if (shake) ctx.translate(Math.cos(this.clock * 53) * shake * cam.scale * 0.6, 0)
    drawField(ctx, cam, {
      offense: [offense.color_primary, offense.color_secondary],
      defense: [defense.color_primary, defense.color_secondary],
      offenseAbbr: offense.abbr,
      defenseAbbr: defense.abbr,
      los,
      firstDown,
    })
    if (positions && item?.anim) {
      const jerseys = item.anim.ids.map((id) => this.view.roster[String(id)]?.jersey ?? null)
      const extras = { poses: poses(item.anim, t), burst: still ? 0 : burstAway(item.anim, t), prev: prev?.positions ?? null }
      drawPlayers(ctx, cam, positions, { offense: [offense.color_primary, offense.color_secondary], defense: [defense.color_primary, defense.color_secondary], jerseys }, carrier, extras)
    }
    if (ball) drawBall(ctx, cam, ball[0], ball[1], ball[2], ballLook(item?.anim ?? null, t, ball, prev, cam))
    for (const e of this.effects) {
      const team = e.impact.side === 'offense' ? offense : defense
      const age = this.clock - e.at
      if (e.impact.burst && age < BURST) drawBurst(ctx, cam, e.x, e.y, still ? 0.5 : age / BURST, team.color_primary)
    }
    const pop = this.effects[this.effects.length - 1]
    if (pop) {
      const team = pop.impact.side === 'offense' ? offense : defense
      drawPop(ctx, cam, pop.impact.text, team.color_primary, team.color_secondary, (this.clock - pop.at) / POP, still)
    }
  }

  destroy() {
    this.detach()
    this.listeners.clear()
  }
}

/** How long a snap runs: its last frame's time. */
function playLength(anim: Anim | null): number {
  if (!anim || anim.frames.length === 0) return 0.5
  return anim.frames[anim.frames.length - 1][0]
}

interface Pose {
  positions: ArrayLike<number>
  ball: [number, number, number]
  carrier: number
}

/** The formation at the snap, the ball on the line in the center's hands. */
function setPose(anim: Anim): Pose {
  const first = anim.frames[0]
  return { positions: anim.pre, ball: first ? [first[1], first[2], first[3]] : [anim.pre[0], anim.pre[1], 0], carrier: first ? first[4] : -1 }
}

const scratch = new Float64Array(44)
const prevScratch = new Float64Array(44)

/** How the ball looks at ``t``: pointing the way it's going on the screen, spinning if thrown,
 * tumbling if kicked. */
function ballLook(anim: Anim | null, t: number, ball: [number, number, number], prev: Pose | null, cam: Camera): BallLook {
  if (!anim) return { mode: 'carried', heading: null, spin: 0 }
  const mode = flight(anim, t)
  let heading: number | null = null
  if (prev) {
    const dy = ball[1] - prev.ball[1]
    const dx = ball[0] - prev.ball[0]
    if (Math.hypot(dx, dy) > 0.05) heading = cam.vertical ? Math.atan2(-dy, dx) : Math.atan2(dx, dy)
  }
  return { mode, heading, spin: t * (mode === 'spiral' ? 26 : 10) }
}

/** How hard a moment hits (0.6-1.3): the closing speed of the two players, or the carrier's speed. */
function hitSize(anim: Anim, event: AnimEvent): number {
  const a = interpolate(anim, event.t - 0.1, prevScratch)
  const before = Array.from(a.positions)
  const b = interpolate(anim, event.t)
  const c = b.carrier >= 0 ? b.carrier : a.carrier
  const who = event.who ?? -1
  const vel = (i: number) => [(b.positions[2 * i] - before[2 * i]) * 10, (b.positions[2 * i + 1] - before[2 * i + 1]) * 10]
  let v = 6
  if (c >= 0 && who >= 0 && who !== c) {
    const [ax, ay] = vel(c)
    const [bx, by] = vel(who)
    v = Math.hypot(ax - bx, ay - by)
  } else if (c >= 0) {
    const [ax, ay] = vel(c)
    v = Math.hypot(ax, ay)
  }
  return Math.min(1.3, Math.max(0.6, v / 9))
}

/** The picture at ``t`` seconds into the snap: the 10 Hz frames joined smoothly (eased between
 * neighbours), the ball's height too. */
function interpolate(anim: Anim, t: number, out: Float64Array = scratch): Pose {
  const frames = anim.frames
  if (frames.length === 0) return setPose(anim)
  if (t <= frames[0][0]) return { positions: frames[0].slice(5), ball: [frames[0][1], frames[0][2], frames[0][3]], carrier: frames[0][4] }
  let i = 0
  while (i < frames.length - 2 && frames[i + 1][0] < t) i++
  const a = frames[i]
  const b = frames[Math.min(i + 1, frames.length - 1)]
  const span = b[0] - a[0]
  const k = span > 0 ? Math.min(1, Math.max(0, (t - a[0]) / span)) : 1
  for (let j = 0; j < 44; j++) out[j] = a[5 + j] + (b[5 + j] - a[5 + j]) * k
  return {
    positions: out,
    ball: [a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k, a[3] + (b[3] - a[3]) * k],
    carrier: k < 0.5 ? a[4] : b[4],
  }
}
