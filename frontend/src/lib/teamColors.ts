// A school's colours on the page: its crest disc and its page's banner. Team colours are whatever
// the school uses (navy, white, gold…), so the text on them and the edge around them are worked out
// from contrast (WCAG's relative luminance), never assumed.

type Rgb = [number, number, number]

const PAGE = '#0b0f14' // the page (--cc-bg)
const SURFACE = '#151c25' // a card (--cc-surface)
export const LIGHT_INK = '#ffffff'
export const DARK_INK = '#0b0f14'

function rgb(hex: string): Rgb {
  const h = /^#?([0-9a-f]{6})$/i.exec(hex.trim())?.[1] ?? '808080'
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as Rgb
}

function luminance(hex: string): number {
  const [r, g, b] = rgb(hex).map((c) => {
    const s = c / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** WCAG contrast ratio between two colours, 1–21. */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

/** White or near-black, whichever reads better on ``background`` (always at least 4.5:1). */
export function inkOn(background: string): string {
  return contrast(LIGHT_INK, background) >= contrast(DARK_INK, background) ? LIGHT_INK : DARK_INK
}

/** ``hex`` mixed towards black by ``amount`` (0–1). */
export function darken(hex: string, amount: number): string {
  const mixed = rgb(hex).map((c) => Math.round(c * (1 - amount)))
  return `#${mixed.map((c) => c.toString(16).padStart(2, '0')).join('')}`
}

/** ``hex`` at ``alpha`` opacity, for washes. */
export function alpha(hex: string, a: number): string {
  const [r, g, b] = rgb(hex)
  return `rgba(${r}, ${g}, ${b}, ${a})`
}

export interface CrestColors {
  background: string
  color: string // the letters
  ring: string // the edge, so a dark disc still stands out on the dark page
}

/** A crest disc: the primary colour, lettered in the secondary when that reads well on it (else
 * white or ink), and edged in the secondary, or a light edge when the disc would vanish into the
 * page. */
export function crestColors([primary, secondary]: readonly [string, string]): CrestColors {
  const color = contrast(secondary, primary) >= 4.5 ? secondary : inkOn(primary)
  const lost = contrast(primary, SURFACE) < 1.6 || contrast(primary, PAGE) < 1.6
  const secondaryShows = contrast(secondary, primary) >= 1.5 && contrast(secondary, SURFACE) >= 1.6
  const ring = secondaryShows ? secondary : lost ? 'rgba(232, 237, 243, 0.45)' : 'rgba(232, 237, 243, 0.14)'
  return { background: primary, color, ring }
}

export interface BannerColors {
  background: string // a gradient on the primary
  ink: string // the text
  dim: string // secondary text
  stripe: string // the band along its foot, in the secondary colour
  shadow: string // under light text, for the darker parts of the gradient
}

/** A team page's banner: the primary colour, deepening to the right, with text that reads on its
 * lightest part. */
export function bannerColors([primary, secondary]: readonly [string, string]): BannerColors {
  const ink = inkOn(primary)
  const light = ink === LIGHT_INK
  return {
    background: `linear-gradient(120deg, ${primary} 0%, ${primary} 45%, ${darken(primary, light ? 0.38 : 0.12)} 100%)`,
    ink,
    dim: light ? 'rgba(255, 255, 255, 0.82)' : 'rgba(11, 15, 20, 0.78)',
    stripe: contrast(secondary, primary) >= 1.3 ? secondary : light ? 'rgba(255, 255, 255, 0.55)' : 'rgba(11, 15, 20, 0.5)',
    shadow: light ? '0 1px 2px rgba(0, 0, 0, 0.35)' : 'none',
  }
}

const FALLBACK = '#c5ceda' // a light grey, when neither of a school's colours shows on the dark page

/** The school colour that shows best on the dark surfaces (its primary, unless that would vanish),
 * for marks such as a stat bar or a drive's edge. */
export function markColor([primary, secondary]: readonly [string, string]): string {
  if (contrast(primary, SURFACE) >= 2) return primary
  if (contrast(secondary, SURFACE) >= 2) return secondary
  return FALLBACK
}

/** Two teams' mark colours, told apart: when they'd look alike (red against red), the second team
 * gets its other colour, or the light grey. */
export function markColors(first: readonly [string, string], second: readonly [string, string]): [string, string] {
  const a = markColor(first)
  const b = markColor(second)
  if (contrast(a, b) >= 1.6) return [a, b]
  const other = second.find((c) => c !== b && contrast(c, SURFACE) >= 2 && contrast(c, a) >= 1.6)
  return [a, other ?? (contrast(FALLBACK, a) >= 1.6 ? FALLBACK : '#ffffff')]
}
