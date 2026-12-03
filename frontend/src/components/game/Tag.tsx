import type { ReactNode } from 'react'

import type { Drive } from '../../api/types'
import { driveResult, type Tone } from '../../lib/gameReport'

/** A small badge: a play's tag, a drive's result, a score's kind. Its tone colours it: points amber,
 * the ball lost red, a good gain green, the rest grey. */
export default function Tag({ tone, children, title }: { tone: Tone; children: ReactNode; title?: string }) {
  return (
    <span className="cc-tag" data-tone={tone} title={title}>
      {children}
    </span>
  )
}

/** How a drive ended, as a badge: "TD", "Punt", "INT". */
export function DriveResultTag({ drive }: { drive: Drive }) {
  const result = driveResult(drive.result)
  return (
    <Tag tone={result.tone} title={result.label}>
      {result.short}
    </Tag>
  )
}
