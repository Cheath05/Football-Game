import { useIsMutating } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'

import { api, errorText } from '../api/client'
import { useAdvance, useCareer } from '../api/hooks'
import type { AdvanceOut, AdvanceTo, AdvanceToDate, CareerPhase, RosterPlayer, TeamDetail } from '../api/types'
import { careerTeam } from './career'

// Continue: the season played forward, from the header on any page or the big button on Home. What
// it played (or why it couldn't) is kept here until the player closes the summary, which the frame
// shows once (components/AdvanceSummary.tsx), wherever Continue was pressed.

/** Who left the roster at the rollover, and who joined it (the new class). */
export interface Rollover {
  left: RosterPlayer[]
  joined: RosterPlayer[]
}

export type AdvanceSummaryState = { result: AdvanceOut; error: null; rollover: Rollover | null } | { result: null; error: string; rollover: null }

let shown: AdvanceSummaryState | null = null
const listeners = new Set<() => void>()

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

function show(state: AdvanceSummaryState | null) {
  shown = state
  for (const listener of listeners) listener()
}

/** The last advance's summary (or its error) while it is open, and how to close it. */
export function useAdvanceSummary(): [AdvanceSummaryState | null, () => void] {
  return [useSyncExternalStore(subscribe, () => shown), () => show(null)]
}

/** The career's phase, from the save (preseason until it says otherwise). */
export function useCareerPhase(): CareerPhase {
  const career = useCareer()
  const row = career.data?.meta.career as { phase?: CareerPhase } | undefined
  return row?.phase ?? 'preseason'
}

async function roster(team: string | null): Promise<RosterPlayer[] | null> {
  if (!team) return null
  return api.get<TeamDetail>(`/teams/${encodeURIComponent(team)}`).then((t) => t.roster, () => null)
}

/** Continue to ``to`` (or to a day: ``{to: 'date', date}``, from the calendar and Continue's "Sim to"
 * days): plays it, refreshes every page's data, then opens the summary. Starting the next season also
 * says who left the roster and who joined it. ``pending`` is true while any Continue is running, from
 * whichever button. */
export function useContinue() {
  const advance = useAdvance()
  const career = useCareer()
  const team = career.data ? careerTeam(career.data.meta) : null
  const pending = useIsMutating({ mutationKey: ['advance'] }) > 0
  const run = (to: AdvanceTo | AdvanceToDate) => {
    if (pending) return
    // Awaited on the mutation itself, so the summary opens even if the button's page is left.
    void (async () => {
      const before = to === 'next_season' ? await roster(team) : null
      try {
        const result = await advance.mutateAsync(to)
        const after = before ? await roster(team) : null
        const rollover = before && after ? { left: before.filter((p) => !after.some((q) => q.id === p.id)), joined: after.filter((p) => !before.some((q) => q.id === p.id)) } : null
        // Straight to the game day (or a day picked on the calendar) with nothing played on the way:
        // Home's game-day card, or the calendar's today, says it all.
        const quiet = (result.game_day || typeof to !== 'string') && !result.weeks_played.length && !result.user_games.length && !result.headlines.length && !rollover && !result.season_over
        if (!quiet) show({ result, error: null, rollover })
      } catch (error) {
        show({ result: null, error: errorText(error), rollover: null })
      }
    })()
  }
  return { run, pending }
}
