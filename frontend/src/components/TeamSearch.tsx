// Adapted from footsim frontend/src/components/ClubSearch.tsx @124b08b
import { Drawer, Modal, Text } from '@mantine/core'
import { useDisclosure, useHotkeys } from '@mantine/hooks'
import { Link, useNavigate } from '@tanstack/react-router'
import { useMemo, useState, type KeyboardEvent } from 'react'

import { useConferences, useNflConferences, useRanks } from '../api/hooks'
import { useDevice } from '../lib/device'
import { rankPrefix } from '../lib/games'
import { searchTeams } from '../lib/teamSearch'
import SearchBox from './SearchBox'
import TeamCrest from './TeamCrest'

/** The header's team search: any school, FBS or FCS, or NFL club, by its name, short name,
 * abbreviation or what fans call it ("osu", "bama", "niners"; accents and punctuation don't
 * matter), opening its page. A button
 * that opens the search: on a computer a field-like button in the header ("/" opens it too), on a
 * phone a magnifier that opens a sheet from the top (above the keyboard). The world's teams load the
 * first time it opens; matching is on the device (lib/teamSearch.ts). */
export default function TeamSearch() {
  const { phone } = useDevice()
  const [opened, { open, close }] = useDisclosure(false)
  useHotkeys([['/', open]])
  const trigger = phone ? (
    <button type="button" className="cc-head-search-icon" aria-label="Search teams" onClick={open}>
      <Glyph />
    </button>
  ) : (
    <button type="button" className="cc-head-search" aria-label="Search teams" onClick={open}>
      <Glyph />
      <span className="cc-head-search-text">Search teams</span>
      <kbd className="cc-head-search-key" aria-hidden="true">
        /
      </kbd>
    </button>
  )
  const body = opened && <SearchPanel onDone={close} />
  return (
    <>
      {trigger}
      {phone ? (
        <Drawer
          opened={opened}
          onClose={close}
          position="top"
          size="auto"
          title="Find a team"
          classNames={{ content: 'cc-search-sheet', header: 'cc-sheet-head', title: 'cc-sheet-title', body: 'cc-search-sheet-body' }}
        >
          {body}
        </Drawer>
      ) : (
        <Modal opened={opened} onClose={close} title="Find a team" size="md" yOffset="10dvh" classNames={{ title: 'cc-sheet-title' }}>
          {body}
        </Modal>
      )}
    </>
  )
}

function SearchPanel({ onDone }: { onDone: () => void }) {
  const [query, setQuery] = useState('')
  const conferences = useConferences()
  const nfl = useNflConferences()
  const ranks = useRanks()
  const navigate = useNavigate()
  const found = useMemo(() => searchTeams([...(conferences.data?.conferences ?? []), ...(nfl.data?.conferences ?? [])], query), [conferences.data, nfl.data, query])
  const go = (key: string) => {
    onDone()
    void navigate({ to: '/teams/$key', params: { key } })
  }
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Enter' && found[0] && (event.target as HTMLElement).tagName === 'INPUT') {
      event.preventDefault()
      go(found[0].team.key)
    }
  }
  const typed = query.trim().length > 0
  return (
    <div className="cc-team-search" onKeyDown={onKeyDown}>
      <SearchBox label="Search teams" placeholder="School, nickname or abbreviation" value={query} onChange={setQuery} autoFocus />
      {conferences.error ? (
        <Text size="sm" c="dimmed">
          The teams couldn’t be loaded.
        </Text>
      ) : typed && conferences.isPending ? (
        <Text size="sm" c="dimmed">
          Loading the teams…
        </Text>
      ) : typed && found.length === 0 ? (
        <Text size="sm" c="dimmed" aria-live="polite">
          No team matches “{query.trim()}”.
        </Text>
      ) : (
        found.length > 0 && (
          <ul className="cc-team-search-list" aria-label="Teams found">
            {found.map(({ team, conference }) => {
              const rank = ranks.get(team.key)
              return (
                <li key={team.key}>
                  <Link to="/teams/$key" params={{ key: team.key }} className="cc-team-row cc-team-search-row" onClick={onDone}>
                    <TeamCrest abbr={team.abbr} colors={team.colors} size={36} />
                    <span className="cc-team-row-name">
                      <span className="cc-team-row-school">
                        {rank && <span className="cc-tc-rank">{rankPrefix(rank).trim()}</span>}
                        {team.school}
                      </span>
                      <span className="cc-team-row-nickname">
                        {team.nickname} · {team.division ?? conference.short_name}
                        {conference.level === 'FCS' ? ' (FCS)' : conference.level === 'NFL' ? ' (NFL)' : ''}
                      </span>
                    </span>
                  </Link>
                </li>
              )
            })}
          </ul>
        )
      )}
    </div>
  )
}

function Glyph() {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      <circle cx="10.5" cy="10.5" r="6" />
      <path d="m15 15 5 5" />
    </svg>
  )
}
