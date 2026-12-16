import { NativeSelect } from '@mantine/core'

import { useCareer, useGame } from '../api/hooks'
import { careerSeason } from '../lib/career'

/** The career's seasons, from its first to this one, for the season pages (schedule, scoreboard,
 * standings, rankings) to look back. ``value`` undefined is this season. Nothing until there's a past
 * season to pick. */
export default function SeasonPicker({ value, onChange }: { value: number | undefined; onChange: (season: number | undefined) => void }) {
  const career = useCareer().data
  const game = useGame().data
  const now = career ? careerSeason(career.meta) : null
  const first = game?.first_season ?? now
  if (now === null || first === null || first >= now) return null
  const seasons = Array.from({ length: now - first + 1 }, (_, i) => now - i)
  return (
    <NativeSelect
      className="cc-select cc-season-pick"
      size="md"
      aria-label="Season"
      value={String(value ?? now)}
      onChange={(e) => {
        const season = Number(e.currentTarget.value)
        onChange(season === now ? undefined : season)
      }}
      data={seasons.map((s) => ({ value: String(s), label: String(s) }))}
    />
  )
}
