// The NFL general manager's pages (docs/NFL.md, N4b): offers in the units the forms use, and the words
// around the numbers.
import type { GmRow, Terms, TradeIn } from '../api/nflGm'
import { dollars } from './nfl'

export const GM_TABS = [
  { to: '/nfl/office', label: 'Office' },
  { to: '/nfl/market', label: 'Free agency' },
  { to: '/nfl/trades', label: 'Trades' },
  { to: '/nfl/draft-room', label: 'Draft' },
] as const

/** An offer as its form holds it: millions a year, and shares in percent. */
export interface OfferForm {
  years: number
  millions: number
  bonus: number
  guaranteed: number
}

export function toForm(t: Terms): OfferForm {
  // Rounded up, so the money asked for is still offered.
  return { years: t.years, millions: Math.ceil(t.average / 10_000) / 100, bonus: Math.round(t.bonus * 100), guaranteed: Math.round(t.guaranteed * 100) }
}

export function fromForm(f: OfferForm): Terms {
  const bonus = clamp(f.bonus) / 100
  return { years: f.years, average: Math.round((Number(f.millions) || 0) * 1_000_000), bonus, guaranteed: Math.max(bonus, clamp(f.guaranteed) / 100) }
}

const clamp = (n: number) => Math.min(100, Math.max(0, Math.round(Number(n) || 0)))

/** "3 years, $14.2M a year, 45% guaranteed" */
export function termsText(t: Terms): string {
  return `${t.years} ${t.years === 1 ? 'year' : 'years'}, ${dollars(t.average)} a year${t.guaranteed > 0 ? `, ${Math.round(t.guaranteed * 100)}% guaranteed` : ''}`
}

/** What a move does to the cap: "frees $4.0M this year, adds $2.0M next year". */
export function capText(now: number, next: number): string {
  const part = (n: number, when: string) => (n === 0 ? null : `${n < 0 ? 'frees' : 'costs'} ${dollars(Math.abs(n))} ${when}`)
  const parts = [part(now, 'this year'), part(next, 'next year')].filter(Boolean)
  return parts.length ? parts.join(', ') : 'no change to the cap this year or next'
}

export const rangeText = ([low, high]: [number, number]) => (low === high ? String(low) : `${low}–${high}`)

/** A player's line under his name: "Age 27 · through 2028 · IR, 3 weeks". */
export function rowNote(p: GmRow): string {
  const where = p.slot === 'practice' ? 'practice squad' : p.slot === 'reserve' ? 'injured reserve' : null
  const hurt = p.injury_weeks > 0 ? `out ${p.injury_weeks} ${p.injury_weeks === 1 ? 'week' : 'weeks'}` : null
  const deal = p.contract && p.contract.kind !== 'practice' ? `through ${p.contract.end}` : null
  return [`Age ${p.age}`, deal, where, hurt].filter(Boolean).join(' · ')
}

export type ContractFilter = 'all' | 'expiring' | 'off'
export type ContractSort = 'hit' | 'overall' | 'position' | 'age'

/** The contracts list as filtered and sorted. */
export function contractRows<T extends GmRow & { expiring: boolean; option: boolean }>(rows: readonly T[], filter: ContractFilter, sort: ContractSort, positions: readonly string[]): T[] {
  const shown = rows.filter((r) => (filter === 'expiring' ? r.expiring || r.option : filter === 'off' ? r.slot !== 'active' || r.injury_weeks > 0 : true))
  const by: Record<ContractSort, (r: T) => number> = {
    hit: (r) => -(r.contract?.hit ?? 0),
    overall: (r) => -r.overall,
    position: (r) => positions.indexOf(r.player.position),
    age: (r) => -r.age,
  }
  return [...shown].sort((a, b) => by[sort](a) - by[sort](b) || b.overall - a.overall || a.player.id - b.player.id)
}

/** The trade being built, or null until both sides give something. */
export function readyTrade(t: TradeIn): TradeIn | null {
  return t.other && t.players.length + t.picks.length > 0 && t.other_players.length + t.other_picks.length > 0 ? t : null
}

export const toggled = (ids: readonly number[], id: number) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id])
