import { useRef, type KeyboardEvent } from 'react'

// A choice of one among a few, drawn as a row of buttons: the FBS/FCS switch, the roster's unit
// chips. Every button is a real button at least 44 px tall, so it is easy to hit on a phone (the
// visually hidden radio inputs of Mantine's SegmentedControl and Chip measure 0 px). It is a radio
// group to the keyboard and screen readers: Tab reaches the chosen option, the arrow keys move.

export interface SegmentedOption<V extends string> {
  value: V
  label: string
  count?: number // shown small after the label (not on a phone)
}

// What the arrow keys do: the next option or the one before (wrapping round).
const STEPS: Partial<Record<string, number>> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }

export default function Segmented<V extends string>({ options, value, onChange, label, variant = 'segmented', grow = false }: {
  options: readonly SegmentedOption<V>[]
  value: V
  onChange: (value: V) => void
  label: string // what the choice is, for screen readers
  variant?: 'segmented' | 'chips'
  grow?: boolean // fill the row, the options sharing it equally
}) {
  const group = useRef<HTMLDivElement>(null)
  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const step = STEPS[event.key]
    const to = event.key === 'Home' ? 0 : event.key === 'End' ? options.length - 1 : step === undefined ? null : (index + step + options.length) % options.length
    if (to === null) return
    event.preventDefault()
    onChange(options[to].value)
    group.current?.querySelectorAll<HTMLButtonElement>('[role="radio"]')[to]?.focus()
  }
  return (
    <div ref={group} className="cc-seg" data-variant={variant} data-grow={grow || undefined} role="radiogroup" aria-label={label}>
      {options.map((o, i) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          tabIndex={o.value === value || (i === 0 && !options.some((x) => x.value === value)) ? 0 : -1} // none chosen: the first
          data-active={o.value === value || undefined}
          className="cc-seg-option"
          onClick={() => onChange(o.value)}
          onKeyDown={(e) => onKeyDown(e, i)}
        >
          {o.label}
          {o.count !== undefined && <span className="cc-seg-count">{o.count}</span>}
        </button>
      ))}
    </div>
  )
}
