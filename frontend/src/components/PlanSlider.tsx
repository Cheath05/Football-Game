import { Slider } from '@mantine/core'
import { useState } from 'react'

import { tendency, type Slider as SliderInfo } from '../lib/management'

/** One slider: its name and setting, the slider between its two ends, and what the setting makes the
 * team do. Moving it shows the new tendency at once; letting go saves it. */
export default function PlanSlider({ slider, value, fallback, onChange, readOnly = false }: {
  slider: SliderInfo
  value: number | null
  fallback: number | null // the playbook's own value, when known
  onChange?: (value: number) => void
  readOnly?: boolean
}) {
  const shown = value ?? fallback ?? 50
  const [drag, setDrag] = useState<number | null>(null) // while the thumb is held
  const draft = drag ?? shown
  const id = `slider-${slider.key}`
  const isDefault = value === null && drag === null
  return (
    <div className="cc-plan" data-key={slider.key}>
      <div className="cc-plan-head">
        <span id={id} className="cc-plan-label">
          {slider.label}
        </span>
        <span className="cc-plan-value">{isDefault ? (fallback === null ? 'Playbook default' : `${draft} · default`) : draft}</span>
      </div>
      {readOnly ? (
        <div className="cc-bar cc-plan-bar" aria-hidden="true">
          <span className="cc-bar-fill" style={{ width: `${draft}%`, background: 'var(--cc-accent)' }} />
        </div>
      ) : (
        <Slider
          value={draft}
          onChange={setDrag}
          onChangeEnd={(v) => {
            setDrag(null)
            if (v !== value) onChange?.(v)
          }}
          min={0}
          max={100}
          step={5}
          size="lg"
          thumbSize={26}
          label={null}
          color={isDefault ? 'gray' : 'yellow'}
          thumbLabel={slider.label}
          thumbValueText={(v: number) => `${v}: ${tendency(slider, v)}`}
        />
      )}
      <div className="cc-plan-ends" aria-hidden="true">
        <span>{slider.low}</span>
        <span>{slider.high}</span>
      </div>
      <p className="cc-plan-tendency">{isDefault && fallback === null ? 'Follows the playbook’s own setting.' : tendency(slider, draft)}</p>
    </div>
  )
}
