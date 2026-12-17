import { useEffect } from 'react'

import type { Cue } from './cues'
import { useLivePrefs } from './settings'

// The live viewer's sound (docs/LIVE.md, "Sound and vibration"), all made in the browser with the
// Web Audio API (no audio files): a crowd murmuring under the game that swells on big plays, a
// cheer or a groan, the referee's whistle at the end of a play and a thud on hard hits. Nothing
// sounds before the player's first tap on the page (the browser's autoplay rule); Settings has
// Sound on/off and the volume. In the iOS app the audio session is "ambient": it keeps to the
// silent switch and mixes with the player's own music.

const MASTER = 0.9
const BED = 0.55 // the crowd bed's gain at level 1

class SoundBoard {
  private ctx: AudioContext | null = null
  private master: GainNode | null = null
  private bedGain: GainNode | null = null
  private bedFilter: BiquadFilterNode | null = null
  private noise: AudioBuffer | null = null
  private claps: AudioBuffer | null = null
  private enabled = true
  private volume = 0.7
  private bedLevel = 0 // the director sets it once a game's on screen
  private users = 0

  /** The player's settings: on or off, and the volume (0-100). */
  configure(enabled: boolean, volume: number) {
    this.enabled = enabled
    this.volume = Math.min(1, Math.max(0, volume / 100))
    const ctx = this.ctx
    if (!ctx || !this.master) return
    this.master.gain.setTargetAtTime(this.gain(), ctx.currentTime, 0.05)
    if (!enabled && ctx.state === 'running') void ctx.suspend().catch(() => undefined)
    if (enabled && ctx.state === 'suspended' && !hidden()) void ctx.resume().catch(() => undefined)
  }

  private gain() {
    return this.enabled ? this.volume * this.volume * MASTER : 0
  }

  /** Called from a tap: make (or wake) the audio. */
  unlock = () => {
    if (!this.enabled || hidden()) return
    const Ctor = globalThis.AudioContext as typeof AudioContext | undefined
    if (!Ctor) return
    if (!this.ctx) {
      try {
        this.ctx = new Ctor()
      } catch {
        return
      }
      this.build(this.ctx)
    }
    const ctx = this.ctx
    if (ctx.state !== 'running') void ctx.resume().catch(() => undefined)
    // a silent sound inside the tap wakes the output on iOS
    const blip = ctx.createBufferSource()
    blip.buffer = ctx.createBuffer(1, 1, ctx.sampleRate)
    blip.connect(ctx.destination)
    blip.start()
  }

  private build(ctx: AudioContext) {
    const audio = navigator as Navigator & { audioSession?: { type: string } }
    try {
      if (audio.audioSession) audio.audioSession.type = 'ambient' // Safari's own say in it
    } catch {
      // not supported
    }
    const squash = ctx.createDynamicsCompressor()
    squash.threshold.value = -14
    squash.ratio.value = 4
    squash.connect(ctx.destination)
    this.master = ctx.createGain()
    this.master.gain.value = this.gain()
    this.master.connect(squash)
    // two seconds of noise, looped for the crowd and cut short for the hits
    const rate = ctx.sampleRate
    this.noise = ctx.createBuffer(1, rate * 2, rate)
    const data = this.noise.getChannelData(0)
    let brown = 0
    for (let i = 0; i < data.length; i++) {
      // between white and brown: a crowd's roar rather than a hiss
      const white = Math.random() * 2 - 1
      brown = (brown + 0.02 * white) / 1.02
      data[i] = white * 0.45 + brown * 3.2
    }
    // a crowd's clapping: short bursts at random
    this.claps = ctx.createBuffer(1, Math.round(rate * 2.6), rate)
    const clap = this.claps.getChannelData(0)
    for (let n = 0; n < 160; n++) {
      const at = Math.floor(Math.random() * (clap.length - rate * 0.05))
      const size = 0.3 + Math.random() * 0.7
      const fade = Math.max(0, 1 - at / clap.length) ** 0.6
      for (let i = 0; i < rate * 0.04; i++) clap[at + i] += (Math.random() * 2 - 1) * size * fade * Math.exp(-i / (rate * 0.006))
    }
    // The crowd bed: the noise through a voice-like band, murmuring slowly.
    const bed = ctx.createBufferSource()
    bed.buffer = this.noise
    bed.loop = true
    this.bedFilter = ctx.createBiquadFilter()
    this.bedFilter.type = 'bandpass'
    this.bedFilter.frequency.value = 650
    this.bedFilter.Q.value = 0.7
    const soft = ctx.createBiquadFilter()
    soft.type = 'lowpass'
    soft.frequency.value = 2400
    const murmur = ctx.createGain()
    murmur.gain.value = 1
    const lfo = ctx.createOscillator()
    lfo.frequency.value = 0.23
    const depth = ctx.createGain()
    depth.gain.value = 0.25
    lfo.connect(depth).connect(murmur.gain)
    this.bedGain = ctx.createGain()
    this.bedGain.gain.value = 0
    bed.connect(this.bedFilter).connect(soft).connect(murmur).connect(this.bedGain).connect(this.master)
    bed.start()
    lfo.start()
    this.bedGain.gain.setTargetAtTime(this.bedLevel * BED, ctx.currentTime, 1.2)
  }

