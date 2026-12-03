/** An on/off switch as one wide button (at least 44 px tall): the label and what it means on the
 * left, the switch on the right. A real button with the switch role, so the whole row is the
 * target (Mantine's Switch hides a 0 px checkbox). */
export default function Toggle({ checked, onChange, label, description }: {
  checked: boolean
  onChange: (checked: boolean) => void
  label: string
  description?: string
}) {
  return (
    <button type="button" role="switch" aria-checked={checked} className="cc-toggle" data-on={checked || undefined} onClick={() => onChange(!checked)}>
      <span className="cc-toggle-text">
        <span className="cc-toggle-label">{label}</span>
        {description && <span className="cc-toggle-desc">{description}</span>}
      </span>
      <span className="cc-toggle-track" aria-hidden="true">
        <span className="cc-toggle-thumb" />
      </span>
    </button>
  )
}
