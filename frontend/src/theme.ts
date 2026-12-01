// Adapted from footsim frontend/src/theme.ts @124b08b
import { Badge, Button, Card, Modal, Paper, Table, Title, createTheme, type CSSVariablesResolver, type MantineColorsTuple } from '@mantine/core'

// The look of the game: always dark, on raised surfaces, with one warm accent: a stadium-light
// amber (Material's amber scale, #ffc107 at shade 5). Text on it is dark (autoContrast). Green,
// red and grey keep their usual meanings: done or good, danger, not yet.
const amber: MantineColorsTuple = [
  '#fff8e1', '#ffecb3', '#ffe082', '#ffd54f', '#ffca28', '#ffc107', '#ffb300', '#ffa000', '#ff8f00', '#ff6f00',
]
// Mantine's dark scale, from text (0) to the deepest background (9): body is 7, cards and inputs
// 6, borders 4.
const dark: MantineColorsTuple = [
  '#e8edf3', '#c5ceda', '#8f9bab', '#5f6c7d', '#2a3644', '#1f2935', '#151c25', '#0b0f14', '#070a0e', '#040608',
]

export const HEADING_FONT = '"Barlow Condensed", "Arial Narrow", -apple-system, system-ui, sans-serif'

export const theme = createTheme({
  primaryColor: 'amber',
  primaryShade: { light: 6, dark: 5 },
  autoContrast: true, // dark text on the amber
  black: '#0b0f14', // that dark text: the page's own ink rather than pure black
  colors: { amber, dark },
  defaultRadius: 'md',
  fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
  headings: {
    fontFamily: HEADING_FONT,
    fontWeight: '700',
    sizes: {
      h1: { fontSize: '2.4rem', lineHeight: '1.05' },
      h2: { fontSize: '1.9rem', lineHeight: '1.1' },
      h3: { fontSize: '1.5rem', lineHeight: '1.15' },
      h4: { fontSize: '1.25rem', lineHeight: '1.2' },
    },
  },
  components: {
    Card: Card.extend({ defaultProps: { radius: 'lg' } }),
    Paper: Paper.extend({ defaultProps: { radius: 'lg' } }),
    Modal: Modal.extend({
      defaultProps: { radius: 'lg' },
      styles: { title: { fontFamily: HEADING_FONT, fontWeight: 700, fontSize: '1.4rem', textTransform: 'uppercase' } },
    }),
    Button: Button.extend({ defaultProps: { radius: 'xl' }, styles: { label: { fontWeight: 700 } } }),
    Badge: Badge.extend({ defaultProps: { radius: 'sm' } }),
    Title: Title.extend({ styles: { root: { textTransform: 'uppercase', letterSpacing: '0.01em' } } }),
    Table: Table.extend({ defaultProps: { highlightOnHoverColor: 'var(--cc-surface-2)' } }),
  },
})

// On a dark page Mantine makes a colour's "light" variant from its deepest shade, darkened, which
// turns amber into brown. The accent's light variant (the side menu's current page, say) is a faint
// wash of the amber itself instead, with amber text. Given to MantineProvider in main.tsx.
export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {},
  light: {},
  dark: {
    '--mantine-color-amber-light': 'rgba(255, 193, 7, 0.12)',
    '--mantine-color-amber-light-hover': 'rgba(255, 193, 7, 0.18)',
    '--mantine-color-amber-light-color': '#ffca28',
  },
})
