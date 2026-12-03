import { TextInput } from '@mantine/core'
import type { Ref } from 'react'

/** A rounded search field with a magnifier and a clear button (a 44 px target): the teams page's
 * search and the team picker's. ``label`` names it for screen readers ("Search teams"). */
export default function SearchBox({ value, onChange, label, placeholder = label, inputRef, autoFocus = false }: {
  value: string
  onChange: (value: string) => void
  label: string
  placeholder?: string
  inputRef?: Ref<HTMLInputElement>
  autoFocus?: boolean
}) {
  return (
    <TextInput
      ref={inputRef}
      className="cc-search"
      size="md"
      radius="xl"
      placeholder={placeholder}
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.currentTarget.value)}
      leftSection={<SearchGlyph />}
      rightSection={
        value ? (
          <button type="button" className="cc-clear" aria-label="Clear the search" onClick={() => onChange('')}>
            <ClearGlyph />
          </button>
        ) : null
      }
      rightSectionPointerEvents="all"
      rightSectionWidth={44}
      enterKeyHint="search"
      autoComplete="off"
      autoCorrect="off"
      spellCheck={false}
      data-autofocus={autoFocus || undefined}
    />
  )
}

function ClearGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
      <path d="m7 7 10 10M17 7 7 17" />
    </svg>
  )
}

function SearchGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      <circle cx="10.5" cy="10.5" r="6" />
      <path d="m15 15 5 5" />
    </svg>
  )
}