  /** Settings: the volume as it now is, heard (from the tap that set it). */
  preview(enabled: boolean, volume: number) {
    this.configure(enabled, volume)
    this.unlock()
    const ctx = this.ctx
    if (!ctx || !enabled) return
    void ctx
      .resume()
      .then(() => this.play({ t: 0, sound: 'whistle', level: 1 }))
      .catch(() => undefined)
  }

  /** How loud the crowd murmurs (0-1), easing there. */
  bed(level: number) {
    this.bedLevel = level
    const ctx = this.ctx
    if (!ctx || !this.bedGain) return
    const g = this.bedGain.gain
    g.cancelScheduledValues(ctx.currentTime)
    g.setTargetAtTime(level * BED, ctx.currentTime, 0.9)
  }

  /** A cue from cues.ts, now. */
  play(cue: Cue) {
    const ctx = this.ctx
    if (!ctx || !this.master || ctx.state !== 'running' || !this.enabled) return
    const level = Math.min(1, Math.max(0, cue.level))
    switch (cue.sound) {
      case 'thud':
        return this.thud(ctx, level)
      case 'whistle':
        return this.whistle(ctx, level)
      case 'swell':
        return this.swell(ctx, 0.35 + level * 0.5, 1.2, 900)
      case 'cheer':
        return this.cheer(ctx, level)
      case 'groan':
        return this.groan(ctx, level)
    }
  }

  /** The crowd rising to ``peak`` for ``hold`` seconds, brighter (``bright`` Hz), then back. */
  private swell(ctx: AudioContext, peak: number, hold: number, bright: number) {
    if (!this.bedGain || !this.bedFilter) return
    const now = ctx.currentTime
    const g = this.bedGain.gain
    g.cancelScheduledValues(now)
    g.setTargetAtTime(Math.max(this.bedLevel, peak) * BED, now, 0.18)
    g.setTargetAtTime(this.bedLevel * BED, now + hold, 1.1)
    const f = this.bedFilter.frequency
    f.cancelScheduledValues(now)
    f.setTargetAtTime(bright, now, 0.2)
    f.setTargetAtTime(650, now + hold, 1.2)
  }

  /** A hit: a low thump that drops in pitch, the crack of the pads, a click of helmets. */
  private thud(ctx: AudioContext, level: number) {
    const t = ctx.currentTime
    const body = ctx.createOscillator()
    body.type = 'sine'
    body.frequency.setValueAtTime(115, t)
    body.frequency.exponentialRampToValueAtTime(42, t + 0.18)
    const bodyGain = envelope(ctx, t, 0.006, 0.26, 0.85 * level)
    body.connect(bodyGain).connect(this.master!)
    body.start(t)
    body.stop(t + 0.3)
    this.burst(ctx, t, 'lowpass', 900, 0.7, 0.08, 0.55 * level)
    this.burst(ctx, t + 0.004, 'bandpass', 2200, 2, 0.03, 0.18 * level)
  }

  /** Noise through a filter, shaped by a quick envelope. */
  private burst(ctx: AudioContext, t: number, type: BiquadFilterType, freq: number, q: number, length: number, peak: number) {
    const src = ctx.createBufferSource()
    src.buffer = this.noise
    const filter = ctx.createBiquadFilter()
    filter.type = type
    filter.frequency.value = freq
    filter.Q.value = q
    const g = envelope(ctx, t, 0.003, length, peak)
    src.connect(filter).connect(g).connect(this.master!)
    src.start(t, Math.random() * 1.5, length + 0.05)
  }

  /** The referee's whistle: a high note trilled by the pea inside it. */
  private whistle(ctx: AudioContext, level: number) {
    const t = ctx.currentTime
    const len = 0.42
    const tone = ctx.createOscillator()
    tone.type = 'triangle'
    tone.frequency.value = 2950
    const trill = ctx.createOscillator()
    trill.frequency.value = 31
    const fm = ctx.createGain()
    fm.gain.value = 110
    trill.connect(fm).connect(tone.frequency)
    const am = ctx.createGain()
    am.gain.value = 0.7
    const amDepth = ctx.createGain()
    amDepth.gain.value = 0.3
    trill.connect(amDepth).connect(am.gain)
    const band = ctx.createBiquadFilter()
    band.type = 'bandpass'
    band.frequency.value = 3000
    band.Q.value = 3
    const g = ctx.createGain()
    g.gain.setValueAtTime(0.0001, t)
    g.gain.exponentialRampToValueAtTime(0.2 * level, t + 0.025)
    g.gain.setValueAtTime(0.2 * level, t + len - 0.08)
    g.gain.exponentialRampToValueAtTime(0.0001, t + len)
    tone.connect(am).connect(band).connect(g).connect(this.master!)
    tone.start(t)
    trill.start(t)
    tone.stop(t + len + 0.02)
    trill.stop(t + len + 0.02)
  }

