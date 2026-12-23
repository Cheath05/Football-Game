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
import { Bodies } from './bodies'
import { camera, FIELD_WIDTH, drawBall, drawBurst, drawField, drawPlayers, drawPop, drawPuff, drawTee, type BallLook, type Camera } from './draw'
import { type ClockBase, gameAfter, parseClock, playAfter } from './clock'
import { burstAway, flight, impacts, slowFactor, type AnimEvent, type Impact } from './fx'
import { isTwoMinuteWarning } from './bug'
import { breakPlan, Huddles, huddleSpots, moveToward, spotX, toFrame, WalkOff } from './huddle'
import { getPrefs } from './settings'
import { landedBy } from './broadcast'
import { kit, type Kit } from './pixel/palette'
import { PixelView, type PixelEffect } from './pixel/render'
import { marks } from './rig/acts'
import { PlayerSheet, skinFor } from './rig/sprites'
import { crowdBed, playCues, replayCues, type Cue } from './cues'
import { haptic } from './haptics'
import { animLength, clampTime, keepReplay, stepReplay, type Replay } from './replay'
import { sound } from './sound'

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
  nfl: boolean // an NFL game: just watched, and its end goes back to the NFL's pages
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
  clocks: Clocks // what the scorebug's clocks read now
  replay: ReplayView | null // an instant replay on screen (the game waits where it was)
  replays: number[] // the snaps (play.n) that can be replayed, oldest first
}

/** The replay on screen: which snap, where the play head is, how fast, and whether it's running. */
export interface ReplayView {
  n: number
  text: string
  t: number
  length: number
  rate: number
  playing: boolean
}

/** The clocks as the picture has them: the game clock (seconds; null in overtime) and the play
 * clock (null while the ball's live), and whether a timeout has stopped them. */
export interface Clocks {
  game: number | null
  play: number | null
  frozen: boolean
  realtime: boolean // the user's call, in real time
}

type Item =
  | { kind: 'play'; play: Play; anim: Anim | null; highlight: boolean; state: LiveState; used: number | null }
  | { kind: 'drive'; drive: Drive }
  | { kind: 'state'; state: LiveState }

export const SPEEDS = [1, 2, 4, 8] as const
const HUDDLE = 2.0
const NO_HUDDLE = 0.6
const NOTICE = 1.6 // the two-minute warning's card, before the next snap
const SET = 1.0
const RESULT = 1.2
const HOLD = 3.0 // a touchdown or a turnover, at any speed
const SHAKE = 0.35 // a camera shake's length (seconds, wall time)
const POP = 1.1 // a text pop's
const BURST = 0.45 // a hit burst's
const PUFF = 0.55 // a turf puff's
const HITS = new Set(['tackle', 'broken_tackle', 'sack', 'big_hit', 'qb_hit'])

/** A big moment on screen: when it fired (wall-clock seconds) and where. */
interface Effect {
  impact: Impact
  at: number
  x: number
  y: number
  size: number // 0.6-1.3: how hard, from the players' speeds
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
  private camX = FIELD_WIDTH / 2 // across the field (a zoomed-in phone follows the ball)
  private clock = 0 // wall-clock seconds the picture has run (not while paused)
  private moments: { event: AnimEvent; impact: Impact }[] = []
  private fired = 0 // how many of the snap's moments have gone off
  private effects: Effect[] = []
  // The clocks between snaps (docs/LIVE.md, "Clocks"): where they stood when the ball was
  // spotted, the play clock used since, and the user's real-time call.
  private clockBase: ClockBase | null = null
  private used = 0
  private notice: string | null = null // the two-minute warning, until its card has shown
  private usedFrom = 0 // the AI's pacing starts from here (after a real-time call made early)
  private nextUsed: number | null = null // when the AI offense will snap (the server's plan)
  private realtime = false
  private frozen: { game: number | null; play: number | null } | null = null
  private setFrom: { game: number | null; play: number } | null = null
  private respot = false
  // Between snaps (docs/LIVE.md, "Field view"): the huddles, then the break to the formation.
  private huddles = new Huddles()
  private breakFrom: Float64Array | null = null
  private breakSpeed = 0
  private breakOut = new Float64Array(44)
  private held = false // the pre-game sheet is up: no kickoff yet
  private inset = { bottom: 0, right: 0 } // the part of the canvas a panel covers (CSS px)
  // The players' figures (bodies.ts): facing, stride, on the ground; and the turf thrown up by hits.
  private bodies = new Bodies()
  private walk: WalkOff | null = null // after the whistle, back toward the huddle
  private sheet = new PlayerSheet() // the coach's view's players
  private drawn: { anim: Anim | null; t: number } = { anim: null, t: 0 }
  private kits: { key: string; home: Kit; away: Kit } | null = null
  private frameDt = 0 // game seconds since the last frame
  private hits: { t: number; who: number; force: number }[] = []
  private hitsFired = 0
  private puffs: { at: number; x: number; y: number; size: number }[] = []
  // Sound (cues.ts): the snap's cues, played as the picture reaches them.
  private cues: Cue[] = []
  private cuesFired = 0
  // The side view (pixel/render.ts: the default camera), and a cut instead of easing on the next frame.
  private pixel = new PixelView()
  private cut = false
  private wallDt = 0
  private lastOffense: Side | null = null // the overhead frame flips with the ball: its camera cuts
  // Instant replay (replay.ts): the last snaps shown, and the one being replayed. The game waits.
  private kept: Replay[] = []
  private replaying: { item: Replay; t: number; rate: number; playing: boolean; moments: { event: AnimEvent; impact: Impact }[]; fired: number; cues: Cue[]; cuesFired: number; published: number } | null = null
  private replayBodies = new Bodies()
  private readonly send: (message: LiveClientMessage) => void

