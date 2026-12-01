// Adapted from footsim frontend/src/components/VersionTag.tsx @124b08b (its date helpers)
// Dates as the game shows them, American style.

/** A calendar date from an ISO date ("2026-07-01"): "Jul 1, 2026". Read at noon, so no time zone
 * moves it a day. Anything unreadable is shown as it came. */
export function longDate(iso: string): string {
  const day = new Date(`${iso.slice(0, 10)}T12:00:00`)
  return Number.isNaN(day.getTime()) ? iso : day.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

/** An instant in the viewer's time zone: "Dec 1, 2026, 2:05 PM". */
export function dateTime(iso: string): string {
  const instant = new Date(iso)
  return Number.isNaN(instant.getTime()) ? iso : instant.toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' })
}

/** A recent instant, shorter: "Dec 1, 2:05 PM", with the year only when it isn't this year's. */
export function recently(iso: string): string {
  const instant = new Date(iso)
  if (Number.isNaN(instant.getTime())) return iso
  const year = instant.getFullYear() === new Date().getFullYear() ? undefined : 'numeric'
  return instant.toLocaleString('en-US', { month: 'short', day: 'numeric', year, hour: 'numeric', minute: '2-digit' })
}
