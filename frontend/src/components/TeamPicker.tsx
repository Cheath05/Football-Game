import { Modal, Select, type ComboboxItem, type OptionsFilter } from '@mantine/core'
import { useEffect, useMemo, useRef, useState } from 'react'

import type { Conference, Level, Side } from '../api/types'
import { useDevice } from '../lib/device'
import { ratingColor } from '../lib/players'
import { teamMatcher, type TeamEntry, type TeamIndex } from '../lib/teamSearch'
import SearchBox from './SearchBox'
import TeamCrest from './TeamCrest'
import TeamList from './TeamList'

type ButtonProps = {
  variant?: 'button'
  side: Side
  value: string | null // the team picked, by key
  taken: string | null // the other side's
  conferences: readonly Conference[]
  teams: TeamIndex
  onPick: (key: string) => void
}

type SelectProps = {
  variant: 'select'
  value: string | null
  conferences: readonly Conference[]
  levels?: readonly Level[] // FBS only by default
  label?: string
  onPick: (key: string | null) => void
}

/** Picking a team. ``variant: 'button'`` (an exhibition's side): a big button showing the pick, which
 * opens every team in the world to choose from (full screen on a phone), FBS conferences first then
 * FCS, with a search; the other side's team can't be picked. ``variant: 'select'`` (a new career's
 * school): a dropdown you can type in, strongest first, each school with its conference, team rating
 * and prestige, and the school picked shown below it. */
export default function TeamPicker(props: ButtonProps | SelectProps) {
  return props.variant === 'select' ? <TeamSelect {...props} /> : <TeamButton {...props} />
}

/** A team's overall rating and its prestige, labelled. */
export function TeamFigures({ overall, prestige }: { overall: number | null; prestige: number | null }) {
  return (
    <span className="cc-figures">
      <span className="cc-figure">
        <span className="cc-num" style={{ color: overall === null ? 'var(--cc-dim)' : ratingColor(overall) }}>
          {overall ?? '–'}
        </span>
        <span className="cc-figure-label">OVR</span>
      </span>
      <span className="cc-figure">
        <span className="cc-num">{prestige ?? '–'}</span>
        <span className="cc-figure-label">PRS</span>
      </span>
    </span>
  )
}

/** Strongest first: the team rating, then prestige, then the name. */
function strongest(a: TeamEntry, b: TeamEntry): number {
  return (b.team.rating?.overall ?? 0) - (a.team.rating?.overall ?? 0) || (b.team.prestige ?? 0) - (a.team.prestige ?? 0) || a.team.school.localeCompare(b.team.school)
}

const FBS: readonly Level[] = ['FBS']

function TeamSelect({ value, conferences, levels = FBS, label = 'School', onPick }: SelectProps) {
  const entries = useMemo(
    () =>
      conferences
        .filter((c) => levels.includes(c.level))
        .flatMap((conference) => conference.teams.map((team) => ({ team, conference })))
        .sort(strongest),
    [conferences, levels],
  )
  const byKey = useMemo(() => new Map(entries.map((e) => [e.team.key, e])), [entries])
  const data = useMemo(() => entries.map((e) => ({ value: e.team.key, label: e.team.school })), [entries])
  // Typing finds a school as the teams page does: its name, nickname, abbreviation or what fans call it.
  const filter: OptionsFilter<string> = ({ options, search }) => {
    const matches = teamMatcher(search)
    return (options as ComboboxItem<string>[]).filter((o) => {
      const entry = byKey.get(o.value)
      return entry ? matches(entry.team) : false
    })
  }
  const picked = value ? (byKey.get(value) ?? null) : null
  const detail = (e: TeamEntry) => `${e.conference.short_name} · OVR ${e.team.rating?.overall ?? '–'} · PRS ${e.team.prestige ?? '–'}`
  return (
    <div className="cc-team-select">
      <Select
        size="md"
        label={label}
        placeholder="Type a school, or pick from the list"
        searchable
        allowDeselect={false}
        nothingFoundMessage="No school matches"
        maxDropdownHeight={360}
        limit={200}
        value={value}
        onChange={(key) => onPick(key)}
        data={data}
        filter={filter}
        withCheckIcon={false}
        classNames={{ option: 'cc-team-select-option' }}
        comboboxProps={{ shadow: 'md' }}
        renderOption={({ option }) => {
          const e = byKey.get(option.value)
          if (!e) return option.label
          return (
            <span className="cc-team-select-row" data-active={option.value === value || undefined}>
              <TeamCrest abbr={e.team.abbr} colors={e.team.colors} size={32} />
              <span className="cc-team-select-text">
                <span className="cc-team-select-name">{e.team.school}</span>
                <span className="cc-team-select-detail">{detail(e)}</span>
              </span>
            </span>
          )
        }}
      />
      {picked && (
        <div className="cc-new-school cc-team-select-picked" data-testid="picked-school">
          <TeamCrest abbr={picked.team.abbr} colors={picked.team.colors} size={56} />
          <div className="cc-new-school-text">
            <span className="cc-new-school-name">{picked.team.school}</span>
            <span className="cc-dim">
              {picked.team.nickname} · {picked.conference.short_name}
            </span>
          </div>
          <TeamFigures overall={picked.team.rating?.overall ?? null} prestige={picked.team.prestige ?? null} />
        </div>
      )}
    </div>
  )
}

