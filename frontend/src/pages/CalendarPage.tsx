// Adapted from footsim frontend/src/pages/CalendarPage.tsx @124b08b
import { Button, Modal, Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'
import { useMemo, useState } from 'react'

import { useCalendar, useCareer } from '../api/hooks'
import type { CalendarOut, GameLine, KeyDate, KeyDateKind } from '../api/types'
import QueryProblem from '../components/QueryProblem'
import TeamCrest from '../components/TeamCrest'
import { useContinue } from '../lib/advance'
import { careerTeam } from '../lib/career'
import { useDevice } from '../lib/device'
import { longDate } from '../lib/format'
import { briefColors, matchup, rankPrefix, resultFor, shortDate } from '../lib/games'
import { gamePath, useLeague } from '../lib/league'
import { placeName } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'

// The season a month at a time, July to the next July: the user's games (home or away, the opponent
// and its rank going in, the result once played; title games, bowls and the playoff named), and the
// season's key dates, each a coloured stripe with a legend, beside an Up next list. Tapping a day
// opens it: a coming day can be simmed to (its morning: his game that day waits for Watch or Sim);
// after National Signing Day (or the Super Bowl, while the NFL plays on) the draft and the rollover come with the next season.

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

// What the same colours mean in an NFL user's calendar.
const NFL_LABELS: Record<KeyDateKind, string> = {
  season: 'Season',
  poll: 'College football',
  recruiting: 'Front office',
  postseason: 'Playoffs',
  cfp: 'College playoff',
  bowls: 'Super Bowl',
  awards: 'Honors',
  portal: 'Trade deadline',
  draft: 'NFL Draft',
}

const KIND_LABELS: Record<KeyDateKind, string> = {
  season: 'Season',
  poll: 'Polls',
  recruiting: 'Recruiting',
  postseason: 'Title games',
  cfp: 'Playoff',
  bowls: 'Bowls',
  awards: 'Awards',
  portal: 'Transfer portal',
  draft: 'NFL Draft',
}

/** "2026-10-03" plus days, as an ISO date (UTC, so no time zone moves it). */
function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

function shiftMonth(month: string, by: number): string {
  const d = new Date(`${month}-01T12:00:00Z`)
  d.setUTCMonth(d.getUTCMonth() + by)
  return d.toISOString().slice(0, 7)
}

function monthLabel(month: string): string {
  return new Date(`${month}-01T12:00:00Z`).toLocaleDateString('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' })
}

/** The weekday, Sunday first (0..6): the game's weeks run Sunday to Saturday. */
function weekday(iso: string): number {
  return new Date(`${iso}T12:00:00Z`).getUTCDay()
}

/** A game's name when it isn't a regular-season one (or a rivalry's): "Rose Bowl Game", "CFP First Round". */
function gameTag(game: GameLine): string | null {
  return game.kind === 'regular' ? null : game.name
}

interface Day {
  iso: string
  games: GameLine[]
  dates: KeyDate[]
}

