import type { DraftWatchStatus } from '../api/types'
import { DRAFT_WATCH } from '../lib/draftWatch'

/** His overall's change since the season began: "▲+3" in green, "▼-2" in red; nothing when it
 * hasn't moved or isn't known. ``stacked`` puts it on its own line under the figure (tables). */
export function OverallChange({ now, start, stacked = false }: { now: number; start: number | null | undefined; stacked?: boolean }) {
  if (start === null || start === undefined || start === now) return null
  const up = now > start
  const delta = now - start
  return (
    <span className="cc-ovr-change" data-dir={up ? 'up' : 'down'} data-stacked={stacked || undefined} title={`${up ? 'Up' : 'Down'} ${Math.abs(delta)} since the season began (${start})`}>
      <span aria-hidden="true">{up ? '▲' : '▼'}</span>
      {up ? `+${delta}` : `${delta}`}
      <span className="cc-sr">{` (${up ? 'up' : 'down'} ${Math.abs(delta)} since the season began)`}</span>
    </span>
  )
}

/** A small tag for a player on the draft watch: May leave, Draft watch, Staying or Declared. */
export function DraftTag({ status }: { status: DraftWatchStatus | null | undefined }) {
  if (!status) return null
  const { tag, about } = DRAFT_WATCH[status]
  return (
    <span className="cc-draft-tag" data-status={status} title={about}>
      {tag}
    </span>
  )
}
