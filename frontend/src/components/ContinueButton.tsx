import { Button, Menu } from '@mantine/core'
import type { ReactNode } from 'react'

import { useCalendar } from '../api/hooks'
import type { AdvanceTo } from '../api/types'
import { useCareerPhase, useContinue } from '../lib/advance'
import { shortDate } from '../lib/games'
import { useLeague } from '../lib/league'

/** Continue: plays the next week (in the offseason, starts the next season). Its menu sims further,
 * by phase: to the next event (a game day or a key date: selection day, the awards, the signing
 * periods, the portal) or the player's next game, to the end of the regular season, the
 * postseason or the season; then to the morning of the key days still ahead (the calendar's "Sim to"
 * days: his next game day, the early signing period, selection day, the portal, signing day, his favourite NFL team's next game, the Super Bowl). In the frame's header on every page (``extra`` adds to its menu: the phone's
 * Save), and big on Home, where ``detail`` says what comes next. */
// What Continue's menu offers in each phase of the season.
const MENU: Record<string, { to: AdvanceTo; label: string }[]> = {
  preseason: [
    { to: 'user_game', label: 'Sim to my next game' },
    { to: 'regular_season_end', label: 'Sim to end of regular season' },
    { to: 'season_end', label: 'Sim to end of season' },
  ],
  regular: [
    { to: 'user_game', label: 'Sim to my next game' },
    { to: 'regular_season_end', label: 'Sim to end of regular season' },
    { to: 'season_end', label: 'Sim to end of season' },
  ],
  postseason: [
    { to: 'next_event', label: 'Sim to next event' },
    { to: 'user_game', label: 'Sim to my next game' },
    { to: 'postseason_end', label: 'Sim to end of postseason' },
    { to: 'season_end', label: 'Sim to end of season' },
  ],
  offseason: [{ to: 'next_event', label: 'Sim to next event' }],
}
// An NFL user's offseason: Continue goes a front-office day at a time until the draft is over.
const SPRING: { to: AdvanceTo; label: string }[] = [{ to: 'next_season', label: 'Start next season' }]

export default function ContinueButton({ hero = false, detail, extra }: { hero?: boolean; detail?: string | null; extra?: ReactNode }) {
  const { run, pending } = useContinue()
  const phase = useCareerPhase()
  const nfl = useLeague() === 'nfl'
  const calendar = useCalendar().data
  const spring = nfl && phase === 'offseason' && !!calendar?.last_stop && calendar.today < calendar.last_stop
  const offseason = phase === 'offseason' && !spring
  const items = spring ? SPRING : nfl && phase === 'offseason' ? [] : (MENU[phase] ?? MENU.regular)
  const targets = (calendar?.targets ?? []).filter((t) => t.date > (calendar?.today ?? ''))
  return (
    <div className="cc-continue" data-hero={hero || undefined} data-alone={(items.length === 0 && targets.length === 0 && !extra) || undefined}>
      <Button className="cc-continue-main" size={hero ? 'xl' : 'md'} loading={pending} onClick={() => run(offseason ? 'next_season' : 'week')}>
        <span className="cc-continue-label">
          {offseason ? (hero ? 'Start next season' : 'Next season') : 'Continue'}
          {hero && detail && <span className="cc-continue-detail">{detail}</span>}
        </span>
      </Button>
      {(items.length > 0 || targets.length > 0 || extra) && (
        <Menu position="bottom-end" shadow="md" width={260} classNames={{ dropdown: 'cc-continue-menu' }}>
          <Menu.Target>
            <Button className="cc-continue-more" size={hero ? 'xl' : 'md'} disabled={pending} aria-label="More ways to continue">
              <ChevronGlyph />
            </Button>
          </Menu.Target>
          <Menu.Dropdown>
            {items.map((item) => (
              <Menu.Item key={item.to} onClick={() => run(item.to)}>
                {item.label}
              </Menu.Item>
            ))}
            {targets.length > 0 && (
              <>
                {items.length > 0 && <Menu.Divider />}
                <Menu.Label>Sim to the morning of</Menu.Label>
                {targets.map((t) => (
                  <Menu.Item key={t.key} data-target={t.key} onClick={() => run({ to: 'date', date: t.date })} rightSection={<span className="cc-continue-when">{shortDate(t.date)}</span>}>
                    {t.label}
                  </Menu.Item>
                ))}
              </>
            )}
            {extra && (
              <>
                {(items.length > 0 || targets.length > 0) && <Menu.Divider />}
                {extra}
              </>
            )}
          </Menu.Dropdown>
        </Menu>
      )}
    </div>
  )
}

function ChevronGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
      <path d="m6 9.5 6 6 6-6" />
    </svg>
  )
}
