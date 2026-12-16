import type { DraftWatchStatus } from '../api/types'

/** The words for a player's place on the draft watch (career/stay.py). */
export const DRAFT_WATCH: Record<DraftWatchStatus, { tag: string; about: string }> = {
  likely: { tag: 'May leave', about: 'Likely to declare early for the NFL Draft when the season ends' },
  watch: { tag: 'Draft watch', about: 'Next in line: could play his way into declaring early for the NFL Draft' },
  staying: { tag: 'Staying', about: 'Agreed to stay another season: he won’t declare for the draft this year' },
  declared: { tag: 'Declared', about: 'Declared for the NFL Draft: he leaves after the season' },
}
