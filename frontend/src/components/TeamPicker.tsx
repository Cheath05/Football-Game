import { Modal } from '@mantine/core'
import { useEffect, useRef, useState } from 'react'

import type { Conference, Side } from '../api/types'
import { useDevice } from '../lib/device'
import type { TeamIndex } from '../lib/teamSearch'
import SearchBox from './SearchBox'
import TeamCrest from './TeamCrest'
import TeamList from './TeamList'

/** One side's team for a game: a big button showing the pick, which opens every team in the world
 * to choose from (full screen on a phone), FBS conferences first then FCS, with a search. The other
 * side's team can't be picked: a team can't play itself. */
export default function TeamPicker({ side, value, taken, conferences, teams, onPick }: {
  side: Side
  value: string | null // the team picked, by key
  taken: string | null // the other side's
  conferences: readonly Conference[]
  teams: TeamIndex
  onPick: (key: string) => void
}) {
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
