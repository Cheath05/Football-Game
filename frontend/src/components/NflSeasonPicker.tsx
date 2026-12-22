import { NativeSelect } from '@mantine/core'

/** The NFL seasons this career has (newest first); ``value`` undefined is this season. Nothing
 * until there's a past one. */
export default function NflSeasonPicker({ seasons, value, onChange }: { seasons: number[]; value: number | undefined; onChange: (season: number | undefined) => void }) {
  if (seasons.length < 2) return null
  const now = seasons[0]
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