  constructor(send: (message: LiveClientMessage) => void) {
    this.send = send
    this.view = {
      connection: 'connecting',
      error: null,
      home: null,
      away: null,
      userSide: null,
      nfl: false,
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
      clocks: { game: null, play: null, frozen: false, realtime: false },
      replay: null,
      replays: [],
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
          nfl: message.league === 'nfl',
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
          this.spot(message.state)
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
        this.queue.push({ kind: 'play', play: message.play, anim: message.anim, highlight: message.highlight, state: message.state, used: message.used ?? null })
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

  /** Hold the kickoff (the pre-game sheet is up), or let the game start. */
  setHeld(held: boolean) {
    this.held = held
  }

  /** The part of the field a panel covers (Field view's call panel): the camera keeps the ball in
   * the rest. */
  setInset(inset: { bottom: number; right: number }) {
    this.inset = { bottom: Math.max(0, inset.bottom), right: Math.max(0, inset.right) }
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
    const offense = this.realtime && !!this.pendingDecision?.need.includes('offense')
    let sent = false
    for (const call of calls) {
      if (offense && call.type === 'call') {
        this.send({ ...call, elapsed: round1(this.used) })
        sent = true
      } else this.send(call)
    }
    // the OC's call, snapped when the user let it go
    if (offense && !sent) this.send({ type: 'call', elapsed: round1(this.used) })
    // called before the offense could line up: the rest of the runoff plays out at viewer speed
    if (offense && this.pendingDecision?.play_clock) this.nextUsed = Math.max(this.used, this.pendingDecision.play_clock.min_used)
    this.answered = true
    this.usedFrom = this.used
    this.realtime = false
    this.publish({ decision: null })
  }

  /** A game-plan slider for the rest of the game (from the next snap). */
  setPlan(key: PlanKey, value: number) {
    this.send({ type: 'gameplan', [key]: value })
    this.publish({ plan: { ...(this.view.plan ?? {}), [key]: value } })
  }

  /** The user's timeout: called where the play clock stands, it stops both clocks there. */
  timeout() {
    const side = this.view.userSide
    if (!side) return
    const between = this.view.phase === 'huddle' || this.view.phase === 'waiting'
    const running = between && !this.frozen && this.clockBase !== null && this.clockBase.mode !== 'stopped'
    this.send(running ? { type: 'timeout', side, elapsed: round1(this.used) } : { type: 'timeout', side })
    if (between && this.clockBase) {
      this.frozen = { game: gameAfter(this.clockBase, this.used), play: playAfter(this.clockBase, this.used) }
      this.realtime = false
      this.publishClocks(true)
    }
  }

  /** Play the rest at once: the picture stops, and the final report shows when it comes. */
  finish() {
    if (this.replaying) this.endReplay()
    this.send({ type: 'finish' })
    this.queue = []
    this.current = null
    this.awaiting = false
    this.pendingDecision = null
    this.publish({ finishing: true, decision: null, card: null })
  }

  // --- Instant replay (docs/LIVE.md, "Replay") ------------------------------------------------
  // Presentation only: nothing goes to the server, the game (its clocks, the next snap, a call
  // owed) waits exactly where it was, and "Back to live" carries on from there.

  /** Replay a kept snap (``n``: its play number; by default the last one shown). */
  startReplay(n?: number) {
    const item = n === undefined ? this.kept[this.kept.length - 1] : this.kept.find((r) => r.play.n === n)
    if (!item) return
    const moments = impacts(item.anim)
    const before = { home: item.play.home, away: item.play.away } // only the hits and the whistle are used
    const cues = replayCues(playCues(item.play, item.anim, before, 'home', false))
    this.replaying = { item, t: 0, rate: this.replaying?.rate ?? 1, playing: true, moments, fired: 0, cues, cuesFired: 0, published: -1 }
    this.replayBodies = new Bodies()
    this.replayBodies.snap(item.anim, item.short)
    this.settleReplay()
    this.effects = []
    this.puffs = []
    this.cut = true
    this.publishReplay(true)
  }

  /** Back to the game, where it was. */
  endReplay() {
    if (!this.replaying) return
    this.replaying = null
    this.effects = []
    this.puffs = []
    this.cut = true
    this.last = performance.now()
    this.publish({ replay: null })
  }

  /** Play or pause the replay (played from the start again once it has reached the end). */
  setReplayPlaying(playing: boolean) {
    const r = this.replaying
    if (!r) return
    if (playing && r.t >= animLength(r.item.anim) - 1e-3) this.seekReplay(0)
    r.playing = playing
    this.publishReplay(true)
  }

  setReplayRate(rate: number) {
    if (!this.replaying) return
    this.replaying.rate = rate
    this.publishReplay(true)
  }

  /** The scrub bar: jump to snap time ``t`` (the replay pauses there). */
  seekReplay(t: number) {
    const r = this.replaying
    if (!r) return
    r.t = clampTime(t, animLength(r.item.anim))
    r.playing = false
    // the moments and sounds before here have been and gone
    r.fired = r.moments.filter((m) => m.event.t <= r.t).length
    r.cuesFired = r.cues.filter((c) => c.t <= r.t).length
    this.effects = []
    this.puffs = []
    this.settleReplay()
    this.publishReplay(true)
  }

  /** Turn the replay's figures the way they're going at its play head (as if it had run there). */
  private settleReplay() {
    const r = this.replaying
    if (!r) return
    for (let k = 6; k >= 0; k--) {
      const at = Math.max(0, r.t - k * 0.05)
      const pose = interpolate(r.item.anim, at)
      this.replayBodies.update(pose.positions, { t: at, dt: k === 6 ? 0 : 0.05, after: null, still: reducedMotion(), stage: 'play', ball: pose.ball, carrier: pose.carrier })
    }
  }

  private publishReplay(force: boolean) {
    const r = this.replaying
    if (!r) return
    // the scrub bar moves about ten times a second (React isn't asked every frame)
    if (!force && Math.abs(r.t - r.published) < 0.1) return
    r.published = r.t
    this.publish({ replay: { n: r.item.play.n, text: r.item.play.text, t: r.t, length: animLength(r.item.anim), rate: r.rate, playing: r.playing } })
  }

  /** The replay moves on ``dt`` wall seconds: its big moments go off (no taps), the hits thud. */
  private advanceReplay(dt: number) {
    const r = this.replaying!
    if (!r.playing) return
    const still = reducedMotion()
    const length = animLength(r.item.anim)
    const step = stepReplay(r.t, dt, r.rate, still ? 1 : slowFactor(r.moments, r.t), length)
    r.t = step.t
    const anim = r.item.anim
    while (r.fired < r.moments.length && r.moments[r.fired].event.t <= r.t) {
      const { event, impact } = r.moments[r.fired++]
      const pose = interpolate(anim, event.t)
      const who = event.who ?? -1
      this.effects.push({ impact, at: this.clock, x: who >= 0 ? pose.positions[2 * who] : pose.ball[0], y: who >= 0 ? pose.positions[2 * who + 1] : pose.ball[1], size: hitSize(anim, event) })
    }
    while (r.cuesFired < r.cues.length && r.cues[r.cuesFired].t <= r.t) sound.play(r.cues[r.cuesFired++])
    if (step.ended) r.playing = false
    this.publishReplay(step.ended)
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
    this.wallDt = dt
    if (this.replaying) {
      // the game waits: no snaps, no clocks; only the replay moves
      const r = this.replaying
      const before = r.t
      this.clock += dt
      this.advanceReplay(dt)
      this.frameDt = r.t - before
      this.draw()
      this.frame = requestAnimationFrame(this.tick)
      return
    }
    this.frameDt = this.view.paused ? 0 : dt * this.view.speed
    if (!this.view.paused) {
      this.clock += dt
      this.advance(dt)
      this.runClocks(dt)
    }
    this.draw()
    this.frame = requestAnimationFrame(this.tick)
  }

  private enterHuddle() {
    const shown = this.view.shown
    const ended = this.current
    // after the whistle, both teams head for their huddles (from where the picture left them)
    if (ended?.anim && shown) {
      const anim = ended.anim
      const pose = interpolate(anim, playLength(anim))
      const jerseys = anim.ids.map((id) => this.view.roster[String(id)]?.jersey ?? null)
      const flip = ended.play.offense !== shown.offense
      const where = this.walk ? this.walk.at(this.phaseTime) : pose.positions
      this.huddles.whistle(where, jerseys, flip, pose.ball[0], shown.yardline, this.tempo === 'no_huddle')
      if (flip) this.bodies.flip()
    } else if (shown && (this.respot || !this.huddles.active)) {
      this.huddles.whistle(null, [], false, 26.65, shown.yardline, false)
    }
    // a snap went by unseen: the ball's spotted again (a state alone, a timeout's, keeps the clocks)
    if (this.respot && shown) this.spot(shown)
    this.respot = false
    this.current = null
    this.walk = null
    this.phaseTime = 0
    const notice = this.takeNotice()
    this.phaseLength = notice ? NOTICE + HUDDLE : this.tempo === 'no_huddle' ? NO_HUDDLE : HUDDLE
    if (shown) sound.bed(crowdBed(shown.down, shown.period, shown.seconds ?? parseClock(shown.clock), shown.home - shown.away))
    this.publish({ phase: 'huddle', card: notice, decision: this.answered ? null : this.pendingDecision })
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
      this.huddles.advance(dt * speed) // they keep jogging to the huddle while the next snap comes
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
      if (this.phaseTime >= this.phaseLength && this.view.connection === 'open' && !this.held) {
        this.pendingDecision = null
        this.answered = false
        this.awaiting = true
        this.send({ type: 'next' })
        this.publish({ phase: 'waiting', decision: null, card: null })
      }
      return
    }
    // A snap on screen: the result card holds 3 s for a touchdown or a turnover, whatever the speed.
    const hold = phase === 'result' && this.view.card?.tone !== 'plain'
    // a big moment plays in slow motion for a beat (not for those who'd rather less motion)
    const slow = phase === 'play' && !reducedMotion() ? slowFactor(this.moments, this.phaseTime) : 1
    this.phaseTime += hold ? dt : dt * speed * slow
    if (phase === 'play') this.fire()
    if (phase === 'play') this.stopForCheck()
    if (this.phaseTime < this.phaseLength) return
    if (phase === 'set') return this.startPlay()
    if (phase === 'play') return this.showResult()
    if (this.view.shown) this.spot(this.view.shown)
    this.enterHuddle()
  }

  /** The ball is spotted for the next snap: the clocks start from the state after the play. */
  private spot(state: LiveState) {
    this.clockBase = {
      seconds: state.seconds ?? parseClock(state.clock),
      playClock: state.play_clock ?? 40,
      mode: state.clock_mode ?? 'stopped',
      readyDelay: 7,
      stopAt: state.stop_at ?? null,
    }
    this.nextUsed = state.next_used ?? null
    this.used = 0
    this.usedFrom = 0
    this.realtime = false
    this.frozen = null
    this.setFrom = null
  }

  /** The clocks move on: in real seconds while the user calls in real time (and the play clock
   * running out snaps the OC's call, or the DC's); else compressed into the huddle and the set,
   * landing on the snap's own numbers; during the play, the game clock runs to where it stopped. */
  private runClocks(dt: number) {
    const phase = this.view.phase
    const base = this.clockBase
    const d = this.pendingDecision
    if (!base || this.held) return
    if (phase === 'huddle' || phase === 'waiting') {
      const owed = d !== null && !this.answered
      const wantReal = owed && !this.frozen && getPrefs().clock === 'realtime' && d.play_clock != null && (d.need.includes('offense') || d.need.includes('defense'))
      if (owed) this.realtime = wantReal // the Clock setting can change while you choose
      if (this.realtime && owed) {
        this.used += dt * clockRate()
        if (d.need.includes('offense') && this.used >= base.playClock) {
          this.used = base.playClock
          const delay = getPrefs().delayOfGame
          this.send({ type: 'call', elapsed: base.playClock, ...(delay ? { delay: true } : {}) })
          this.answered = true
          this.realtime = false
          this.usedFrom = this.used
          this.publish({ decision: null })
        } else if (d.need.includes('defense') && d.play_clock?.used != null && this.used >= d.play_clock.used) {
          this.used = d.play_clock.used
          this.answer([])
        }
      } else if (!this.frozen && !owed && phase === 'huddle' && this.phaseLength > 0) {
        const target = Math.max(this.usedFrom, this.nextUsed ?? base.playClock * 0.6)
        const k = Math.min(1, this.phaseTime / this.phaseLength) * 0.8
        this.used = Math.max(this.used, this.usedFrom + (target - this.usedFrom) * k)
      }
    }
    this.publishClocks(false)
  }

  private publishClocks(force: boolean) {
    const base = this.clockBase
    const phase = this.view.phase
    let game: number | null = null
    let play: number | null = null
    const item = this.current
    if (this.frozen) {
      game = this.frozen.game
      play = this.frozen.play
    } else if (phase === 'set' && item && base) {
      // land on the snap's own clock
      const from = this.setFrom ?? { game: gameAfter(base, this.used), play: playAfter(base, this.used) }
      this.setFrom = from
      const k = this.phaseLength > 0 ? Math.min(1, this.phaseTime / this.phaseLength) : 1
      const at = parseClock(item.play.clock)
      const used = item.used ?? Math.max(this.used, this.nextUsed ?? this.used)
      const toPlay = item.used === null && base.mode === 'stopped' ? from.play : playAfter(base, used)
      game = at === null || from.game === null ? from.game : from.game + (at - from.game) * k
      play = from.play + (toPlay - from.play) * k
    } else if (phase === 'play' && item) {
      const at = parseClock(item.play.clock)
      const after = item.state.seconds ?? parseClock(item.state.clock)
      const len = this.phaseLength > 0 ? Math.min(1, this.phaseTime / this.phaseLength) : 1
      game = at === null || after === null ? at : at + (Math.min(at, after) - at) * len
    } else if (phase === 'result' || phase === 'ended' || phase === 'connecting') {
      const s = this.view.shown
      game = s ? (s.seconds ?? parseClock(s.clock)) : null
    } else if (base) {
      game = gameAfter(base, this.used)
      play = playAfter(base, this.used)
    }
    const c = this.view.clocks
    const realtime = this.realtime
    const same = c.frozen === !!this.frozen && c.realtime === realtime && Math.ceil(c.game ?? -1) === Math.ceil(game ?? -1) && Math.ceil(c.play ?? -1) === Math.ceil(play ?? -1)
    if (same && !force) return
    this.publish({ clocks: { game, play, frozen: !!this.frozen, realtime } })
  }

  private takeNotice(): ResultCard | null {
    const text = this.notice
    this.notice = null
    return text ? { text, tone: 'plain' } : null
  }

  private startPlay() {
    if (this.view.card) this.publish({ card: null })
    const anim = this.current?.anim ?? null
    this.moments = anim ? impacts(anim) : []
    this.fired = 0
    this.hits = anim
      ? anim.events
          .filter((e) => HITS.has(e.kind) && (e.on ?? e.who ?? -1) >= 0 && (e.force ?? (e.kind === 'tackle' ? 0.4 : 0.7)) >= 0.5)
          .map((e) => ({ t: e.t, who: e.on ?? e.who!, force: e.force ?? 0.7 }))
      : []
    this.hitsFired = 0
    const item = this.current
    const shown = this.view.shown
    const fan: Side = this.view.userSide ?? 'home'
    this.cues = item && anim ? playCues(item.play, anim, shown ? { home: shown.home, away: shown.away } : null, fan, this.view.userSide !== null) : []
    this.cuesFired = 0
    this.enter('play', playLength(anim))
  }

  /** The browser checks' freeze-frames (stopsAt), if one is asked for and this snap has its moment. */
  private stopForCheck() {
    const item = this.current
    const stops = stopsAt()
    if (!item?.anim || !stops.length) return
    for (const at of stops) {
      if ((at.play && item.play.kind !== at.play) || (at.text && !item.play.text.includes(at.text))) continue
      const moment = item.anim.events.find((e) => e.kind === at.event)
      const when = moment ? moment.t + (at.after ?? 0) : Infinity
      if (this.phaseTime < when) continue
      this.phaseTime = Math.min(this.phaseTime, when + 0.05)
      stops.splice(stops.indexOf(at), 1)
      ;(globalThis as { __cfbcoachStopped?: string }).__cfbcoachStopped = at.name
      this.setPaused(true)
      return
    }
  }

  /** The moments the play has reached go off: the burst, shake and pop (and a tap on the phone). */
  private fire() {
    const anim = this.current?.anim
    if (!anim) return
    // hard hits throw up turf where they land (not for those who'd rather less motion)
    while (this.hitsFired < this.hits.length && this.hits[this.hitsFired].t <= this.phaseTime) {
      const hit = this.hits[this.hitsFired++]
      if (reducedMotion()) continue
      const pose = interpolate(anim, hit.t)
      this.puffs.push({ at: this.clock, x: pose.positions[2 * hit.who], y: pose.positions[2 * hit.who + 1], size: 0.7 + 0.6 * hit.force })
    }
    while (this.fired < this.moments.length && this.moments[this.fired].event.t <= this.phaseTime) {
      const { event, impact } = this.moments[this.fired++]
      const pose = interpolate(anim, event.t)
      const who = event.who ?? -1
      const x = who >= 0 ? pose.positions[2 * who] : pose.ball[0]
      const y = who >= 0 ? pose.positions[2 * who + 1] : pose.ball[1]
      this.effects.push({ impact, at: this.clock, x, y, size: hitSize(anim, event) })
      haptic(impact.haptic)
    }
    while (this.cuesFired < this.cues.length && this.cues[this.cuesFired].t <= this.phaseTime) {
      const cue = this.cues[this.cuesFired++]
      sound.play(cue)
      haptic(cue.haptic)
      // the crowd in the side view: the fans it went for on their feet
      if (cue.sound === 'cheer' || cue.sound === 'groan') {
        const fan: Side = this.view.userSide ?? 'home'
        this.pixel.cheer(cue.sound === 'cheer' ? fan : fan === 'home' ? 'away' : 'home', cue.level)
      }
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
        if (isTwoMinuteWarning(item.play)) {
          this.notice = item.play.text
          this.spot(item.state) // the clock stands at 2:00 until the snap
        }
        this.publish({ log: [...this.view.log, { play: item.play, highlight: item.highlight, animated: false }], shown: item.state })
        this.respot = true
        continue
      }
      this.current = item
      this.camY = item.anim.pre[1] ?? item.play.yardline
      this.setFrom = null
      // a run stopped at the line, or a short-yardage run, piles bodies up around the ball
      this.bodies.snap(item.anim, shortYardage(item.play))
      // the huddle breaks and they run to the formation (too far, or less motion: they're in it)
      const still = reducedMotion()
      const huddle = this.huddles.now(still)
      const plan = huddle && !still ? breakPlan(huddle, item.anim.pre, SET) : null
      this.breakFrom = plan && huddle ? Float64Array.from(huddle) : null
      this.breakSpeed = plan?.speed ?? 0
      this.huddles.clear()
      // the two-minute warning came just before this snap: they line up under its card
      const notice = this.takeNotice()
      if (notice) this.publish({ card: notice })
      this.enter('set', (plan ? plan.length : SET) + (notice ? NOTICE : 0))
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
    if (item.anim) {
      // nobody stops dead at the whistle: they ease off and walk back, or run to the man who scored
      const anim = item.anim
      const end = playLength(anim)
      const before = Float64Array.from(interpolate(anim, Math.max(0, end - 0.2)).positions)
      const last = interpolate(anim, end)
      const flip = item.play.offense !== item.state.offense
      const spots = huddleSpots(spotX(flip ? FIELD_WIDTH - last.ball[0] : last.ball[0]), item.state.yardline)
      this.walk = reducedMotion() ? null : new WalkOff(last.positions, before.map((v, k) => (last.positions[k] - v) / 0.2), toFrame(spots, flip), this.bodies.stillDown(end), marks(anim).scorer)
      this.kept = keepReplay(this.kept, { play: item.play, anim: item.anim, short: shortYardage(item.play) })
    }
    this.publish({
      replays: this.kept.map((r) => r.play.n),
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
    sound.bed(0)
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
    // the side view (the default) or the coach's view from above
    const side = getPrefs().camera !== 'overhead'
    // the side view's pixels want every device pixel (whole device pixels per pixel of the art)
    const ratio = Math.min(window.devicePixelRatio || 1, side ? 3 : 2)
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio)
      canvas.height = Math.round(height * ratio)
    }
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0)

    // an instant replay draws its own snap; the game waits underneath
    const rp = this.replaying
    const item: { play: Play; anim: Anim | null } | null = rp ? rp.item : this.current
    const phase: Phase = rp ? 'play' : this.view.phase
    const bodies = rp ? this.replayBodies : this.bodies
    const offenseSide: Side = item ? item.play.offense : (this.view.shown?.offense ?? 'home')
    let turned = false
    if (offenseSide !== this.lastOffense) {
      // the overhead picture's frame is the offense's: a change of possession turns the field round
      if (this.lastOffense !== null) turned = true
      this.lastOffense = offenseSide
    }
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
      t = rp ? rp.t : phase === 'set' ? 0 : phase === 'play' ? this.phaseTime : playLength(item.anim)
      if (phase !== 'set' && t > 0.05) prev = interpolate(item.anim, t - 0.1, prevScratch)
      const pose = phase === 'set' ? setPose(item.anim) : interpolate(item.anim, t)
      positions = pose.positions
      if (phase === 'set' && this.breakFrom && !rp) {
        moveToward(this.breakFrom, item.anim.pre, this.phaseTime, this.breakSpeed, this.breakOut)
        positions = this.breakOut
      }
      if (phase === 'result' && this.walk && !rp) positions = this.walk.at(this.phaseTime)
      ball = pose.ball
      carrier = pose.carrier
    } else if (shown) {
      los = shown.yardline
      if (shown.down !== null && shown.distance !== null) firstDown = shown.yardline + shown.distance
      ball = [this.huddles.active ? this.huddles.ballX : 26.65, shown.yardline, 0]
      positions = this.huddles.now(reducedMotion())
    }
    const still = reducedMotion()
    this.effects = this.effects.filter((e) => this.clock - e.at < POP)
    let shake = 0
    if (!still) {
      for (const e of this.effects) {
        const age = this.clock - e.at
        if (age < SHAKE) shake = Math.max(shake, e.impact.shake * e.size * (1 - age / SHAKE))
      }
    }
    this.puffs = this.puffs.filter((p) => this.clock - p.at < PUFF)
    if (positions && !(rp && this.frameDt <= 0)) {
      // (a replay held still keeps the facing it settled on)
      const snapT = item?.anim && (phase === 'play' || phase === 'result') ? t : null
      const stage = !item?.anim ? 'between' : phase === 'set' ? 'set' : 'play'
      bodies.update(positions, { t: snapT, dt: this.frameDt, after: phase === 'result' ? this.phaseTime : null, still, stage, ball, carrier })
    }
    const jerseys = item?.anim ? item.anim.ids.map((id) => this.view.roster[String(id)]?.jersey ?? null) : this.huddles.jerseys
    const kick = item?.anim?.kick

