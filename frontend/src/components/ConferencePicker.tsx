// Adapted from footsim frontend/src/components/NationPicker.tsx @124b08b
import { Select, type ComboboxItem, type OptionsFilter } from '@mantine/core'
import { useMemo, useState } from 'react'

import { useConferences } from '../api/hooks'
import { conferenceMatches, type ConferenceOption } from '../lib/teamSearch'
import Segmented from './Segmented'

const ALL = 'all'
// The Power Four, in the order the pages list conferences.
const POWER_FOUR = ['sec', 'big-ten', 'big-12', 'acc']

/** Picks a conference without a long list in the way (Standings, the scoreboard, the teams page):
 * - one tap away: All, the user's own conference (``mine``) and the Power Four (those of
 *   ``conferences`` that are there);
 * - "All conferences": a search over every one of them, by its name or abbreviation ("b1g",
 *   "mountain west", "mwc"), for the rest.
 * ``value`` null is all of them. Names and abbreviations come from ``conferences`` and, once loaded,
 * the world's conference list (GET /api/conferences). */
export default function ConferencePicker({ conferences, value, onChange, mine }: {
  conferences: readonly ConferenceOption[]
  value: string | null
  onChange: (key: string | null) => void
  mine?: string | null
}) {
  const world = useConferences().data
  const [searching, setSearching] = useState(false)
  const options = useMemo(() => {
    const known = new Map((world?.conferences ?? []).map((c) => [c.key, c]))
    return conferences.map((c) => {
      const w = known.get(c.key)
      return { ...c, name: c.name ?? w?.name, aliases: c.aliases ?? w?.aliases }
    })
  }, [conferences, world])
  const byKey = new Map(options.map((c) => [c.key, c]))
  const quick = [...new Set([...(mine ? [mine] : []), ...POWER_FOUR])].filter((key) => byKey.has(key))
  const inQuick = value === null || quick.includes(value)
  const data = options.map((c) => ({ value: c.key, label: c.name && c.name !== c.short_name ? `${c.short_name} · ${c.name}` : c.short_name }))
  const filter: OptionsFilter = ({ options: items, search }) =>
    (items as ComboboxItem[]).filter((item) => {
      const c = byKey.get(item.value)
      return c ? conferenceMatches(c, search) : true
    })

  return (
    <div className="cc-conf-picker">
      <Segmented
        label="Conference"
        variant="chips"
        options={[{ value: ALL, label: 'All' }, ...quick.map((key) => ({ value: key, label: byKey.get(key)?.short_name ?? key }))]}
        value={value ?? ALL}
        onChange={(key) => onChange(key === ALL ? null : key)}
      />
      <Select
        className="cc-conf-search"
        aria-label="All conferences: find one by name or abbreviation"
        placeholder={searching ? 'Name or abbreviation' : 'All conferences'}
        size="md"
        searchable
        selectFirstOptionOnChange
        allowDeselect={false}
        maxDropdownHeight={320}
        value={inQuick ? null : value}
        onChange={(key) => key && onChange(key)}
        data={data}
        filter={filter}
        nothingFoundMessage="No conference found"
        onDropdownOpen={() => setSearching(true)}
        onDropdownClose={() => setSearching(false)}
        comboboxProps={{ withinPortal: true }}
        // The box carries the choice when it isn't one of the buttons.
        data-picked={!inQuick || undefined}
      />
    </div>
  )
}
