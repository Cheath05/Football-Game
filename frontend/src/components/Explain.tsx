import type { ReactNode } from 'react'

/** A "How this works" fold: closed by default, a 48 px summary, plain-language help inside. */
export default function Explain({ title, children, open = false }: { title: string; children: ReactNode; open?: boolean }) {
  return (
    <details className="cc-fold cc-explain" open={open || undefined}>
      <summary>
        <span className="cc-explain-mark" aria-hidden="true">
          ?
        </span>
        {title}
      </summary>
      <div className="cc-explain-body">{children}</div>
    </details>
  )
}