    if (side) {
      // the side view: the fixed field, the ends by the quarter (pixel/render.ts)
      const stage = !item?.anim ? 'between' : phase === 'set' ? 'set' : 'play'
      const effects: PixelEffect[] = this.effects.map((e) => ({ impact: e.impact, age: this.clock - e.at, x: e.x, y: e.y, size: e.size, key: e.at }))
      this.pixel.draw({
        ctx,
        cssW: width,
        cssH: height,
        ratio,
        home,
        away,
        offense: offenseSide,
        period: item ? item.play.period : (shown?.period ?? 1),
        play: item?.play ?? null,
        anim: item?.anim ?? null,
        stage,
        kind: item?.anim ? item.play.kind : null,
        landed: landedBy(item?.anim ?? null, t),
        t,
        los,
        firstDown,
        down: item?.anim ? item.play.down : (shown?.down ?? null),
        ball,
        prevBall: prev?.ball ?? null,
        carrier,
        positions,
        figures: bodies.figures,
        jerseys,
        effects,
        puffs: this.puffs.map((p) => ({ age: this.clock - p.at, x: p.x, y: p.y, size: p.size })),
        burst: still || !item?.anim ? 0 : burstAway(item.anim, t),
        tee: kick && (kick.kind === 'kickoff' || kick.kind === 'onside') && t < kick.land ? [kick.from[0], kick.from[1]] : null,
        shake,
        inset: this.inset,
        cut: this.cut,
        dt: this.wallDt,
        clock: this.clock,
        frameDt: this.frameDt,
        still,
      })
      this.cut = false
      return
    }

