import type { ProspectBrief, RecruitStatus, RecruitingOut } from '../api/types'

// Words for the recruiting pages (M7): the ten things a prospect weighs, stars, statuses, sizes and
// where the cycle stands.

/** The ten factors, in the order the server lists them, as a prospect would say them. */
export const FACTORS: Record<string, string> = {
  prestige: 'Prestige',
  proximity: 'Close to home',
  pipeline: 'Pipeline',
  playing_time: 'Playing time',
  coaches: 'Coaches',
  winning: 'Winning',
  conference: 'Conference',
  facilities: 'Facilities',
  nil: 'NIL',
  scheme_fit: 'Scheme fit',
}

export const factorName = (key: string) => FACTORS[key] ?? key

/** "★★★★☆" for a four-star; unrated prospects get none. */
export const starText = (stars: number) => (stars > 0 ? '★'.repeat(stars) + '☆'.repeat(5 - stars) : 'NR')

export const STATUS: Record<RecruitStatus, string> = {
  open: 'Open',
  committed: 'Committed',
  signed: 'Signed',
  enrolled: 'Enrolled',
  gone: 'Unsigned',
}

/** 6'2", 215 */
export const size = (p: Pick<ProspectBrief, 'height_in' | 'weight_lb'>) => `${Math.floor(p.height_in / 12)}'${p.height_in % 12}", ${p.weight_lb}`

/** "Greenville, SC" */
export const hometown = (p: Pick<ProspectBrief, 'home_town' | 'home_state'>) => (p.home_town ? `${p.home_town}, ${p.home_state}` : p.home_state) // an enrolled class keeps only the state

/** "#2 · EDGE #1 · SC #1" */
export const ranks = (p: ProspectBrief) => `#${p.national_rank} · ${p.position} #${p.position_rank} · ${p.home_state} #${p.state_rank}`

/** A rating range ("71-84"), or the number once it is pinned down. */
export const range = ([low, high]: [number, number]) => (low === high ? String(low) : `${low}-${high}`)

/** The composite as 247 prints it: 0.9995. */
export const composite = (rating: number | null) => (rating === null ? '–' : rating.toFixed(4))

const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })

/** Where the cycle stands, in a line. */
export function periodText(r: RecruitingOut): string {
  const early = `${day(r.early_signing.start)}-${day(r.early_signing.end)}`
  switch (r.period) {
    case 'open':
      return `Early signing ${early} · Signing Day ${day(r.signing_day)}`
    case 'early-signing':
      return `The early signing period: through ${day(r.early_signing.end)}`
    case 'early-signed':
      return `Early signing is done · Signing Day ${day(r.signing_day)}`
    case 'closed':
      return `Signing Day is done: the ${r.class_year} class is set`
  }
}

/** Short dates for lists: "Sep 12". */
export const shortDate = day

/** The colour of an interest bar: cold to hot. */
export const interestColor = (interest: number) => (interest >= 75 ? '#2f9e44' : interest >= 50 ? '#ffc107' : interest >= 25 ? '#fd7e14' : '#868e96')

/** The fifty states and DC, for the state filter. */
export const STATES = [
  'AL', 'AK', 'AZ', 'AR', 'CA', 'CO', 'CT', 'DC', 'DE', 'FL', 'GA', 'HI', 'ID', 'IL', 'IN', 'IA', 'KS', 'KY', 'LA', 'ME', 'MD', 'MA', 'MI', 'MN', 'MS', 'MO',
  'MT', 'NE', 'NV', 'NH', 'NJ', 'NM', 'NY', 'NC', 'ND', 'OH', 'OK', 'OR', 'PA', 'RI', 'SC', 'SD', 'TN', 'TX', 'UT', 'VT', 'VA', 'WA', 'WV', 'WI', 'WY',
] as const

