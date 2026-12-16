// Adapted from footsim frontend/src/pages/StartPage.tsx @124b08b (its StartingCareer)
import { Progress } from '@mantine/core'

import type { StartProgress as Stage } from '../api/types'

/** A new career being set up (a few seconds): a bar for how far it has got and the stage it's on,
 * from GET /api/career/starting. Before the first answer, a bar that only moves. */
export default function StartProgress({ progress }: { progress: Stage | null }) {
  const value = progress ? (100 * (progress.done + 0.5)) / progress.total : 100
  return (
    <div className="cc-start-progress" role="status" aria-live="polite" data-testid="start-progress">
      <Progress value={value} animated striped={!progress} size="lg" radius="xl" aria-label="Career setup progress" />
      <span className="cc-start-progress-stage">{progress ? `${progress.stage}… (${progress.done + 1} of ${progress.total})` : 'Setting up your career…'}</span>
    </div>
  )
}