    // The coach's view from above (draw.ts): the camera follows the ball, easing so it never jerks
    // (a replay starting, back to live, or the ball changing hands, cuts).
    if (ball && (this.cut || turned)) {
      this.camY = ball[1]
      this.camX = ball[0]
    }
    if (ball) this.camY += (ball[1] - this.camY) * 0.12
    if (ball) this.camX += (ball[0] - this.camX) * 0.12
    const shakeAlong = shake ? Math.sin(this.clock * 71) * shake : 0
    // a panel over the field (Field view): the ball stays in the part it leaves
    const cam: Camera = camera(width, height, this.camY + shakeAlong, this.inset, this.camX)
    this.cut = false
    if (shake) ctx.translate(Math.cos(this.clock * 53) * shake * cam.scale * 0.6, 0)
    drawField(ctx, cam, {
      offense: [offense.color_primary, offense.color_secondary],
      defense: [defense.color_primary, defense.color_secondary],
      offenseAbbr: offense.abbr,
      defenseAbbr: defense.abbr,
      los,
      firstDown,
    })
    for (const p of this.puffs) drawPuff(ctx, cam, p.x, p.y, (this.clock - p.at) / PUFF, p.size)
    // a kickoff's tee, until the ball comes down
    if (kick && (kick.kind === 'kickoff' || kick.kind === 'onside') && t < kick.land) drawTee(ctx, cam, kick.from[0], kick.from[1])
    // a ball on the grass is under the men over it
    const grounded = ball !== null && (ball[2] < 0.4 || phase === 'set') && !(positions && bodies.figures.some((f) => f.ball))
    if (ball && grounded) drawBall(ctx, cam, ball[0], ball[1], ball[2], ballLook(item?.anim ?? null, t, ball, prev, cam))
    if (positions) {
      const { home: hk, away: ak } = this.kitsOf(home, away)
      const hosts = offenseSide === 'home'
      const anim = item?.anim ?? null
      const live = anim !== null && phase === 'play' && t > 0.3 && t < marks(anim).whistleAt
      drawPlayers(ctx, cam, positions, {
        sheet: this.sheet,
        figures: bodies.figures,
        kits: { offense: hosts ? hk : ak, defense: hosts ? ak : hk },
        skins: Array.from({ length: 22 }, (_, i) => skinFor(jerseys[i], i, i < 11 === hosts, home.key)),
        jerseys,
        carrier,
        live,
        burst: still || !anim ? 0 : burstAway(anim, t),
        prev: prev?.positions ?? null,
        clock: this.clock,
        jump: turned || anim !== this.drawn.anim || Math.abs(t - this.drawn.t) > 0.4,
      })
      this.drawn = { anim, t }
    }
    if (ball && !grounded && !(positions && bodies.figures.some((f) => f.ball))) drawBall(ctx, cam, ball[0], ball[1], ball[2], ballLook(item?.anim ?? null, t, ball, prev, cam))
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