function TeamButton({ side, value, taken, teams, conferences, onPick }: ButtonProps) {
  const { phone, touch } = useDevice()
  const [opened, setOpened] = useState(false)
  const [query, setQuery] = useState('')
  const list = useRef<HTMLDivElement>(null)
  const name = side === 'home' ? 'Home' : 'Away'
  const other = side === 'home' ? 'away' : 'home'
  const picked = value ? (teams.get(value) ?? null) : null

  // Opening the list shows the team already picked.
  useEffect(() => {
    if (!opened) return
    const timer = setTimeout(() => list.current?.querySelector<HTMLElement>('[data-active]')?.scrollIntoView({ block: 'center' }), 60)
    return () => clearTimeout(timer)
  }, [opened])

  const close = () => {
    setOpened(false)
    setQuery('')
  }
  const pick = (key: string) => {
    onPick(key)
    close()
  }

  return (
    <>
      <button
        type="button"
        className="cc-pick"
        data-empty={!picked || undefined}
        aria-haspopup="dialog"
        aria-label={`${name} team: ${picked ? `${picked.team.school} ${picked.team.nickname}` : 'not picked'}`}
        onClick={() => setOpened(true)}
      >
        {picked ? (
          <TeamCrest abbr={picked.team.abbr} colors={picked.team.colors} size={phone ? 48 : 56} />
        ) : (
          <span className="cc-pick-blank" aria-hidden="true">
            ?
          </span>
        )}
        <span className="cc-pick-text">
          <span className="cc-label">{name}</span>
          <span className="cc-pick-school">{picked ? picked.team.school : 'Pick a team'}</span>
          <span className="cc-pick-sub">
            {picked ? `${picked.team.nickname} · ${picked.conference.short_name} · ${picked.conference.level}` : 'Any FBS or FCS team'}
          </span>
        </span>
        <ChevronGlyph />
      </button>

      <Modal.Root opened={opened} onClose={close} fullScreen={phone} size="lg" yOffset="5dvh">
        <Modal.Overlay backgroundOpacity={0.6} blur={2} />
        <Modal.Content className="cc-picker">
          <Modal.Header className="cc-picker-head">
            <Modal.Title className="cc-picker-title">{name} team</Modal.Title>
            <Modal.CloseButton aria-label="Close" size="lg" />
            <div className="cc-picker-search">
              <SearchBox label="Search teams" value={query} onChange={setQuery} autoFocus={!touch} />
            </div>
          </Modal.Header>
          <Modal.Body className="cc-picker-body">
            <div ref={list}>
              <TeamList conferences={conferences} query={query} value={value} taken={taken ? { key: taken, why: `the ${other} team` } : null} onPick={pick} />
            </div>
          </Modal.Body>
        </Modal.Content>
      </Modal.Root>
    </>
  )
}

function ChevronGlyph() {
  return (
    <svg className="cc-pick-chevron" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="m9 5.5 6.5 6.5L9 18.5" />
    </svg>
  )
}
