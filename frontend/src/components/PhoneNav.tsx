// Adapted from footsim frontend/src/components/PhoneNav.tsx @124b08b
import { Drawer, Stack } from '@mantine/core'
import type { ReactNode } from 'react'

// The phone's navigation: tabs at the thumb, and a sheet for the rest of the pages.

const stroke = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round' } as const
const icon = (children: ReactNode) => (
  <svg viewBox="0 0 24 24" aria-hidden="true" {...stroke}>
    {children}
  </svg>
)

const ICONS = {
  home: icon(<><path d="M4 11.5 12 4l8 7.5" /><path d="M6.5 10v9h11v-9" /><path d="M10 19v-5h4v5" /></>),
  // A helmet side on, facing right: shell, ear hole and face mask.
  roster: icon(<><path d="M13 19.1H7.8a4 4 0 0 1-4.1-4A10.2 10.2 0 0 1 13.9 4.9a7.7 7.7 0 0 1 7.4 5.5h-7.7l-1 3.5" /><path d="M12.6 13.9h8.7M13.7 17.1h6.7M21.3 10.4v3.5l-.9 3.2" /><circle cx="9.2" cy="12.9" r="1.5" /></>),
  schedule: icon(<><rect x="4" y="5.5" width="16" height="14.5" rx="2" /><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4" /></>),
  // A month's page with its days dotted and one ringed: the calendar.
  calendar: icon(<><rect x="4" y="5.5" width="16" height="14.5" rx="2" /><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4" /><path d="M8 13.5h.01M12 13.5h.01M8 17h.01M12 17h.01" /><circle cx="16" cy="15.5" r="1.8" /></>),
  recruiting: icon(<><circle cx="10" cy="8" r="3.2" /><path d="M4 19c.6-3.4 3-5 6-5 1.6 0 3 .5 4 1.3" /><path d="M18 13v6M15 16h6" /></>),
  // A school's shield with a stripe down it: every team in the world.
  // An NFL football: the NFL's pages.
  nfl: icon(<><ellipse cx="12" cy="12" rx="9" ry="5.2" transform="rotate(-40 12 12)" /><path d="m9.2 14.8 5.6-5.6M10.6 12l1.4 1.4M12 10.6l1.4 1.4" /></>),
  teams: icon(<><path d="M12 3.5 5 6v5.6c0 4.1 2.9 7.3 7 8.9 4.1-1.6 7-4.8 7-8.9V6z" /><path d="M12 3.5v17" /><path d="M5 11h14" /></>),
  // A football, laces up: an exhibition game.
  exhibition: icon(<><path d="M4.7 19.3C3.9 14.5 5.1 11.1 8.1 8.1S14.5 3.9 19.3 4.7C20.1 9.5 18.9 12.9 15.9 15.9S9.5 20.1 4.7 19.3Z" /><path d="m10 14 4-4M10.3 12.3l1.4 1.4M11.3 11.3l1.4 1.4M12.3 10.3l1.4 1.4" /></>),
  // A play drawn on the board: an O running a route past an X.
  playbook: icon(<><circle cx="6" cy="18" r="2.2" /><path d="M6 15.3V9.5a3 3 0 0 1 3-3h7.5" /><path d="m14.5 4.3 2.2 2.2-2.2 2.2" /><path d="m15.5 14.5 4 4M19.5 14.5l-4 4" /></>),
  // A whistle on its cord: the coaching staff.
  staff: icon(<><circle cx="9" cy="14.5" r="4.5" /><path d="M12.5 11.6 20 9.5v3.2l-6.6 1.4" /><path d="M9 10V6.5a3 3 0 0 1 3-3h1.5" /><circle cx="9" cy="14.5" r="1" /></>),
  // A scoreboard on its post: two scores either side of the divider.
  scoreboard: icon(<><rect x="3" y="4.5" width="18" height="11" rx="2" /><path d="M12 4.5v11M12 15.5V20M8.5 20h7" /><path d="M6.5 8h2.5v4.5H6.5zM15 8h2.5v4.5H15z" /></>),
  // A league table: rows that get shorter down the standings.
  standings: icon(<><path d="M4 6h1.5M4 12h1.5M4 18h1.5" /><path d="M9 6h11M9 12h8.5M9 18h6" /></>),
  // A podium with the 1 on top.
  rankings: icon(<><path d="M3 20h18" /><path d="M9 20V9h6v11" /><path d="M4 20v-6.5h5M15 12.5h5V20" /><path d="m11.2 12.3 1.3-.8V16" /></>),
  trophy: icon(<><path d="M8 4h8v5a4 4 0 0 1-8 0z" /><path d="M8 6H5c0 3 1.5 4.5 3.5 4.5M16 6h3c0 3-1.5 4.5-3.5 4.5" /><path d="M12 13v4M8.5 20h7M9.5 17h5" /></>),
  // A clock wound back: the seasons gone by.
  history: icon(<><path d="M4 12a8 8 0 1 0 2.4-5.7" /><path d="M4 4.5v3.8h3.8" /><path d="M12 8v4.3l3 1.9" /></>),
  settings: icon(<><path d="M4 7h10M18 7h2M4 12h4M12 12h8M4 17h12M20 17h0" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="12" r="2" /><circle cx="18" cy="17" r="2" /></>),
  saves: icon(<><path d="M5 4.5h11l3 3V19.5H5z" /><path d="M8 4.5v5h7v-5M8 19.5v-6h8v6" /></>),
  // A door with an arrow through it: players coming and going in the transfer portal.
  portal: icon(<><path d="M13 4.5H6.5v15H13" /><path d="M10 12h10M17 8.5l3.5 3.5-3.5 3.5" /></>),
  // A dollar sign in a coin: the program's money.
  finances: icon(<><circle cx="12" cy="12" r="8.5" /><path d="M14.6 9.2c-.4-.9-1.4-1.5-2.6-1.5-1.5 0-2.6.8-2.6 2s1.1 1.7 2.6 2 2.7.8 2.7 2.1-1.2 2.1-2.7 2.1c-1.3 0-2.3-.6-2.7-1.6M12 6v1.7M12 16.3V18" /></>),
  // A clipboard with a check: the head coach's own career.
  coach: icon(<><rect x="5.5" y="5" width="13" height="15.5" rx="2" /><path d="M9.5 5V3.5h5V5" /><path d="m9 13 2 2 4-4.5" /></>),
  more: icon(<><circle cx="5.5" cy="12" r="1.3" /><circle cx="12" cy="12" r="1.3" /><circle cx="18.5" cy="12" r="1.3" /></>),
} as const

export type NavIcon = keyof typeof ICONS

export interface NavItem<To extends string = string> {
  to: To
  label: string
  icon: NavIcon
  active: boolean
}

/** A page's icon on its own, for the side menu. */
export function NavGlyph({ icon }: { icon: NavIcon }) {
  return <span className="cc-nav-glyph">{ICONS[icon]}</span>
}

export function TabBar<To extends string>({ items, moreActive, onPick, onMore }: {
  items: NavItem<To>[]
  moreActive: boolean
  onPick: (to: To) => void
  onMore: () => void
}) {
  return (
    <nav className="cc-tabbar" aria-label="Main">
      {items.map((item) => (
        <button
          key={item.to}
          type="button"
          className="cc-tab"
          data-active={item.active || undefined}
          aria-current={item.active ? 'page' : undefined}
          onClick={() => onPick(item.to)}
        >
          {ICONS[item.icon]}
          {item.label}
        </button>
      ))}
      <button type="button" className="cc-tab" data-active={moreActive || undefined} aria-haspopup="dialog" onClick={onMore}>
        {ICONS.more}
        More
      </button>
    </nav>
  )
}

export function MoreSheet<To extends string>({ opened, onClose, items, onPick, footer }: {
  opened: boolean
  onClose: () => void
  items: NavItem<To>[]
  onPick: (to: To) => void
  footer?: ReactNode
}) {
  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="bottom"
      size="auto"
      title="More"
      radius="lg"
      styles={{
        inner: { alignItems: 'flex-end' },
        content: { height: 'auto', maxHeight: '85dvh', borderBottomLeftRadius: 0, borderBottomRightRadius: 0, background: 'var(--cc-surface)' },
        header: { background: 'var(--cc-surface)' },
        title: { fontFamily: 'var(--cc-heading)', fontWeight: 700, fontSize: '1.4rem', textTransform: 'uppercase' },
        body: {
          paddingBottom: 'calc(16px + env(safe-area-inset-bottom))',
          paddingInline: 'calc(var(--mantine-spacing-md) + env(safe-area-inset-left)) calc(var(--mantine-spacing-md) + env(safe-area-inset-right))',
        },
      }}
    >
      <Stack gap="md">
        <div className="cc-more-grid">
          {items.map((item) => (
            <button
              key={item.to}
              type="button"
              className="cc-more-item"
              data-active={item.active || undefined}
              aria-current={item.active ? 'page' : undefined}
              onClick={() => onPick(item.to)}
            >
              {ICONS[item.icon]}
              {item.label}
            </button>
          ))}
        </div>
        {footer}
      </Stack>
    </Drawer>
  )
}

/** A school's initials on a disc, where its logo would be: its own short form when it has one
 * ("OSU"), else the first letters of its name ("Ohio State" → "OS"). */
export function Crest({ name, abbr, size = 36, mine = false }: { name: string; abbr?: string | null; size?: number; mine?: boolean }) {
  const words = name.replace(/\b(University|College|of|the|at)\b/gi, '').trim().split(/\s+/).filter(Boolean)
  const initials = (abbr || (words.length >= 2 ? words[0][0] + words[1][0] : (words[0] ?? name).slice(0, 2))).toUpperCase().slice(0, 4)
  return (
    <span
      className="cc-crest"
      data-mine={mine || undefined}
      style={{ width: size, height: size, fontSize: size * (initials.length > 2 ? 0.34 : 0.42) }}
      aria-hidden="true"
    >
      {initials}
    </span>
  )
}
