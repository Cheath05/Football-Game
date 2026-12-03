import { NativeSelect } from '@mantine/core'

/** A week of the season: the one before, the list, the one after. ``options`` in order. */
export default function WeekPicker({ options, value, onChange, label = 'Week' }: {
  options: readonly { value: number; label: string }[]
  value: number
  onChange: (week: number) => void
  label?: string
}) {
  const at = options.findIndex((o) => o.value === value)
  const step = (by: number) => {
    const next = options[at + by]
    if (next) onChange(next.value)
  }
  return (
    <div className="cc-week-picker">
      <button type="button" className="cc-week-step" aria-label="The week before" disabled={at <= 0} onClick={() => step(-1)}>
        <Arrow left />
      </button>
      <NativeSelect
        className="cc-select cc-week-select"
        size="md"
        aria-label={label}
        value={String(value)}
        data={options.map((o) => ({ value: String(o.value), label: o.label }))}
        onChange={(e) => onChange(Number(e.currentTarget.value))}
      />
      <button type="button" className="cc-week-step" aria-label="The week after" disabled={at < 0 || at >= options.length - 1} onClick={() => step(1)}>
        <Arrow />
      </button>
    </div>
  )
}

function Arrow({ left = false }: { left?: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <path d={left ? 'M15 5.5 8.5 12l6.5 6.5' : 'm9 5.5 6.5 6.5L9 18.5'} />
    </svg>
  )
}