  /** Both teams' uniforms, the same in both views. */
  private kitsOf(home: LiveTeam, away: LiveTeam): { home: Kit; away: Kit } {
    const key = `${home.color_primary}|${home.color_secondary}|${away.color_primary}|${away.color_secondary}`
    if (this.kits?.key !== key) {
      const hk = kit(home.color_primary, home.color_secondary, true)
      this.kits = { key, home: hk, away: kit(away.color_primary, away.color_secondary, false, hk) }
    }
    return this.kits
  }

  destroy() {
    this.detach()
    this.listeners.clear()
  }
}

const round1 = (x: number) => Math.round(x * 10) / 10

/** A run stopped at the line, or a short-yardage run: bodies pile up around the ball. */
function shortYardage(p: Play): boolean {
  return p.kind === 'run' && !p.tags.includes('td') && (Math.abs(p.yards) <= 2 || (p.distance !== null && p.distance <= 2 && p.yards <= p.distance + 1))
}

/** The browser checks' freeze-frames: `window.__cfbcoachStopAt = [{ name: 'sack', event: 'sack',
 * play?: 'punt', text?: 'return', after?: 0.2 }, ...]` pauses the picture that long after the first
 * such moment of a snap of that kind whose text has that in it. Each fires once, then is taken off
 * the list, and `window.__cfbcoachStopped` names it. Unset, nothing happens. */