export default function CalendarPage() {
  usePageHeader('Calendar')
  const calendar = useCalendar()
  const career = useCareer()
  const team = career.data ? careerTeam(career.data.meta) : null
  const search = useSearch({ from: '/calendar' })
  const navigate = useNavigate()
  const { phone } = useDevice()
  const nfl = useLeague() === 'nfl'
  const { run, pending } = useContinue()
  const [open, setOpen] = useState<string | null>(null)
  const data = calendar.data

  const byDay = useMemo(() => {
    const out = new Map<string, Day>()
    const day = (iso: string) => {
      let found = out.get(iso)
      if (!found) out.set(iso, (found = { iso, games: [], dates: [] }))
      return found
    }
    for (const g of data?.games ?? []) day(g.date).games.push(g)
    for (const d of data?.dates ?? []) for (let iso = d.start; iso <= d.end; iso = addDays(iso, 1)) day(iso).dates.push(d)
    return out
  }, [data])

  if (calendar.error) return <QueryProblem error={calendar.error} onRetry={() => void calendar.refetch()} />
  if (!data || !team) return <Skeleton h={520} radius="lg" />

  const first = data.start.slice(0, 7)
  const last = data.end.slice(0, 7)
  const wanted = search.month && search.month >= first && search.month <= last ? search.month : null
  const month = wanted ?? (data.today.slice(0, 7) < first ? first : data.today.slice(0, 7) > last ? last : data.today.slice(0, 7))
  const go = (to: string | null) => void navigate({ to: '/calendar', search: to ? { month: to } : {}, replace: true })

  const start = `${month}-01`
  const lead = weekday(start)
  const length = new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0)).getUTCDate()
  const cells: (string | null)[] = [...Array<null>(lead).fill(null), ...Array.from({ length }, (_, i) => addDays(start, i))]
  while (cells.length % 7) cells.push(null)

  const kinds = [...new Set(data.dates.map((d) => d.kind))]
  const upcoming = upNext(data, team)

  return (
    <Stack gap="md" className="cc-cal-page">
      <div className="cc-cal-head">
        <Title order={2}>Calendar</Title>
        <div className="cc-cal-nav">
          <button type="button" className="cc-cal-arrow" aria-label="Previous month" disabled={month <= first} onClick={() => go(shiftMonth(month, -1))}>
            ‹
          </button>
          <span className="cc-cal-month" data-testid="calendar-month">
            {monthLabel(month)}
          </span>
          <button type="button" className="cc-cal-arrow" aria-label="Next month" disabled={month >= last} onClick={() => go(shiftMonth(month, 1))}>
            ›
          </button>
          <Button variant="default" size="sm" className="cc-cal-today" onClick={() => go(null)} disabled={!wanted}>
            Today
          </Button>
        </div>
      </div>

      <div className="cc-cal-layout">
        <div className="cc-cal-main">
          <div className="cc-cal-grid" data-phone={phone || undefined} role="grid" aria-label={monthLabel(month)}>
            {WEEKDAYS.map((w) => (
              <span key={w} className="cc-cal-weekday" role="columnheader">
                {phone ? w[0] : w}
              </span>
            ))}
            {cells.map((iso, i) =>
              iso ? (
                <DayCell key={iso} day={byDay.get(iso) ?? { iso, games: [], dates: [] }} data={data} team={team} phone={phone} onOpen={() => setOpen(iso)} />
              ) : (
                <span key={`blank-${i}`} className="cc-cal-blank" />
              ),
            )}
          </div>
          <div className="cc-cal-legend" aria-label="Legend">
            {kinds.map((k) => (
              <span key={k} className="cc-cal-key">
                <span className="cc-cal-swatch" data-kind={k} />
                {(nfl ? NFL_LABELS : KIND_LABELS)[k]}
              </span>
            ))}
            <span className="cc-cal-key">
              <span className="cc-cal-chip-dot" data-outcome="W" />W
              <span className="cc-cal-chip-dot" data-outcome="L" />L
            </span>
            <span className="cc-cal-key cc-dim">Tap a coming day to sim to it.</span>
          </div>
        </div>

        <section className="cc-cal-next" aria-label="Up next">
          <h3 className="cc-cal-next-title">Up next</h3>
          {upcoming.length === 0 ? (
            <Text size="sm" c="dimmed">
              Nothing more this season: Next season starts the {data.season + 1} season.
            </Text>
          ) : (
            <ol className="cc-cal-next-list">
              {upcoming.map((item) => (
                <li key={item.key}>
                  <button type="button" className="cc-cal-next-row" data-kind={item.kind} onClick={() => setOpen(item.date)}>
                    <span className="cc-cal-next-when">{item.date === data.today ? 'Today' : shortDate(item.date)}</span>
                    <span className="cc-cal-next-what">{item.label}</span>
                  </button>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>

      <DaySheet
        day={open ? (byDay.get(open) ?? { iso: open, games: [], dates: [] }) : null}
        data={data}
        team={team}
        pending={pending}
        onClose={() => setOpen(null)}
        onSim={(iso) => {
          setOpen(null)
          run(data.last_stop && iso <= data.last_stop ? { to: 'date', date: iso } : 'next_season')
        }}
      />
    </Stack>
  )
}

/** The user's game on a day, from his side. */
function GameChip({ game, team, compact }: { game: GameLine; team: string; compact: boolean }) {
  const m = matchup(game, team)
  if (!m) return null
  const result = resultFor(game, team)
  const tag = gameTag(game)
  if (compact) {
    return (
      <span className="cc-cal-chip" data-outcome={result?.outcome} data-post={tag ? true : undefined}>
        <span className="cc-cal-chip-abbr">{m.where === 'at' ? '@' : ''}{m.them.abbr}</span>
      </span>
    )
  }
  return (
    <span className="cc-cal-chip" data-outcome={result?.outcome} data-post={tag ? true : undefined} title={tag ?? undefined}>
      <TeamCrest abbr={m.them.abbr} colors={briefColors(m.them)} size={20} />
      <span className="cc-cal-chip-text">
        <span className="cc-cal-chip-name">
          {m.where} {rankPrefix(m.them.rank)}
          {m.them.abbr}
        </span>
        {tag && <span className="cc-cal-chip-tag">{tag}</span>}
      </span>
      {result && <span className="cc-cal-chip-result">{result.text.replace(/ \(.*\)$/, '')}</span>}
    </span>
  )
}

function DayCell({ day, data, team, phone, onOpen }: { day: Day; data: CalendarOut; team: string; phone: boolean; onOpen: () => void }) {
  const today = day.iso === data.today
  const coming = day.iso > data.today
  const stripes = [...new Set(day.dates.map((d) => d.kind))]
  const labels = day.dates.filter((d) => d.start === day.iso)
  const what = [...day.games.map((g) => matchupText(g, team)), ...day.dates.map((d) => d.label)].join('; ')
  return (
    <button
      type="button"
      className="cc-cal-day"
      data-date={day.iso}
      data-today={today || undefined}
      data-coming={coming || undefined}
      data-testid="calendar-day"
      aria-label={`${longDate(day.iso)}${what ? `: ${what}` : ''}${today ? ' (today)' : ''}`}
      onClick={onOpen}
    >
      {stripes.length > 0 && (
        <span className="cc-cal-stripes" aria-hidden="true">
          {stripes.map((k) => (
            <span key={k} data-kind={k} />
          ))}
        </span>
      )}
      <span className="cc-cal-num">{Number(day.iso.slice(8))}</span>
      {day.games.map((g) => (
        <GameChip key={g.game_id} game={g} team={team} compact={phone} />
      ))}
      {!phone &&
        labels.slice(0, 2).map((d) => (
          <span key={d.key} className="cc-cal-label" data-kind={d.kind}>
            {d.label}
          </span>
        ))}
      {phone && !day.games.length && labels.length > 0 && <span className="cc-cal-dot" data-kind={labels[0].kind} aria-hidden="true" />}
    </button>
  )
}

function matchupText(game: GameLine, team: string): string {
  const m = matchup(game, team)
  if (!m) return ''
  const result = resultFor(game, team)
  return `${m.where} ${rankPrefix(m.them.rank)}${placeName(m.them)}${gameTag(game) ? ` (${gameTag(game)})` : ''}${result ? `, ${result.text}` : ''}`
}

/** What's coming, soonest first: his next four games and the next four key dates. */
function upNext(data: CalendarOut, team: string): { key: string; date: string; label: string; kind: string }[] {
  const games = data.games.filter((g) => g.status === 'scheduled' && g.date >= data.today).slice(0, 4)
  const dates = data.dates.filter((d) => d.start > data.today).slice(0, 4)
  const items = [
    ...games.map((g) => ({ key: `game-${g.game_id}`, date: g.date, label: matchupText(g, team), kind: 'game' })),
    ...dates.map((d) => ({ key: d.key, date: d.start, label: d.label, kind: d.kind as string })),
  ]
  return items.sort((a, b) => a.date.localeCompare(b.date) || (a.kind === 'game' ? -1 : 1))
}

/** A day opened: his game (its report once played), the key dates, and simming to it. */
function DaySheet({ day, data, team, pending, onClose, onSim }: { day: Day | null; data: CalendarOut; team: string; pending: boolean; onClose: () => void; onSim: (iso: string) => void }) {
  const navigate = useNavigate()
  const nfl = useLeague() === 'nfl'
  if (!day) return null
  const coming = day.iso > data.today
  const reachable = coming && data.last_stop !== null && day.iso <= data.last_stop
  const waiting = day.games.find((g) => g.status === 'scheduled')
  return (
    <Modal opened onClose={onClose} title={longDate(day.iso)} centered size="md" classNames={{ content: 'cc-cal-sheet' }}>
      <Stack gap="sm">
        {day.iso === data.today && <Text size="sm" c="dimmed">Today.</Text>}
        {day.games.map((g) => {
          const m = matchup(g, team)
          const result = resultFor(g, team)
          if (!m) return null
          return (
            <div key={g.game_id} className="cc-cal-sheet-game">
              <TeamCrest abbr={m.them.abbr} colors={briefColors(m.them)} size={44} />
              <div className="cc-cal-sheet-text">
                <span className="cc-cal-sheet-name">
                  {m.where} {rankPrefix(m.them.rank)}
                  {placeName(m.them)}
                </span>
                <span className="cc-dim">{[gameTag(g), g.league !== 'nfl' && g.conference_game && 'Conference game', g.division_game && 'Division game', g.neutral && 'Neutral site', result ? result.text : m.them.record].filter(Boolean).join(' · ')}</span>
              </div>
              {g.status === 'final' && (
                <Button variant="default" size="md" onClick={() => void navigate({ to: gamePath(g), params: { id: String(g.game_id) } })}>
                  Report
                </Button>
              )}
            </div>
          )
        })}
        {day.dates.map((d) => (
          <div key={d.key} className="cc-cal-sheet-date" data-kind={d.kind}>
            <span>{d.label}</span>
            {d.start !== d.end && (
              <span className="cc-dim">
                {shortDate(d.start)} – {shortDate(d.end)}
              </span>
            )}
          </div>
        ))}
        {!day.games.length && !day.dates.length && <Text size="sm" c="dimmed">Nothing scheduled.</Text>}
        {reachable && (
          <>
            <Text size="sm">
              Everything before it is played as Continue would, and the sim stops that morning
              {waiting ? `: your game ${matchupText(waiting, team)} waits for you to Watch or Sim.` : '.'} It stops sooner if you’re fired or offered a job.
            </Text>
            <Button size="md" onClick={() => onSim(day.iso)} loading={pending} data-testid="calendar-sim">
              Sim to {shortDate(day.iso)}
            </Button>
          </>
        )}
        {coming && !reachable && (
          <>
            <Text size="sm">
              {nfl
                ? `The summer comes with Next season: it plays out whatever is left of this one, then starts the ${data.season + 1} season on July 1.`
                : `After ${data.last_stop ? shortDate(data.last_stop) : 'National Signing Day'} the NFL Draft and the move to the next season happen together: Next season plays out whatever is left of this one, then starts the ${data.season + 1} season on July 1.`}
            </Text>
            <Button size="md" onClick={() => onSim(day.iso)} loading={pending} data-testid="calendar-next-season">
              Start next season
            </Button>
          </>
        )}
      </Stack>
    </Modal>
  )
}
