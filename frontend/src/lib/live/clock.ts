// The clocks between snaps (docs/LIVE.md, "Clocks"): the game clock and the play clock the
// scorebug shows. The server says where they stand after each play (`state.seconds`,
// `play_clock`, `clock_mode`) and how much of the play clock the offense used before each snap
// (`play.used`); these helpers turn "seconds of play clock used" into what both clocks read.

export type ClockMode = 'running' | 'ready' | 'stopped'

export interface ClockBase {
  seconds: number | null // the game clock (null in overtime)
  playClock: number // 40, or 25 after a stoppage
  mode: ClockMode // running: the game clock runs with the play clock; ready: it starts after `readyDelay`; stopped: it waits for the snap
  readyDelay: number
  stopAt?: number | null // a running clock stops here before the snap: the two-minute warning
}

/** "12:34" → 754 seconds (null for anything else). */
export function parseClock(text: string | null | undefined): number | null {
  const m = /^(\d+):(\d\d)$/.exec(text ?? '')
  return m ? Number(m[1]) * 60 + Number(m[2]) : null
}

/** 754 → "12:34" (whole seconds, rounded up so 0:00 only shows when it's out). */
export function clockText(seconds: number): string {
  const s = Math.max(0, Math.ceil(seconds - 1e-6))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** The game clock after ``used`` seconds of the play clock. */
export function gameAfter(base: ClockBase, used: number): number | null {
  if (base.seconds === null) return null
  const run = base.mode === 'running' ? used : base.mode === 'ready' ? Math.max(0, used - base.readyDelay) : 0
  return Math.max(base.stopAt ?? 0, base.seconds - run)
}

/** The play clock after ``used`` seconds. */
export function playAfter(base: ClockBase, used: number): number {
  return Math.max(0, base.playClock - used)
}