interface StopAt { name: string; event: string; play?: string; text?: string; after?: number }
function stopsAt(): StopAt[] {
  const at = (globalThis as { __cfbcoachStopAt?: StopAt[] }).__cfbcoachStopAt
  return Array.isArray(at) ? at : []
}

/** How many play-clock seconds a real second is: 1, or faster in the browser checks (they set
 * `window.__cfbcoachClockRate` so a 40-second play clock runs out in two). */
function clockRate(): number {
  const rate = (globalThis as { __cfbcoachClockRate?: number }).__cfbcoachClockRate
  return typeof rate === 'number' && rate > 0 ? rate : 1
}

/** How long a snap runs: its last frame's time. */
function playLength(anim: Anim | null): number {
  return animLength(anim)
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
  let mode = flight(anim, t)
  let heading: number | null = null
  if (prev) {
    const dy = ball[1] - prev.ball[1]
    const dx = ball[0] - prev.ball[0]
    if (Math.hypot(dx, dy) > 0.05) heading = cam.vertical ? Math.atan2(-dy, dx) : Math.atan2(dx, dy)
  }
  let grow: number | undefined
  const k = anim.kick
  if (k) {
    // the long snap to the punter or holder spirals back
    if (k.snap !== undefined && k.caught !== undefined && t >= k.snap && t < k.caught) mode = 'spiral'
    if (t >= k.contact && !(k.blocked !== undefined && t >= k.blocked)) {
      // a good punt spirals, a short one tumbles; kickoffs and field goals go end over end
      if (k.kind === 'punt') mode = k.to[1] - k.from[1] >= 38 ? 'spiral' : 'tumble'
      // a field goal or try carries away from the kicker's eye: smaller as it goes
      if ((k.kind === 'fg' || k.kind === 'xp') && t <= k.land + 0.6) grow = 1.25 - 0.6 * Math.min(1, (t - k.contact) / Math.max(0.1, k.land - k.contact))
    }
  }
  return { mode, heading, spin: t * (mode === 'spiral' ? 26 : 10), grow }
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
export function interpolate(anim: Anim, t: number, out: Float64Array = scratch): Pose {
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
