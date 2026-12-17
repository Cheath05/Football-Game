import { Button, Slider } from '@mantine/core'

import type { LiveDirector, LogEntry, ReplayView } from '../../lib/live/director'
import { rateLabel, REPLAY_RATES } from '../../lib/live/replay'
import Segmented from '../Segmented'

/** An instant replay's controls (docs/LIVE.md, "Replay"): what's being replayed, play/pause, the
 * scrub bar through the snap, full speed or slow motion, and "Back to live" (the game carries on
 * exactly where it was). */
export default function ReplayBar({ director, replay }: { director: LiveDirector; replay: ReplayView }) {
  return (
    <div className="cc-replay" role="group" aria-label="Instant replay">
      <div className="cc-replay-head">
        <span className="cc-replay-tag">Replay</span>
        <span className="cc-replay-text">{replay.text}</span>
        <Button size="md" className="cc-replay-live" onClick={() => director.endReplay()}>
          Back to live
        </Button>
      </div>
      <div className="cc-replay-row">
        <button type="button" className="cc-replay-play" aria-label={replay.playing ? 'Pause the replay' : 'Play the replay'} onClick={() => director.setReplayPlaying(!replay.playing)}>
          <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
            {replay.playing ? <path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z" fill="currentColor" /> : <path d="M7 4.5v15l12-7.5z" fill="currentColor" />}
          </svg>
        </button>
        <Slider
          className="cc-replay-scrub"
          min={0}
          max={Math.max(0.1, replay.length)}
          step={0.05}
          value={Math.min(replay.t, replay.length)}
          onChange={(t) => director.seekReplay(t)}
          label={null}
          size="lg"
          thumbSize={26}
          color="yellow"
          thumbLabel="Replay position"
          thumbValueText={(t: number) => `${t.toFixed(1)} of ${replay.length.toFixed(1)} seconds`}
        />
        <Segmented label="Replay speed" options={REPLAY_RATES.map((r) => ({ value: String(r), label: rateLabel(r) }))} value={String(replay.rate)} onChange={(r) => director.setReplayRate(Number(r))} />
      </div>
    </div>
  )
}

/** The Replay button (44 px): the last snap again. */
export function ReplayButton({ director, className, label = 'Replay' }: { director: LiveDirector; className?: string; label?: string }) {
  return (
    <button type="button" className={className ?? 'cc-replay-button'} aria-label="Replay the last play" onClick={() => director.startReplay()}>
      <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M12 5a7 7 0 1 1-6.6 4.7" stroke="currentColor" strokeWidth="2.2" fill="none" strokeLinecap="round" />
        <path d="M4.2 4.5v5.2h5.2" stroke="currentColor" strokeWidth="2.2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {label && <span>{label}</span>}
    </button>
  )
}

/** The last few snaps that can be replayed, newest first (Field view's menu). */
export function ReplayList({ director, log, replays, onPick, max = 5 }: { director: LiveDirector; log: LogEntry[]; replays: number[]; onPick?: () => void; max?: number }) {
  const kept = new Set(replays)
  const plays = log.filter((e) => kept.has(e.play.n)).slice(-max).reverse()
  if (plays.length === 0) return null
  return (
    <div className="cc-replay-list" role="group" aria-label="Replay a play">
      <span className="cc-replay-list-title">Replays</span>
      {plays.map(({ play }) => (
        <button
          key={play.n}
          type="button"
          className="cc-replay-list-item"
          onClick={() => {
            onPick?.()
            director.startReplay(play.n)
          }}
        >
          <span aria-hidden="true">↺</span>
          <span className="cc-replay-list-text">{play.text}</span>
        </button>
      ))}
    </div>
  )
}
