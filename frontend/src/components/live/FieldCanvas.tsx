import { useEffect, useRef } from 'react'

import type { LiveDirector, ResultCard } from '../../lib/live/director'

/** The field: a canvas the director draws on every frame (React never redraws it), with the
 * result card over it. */
export default function FieldCanvas({ director, card, label }: { director: LiveDirector; card: ResultCard | null; label: string }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    if (!canvas.current) return
    director.attach(canvas.current)
    return () => director.detach()
  }, [director])
  return (
    <div className="cc-live-field">
      <canvas ref={canvas} className="cc-live-canvas" role="img" aria-label={label} />
      {card && (
        <div className="cc-live-card" data-tone={card.tone} role="status">
          {card.text}
        </div>
      )}
    </div>
  )
}