  /** The crowd on its feet: the roar, clapping, and a few whoops. */
  private cheer(ctx: AudioContext, level: number) {
    this.swell(ctx, 0.5 + level * 0.5, 1 + level * 1.6, 1300)
    const t = ctx.currentTime
    if (this.claps && level >= 0.5) {
      const src = ctx.createBufferSource()
      src.buffer = this.claps
      const high = ctx.createBiquadFilter()
      high.type = 'highpass'
      high.frequency.value = 900
      const g = ctx.createGain()
      g.gain.value = 0.35 * level
      src.connect(high).connect(g).connect(this.master!)
      src.start(t + 0.15)
    }
    const whoops = level >= 0.9 ? 4 : level >= 0.6 ? 2 : 0
    for (let i = 0; i < whoops; i++) {
      const at = t + 0.1 + Math.random() * 0.6
      const pitch = 480 + Math.random() * 300
      const v = ctx.createOscillator()
      v.type = 'sawtooth'
      v.frequency.setValueAtTime(pitch, at)
      v.frequency.linearRampToValueAtTime(pitch * 1.35, at + 0.35)
      v.frequency.linearRampToValueAtTime(pitch * 1.1, at + 0.9)
      const band = ctx.createBiquadFilter()
      band.type = 'bandpass'
      band.frequency.value = 1000
      band.Q.value = 2.5
      const g = envelope(ctx, at, 0.12, 0.95, 0.035 * level)
      v.connect(band).connect(g).connect(this.master!)
      v.start(at)
      v.stop(at + 1.1)
    }
  }

  /** The crowd's "ohhh": a falling murmur and a few low voices sliding down. */
  private groan(ctx: AudioContext, level: number) {
    const t = ctx.currentTime
    const src = ctx.createBufferSource()
    src.buffer = this.noise
    const band = ctx.createBiquadFilter()
    band.type = 'bandpass'
    band.Q.value = 3
    band.frequency.setValueAtTime(560, t)
    band.frequency.exponentialRampToValueAtTime(240, t + 1.5)
    const g = envelope(ctx, t, 0.25, 1.8, 0.9 * level)
    src.connect(band).connect(g).connect(this.master!)
    src.start(t, Math.random() * 0.08, 1.9)
    const low = ctx.createBiquadFilter()
    low.type = 'lowpass'
    low.frequency.value = 700
    const voices = ctx.createGain()
    voices.gain.value = 1
    low.connect(voices).connect(this.master!)
    for (let i = 0; i < 4; i++) {
      const pitch = 165 + Math.random() * 80
      const v = ctx.createOscillator()
      v.type = 'sawtooth'
      v.frequency.setValueAtTime(pitch, t)
      v.frequency.exponentialRampToValueAtTime(pitch * 0.72, t + 1.5)
      const vg = envelope(ctx, t + Math.random() * 0.1, 0.3, 1.5, 0.03 * level)
      v.connect(vg).connect(low)
      v.start(t)
      v.stop(t + 1.8)
    }
  }

  /** The page is open: listen for the first tap (and every tap, to wake the audio after iOS
   * stops it), and go quiet while the page is hidden. Returns the undo. */
  listen(): () => void {
    this.users++
    const events = ['pointerdown', 'touchend', 'keydown'] as const
    for (const e of events) document.addEventListener(e, this.unlock, { capture: true, passive: true })
    const visible = () => {
      const ctx = this.ctx
      if (!ctx) return
      if (hidden()) void ctx.suspend().catch(() => undefined)
      else if (this.enabled) void ctx.resume().catch(() => undefined)
    }
    document.addEventListener('visibilitychange', visible)
    return () => {
      for (const e of events) document.removeEventListener(e, this.unlock, { capture: true })
      document.removeEventListener('visibilitychange', visible)
      this.users--
      if (this.users === 0) this.quiet()
    }
  }

  /** Leaving the viewer: the crowd fades and the audio sleeps. */
  private quiet() {
    this.bed(0)
    const ctx = this.ctx
    if (ctx) window.setTimeout(() => this.users === 0 && void ctx.suspend().catch(() => undefined), 1500)
  }
}

function hidden(): boolean {
  return typeof document !== 'undefined' && document.visibilityState === 'hidden'
}

/** A gain that rises to ``peak`` in ``attack`` seconds and dies away by ``length``. */
function envelope(ctx: AudioContext, t: number, attack: number, length: number, peak: number): GainNode {
  const g = ctx.createGain()
  g.gain.setValueAtTime(0.0001, t)
  g.gain.exponentialRampToValueAtTime(Math.max(0.0002, peak), t + attack)
  g.gain.exponentialRampToValueAtTime(0.0001, t + length)
  return g
}

/** The one sound board (one page, one game). */
export const sound = new SoundBoard()

/** The live page's sound: wakes on the first tap, follows the settings, fades out on leaving. */
export function useLiveSound() {
  const prefs = useLivePrefs()
  useEffect(() => sound.configure(prefs.sound, prefs.volume), [prefs.sound, prefs.volume])
  useEffect(() => sound.listen(), [])
}
