import { Button, Modal, Text } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import type { ProspectBrief, RecruitingOut } from '../api/types'
import { interestColor, shortDate, starText } from '../lib/recruiting'

// Small pieces the recruiting pages (M7) share: stars, an interest bar, a stepper, the visit picker.

export function Stars({ stars }: { stars: number }) {
  return (
    <span className="cc-rec-stars" data-stars={stars} aria-label={stars > 0 ? `${stars} stars` : 'Unrated'} title={stars > 0 ? `${stars}-star` : 'Unrated'}>
      {starText(stars)}
    </span>
  )
}

/** A prospect's name, linking to his page (a 44 px target). */
export function ProspectLink({ prospect }: { prospect: Pick<ProspectBrief, 'id' | 'name'> }) {
  return (
    <Link to="/recruiting/$id" params={{ id: String(prospect.id) }} className="cc-rec-name">
      {prospect.name}
    </Link>
  )
}

/** Interest (0-100) as a bar with its number. */
export function InterestBar({ interest, label }: { interest: number; label?: string }) {
  const value = Math.max(0, Math.min(100, interest))
  return (
    <span className="cc-rec-interest" role="img" aria-label={`${label ?? 'Interest'} ${Math.round(value)} of 100`}>
      <span className="cc-bar cc-rec-interest-bar">
        <span className="cc-bar-fill" style={{ width: `${value}%`, background: interestColor(value) }} />
      </span>
      <span className="cc-num cc-rec-interest-num">{Math.round(value)}</span>
    </span>
  )
}

/** A number changed one at a time: − n +, each button 44 px. */
export function Stepper({ label, value, max, onChange, disabled = false }: { label: string; value: number; max: number; onChange: (value: number) => void; disabled?: boolean }) {
  return (
    <span className="cc-rec-stepper" role="group" aria-label={label}>
      <span className="cc-label">{label}</span>
      <span className="cc-rec-stepper-row">
        <button type="button" className="cc-rec-step" aria-label={`Fewer ${label.toLowerCase()}`} disabled={disabled || value <= 0} onClick={() => onChange(value - 1)}>
          −
        </button>
        <span className="cc-num cc-rec-step-value" aria-live="polite">
          {value}
        </span>
        <button type="button" className="cc-rec-step" aria-label={`More ${label.toLowerCase()}`} disabled={disabled || value >= max} onClick={() => onChange(value + 1)}>
          +
        </button>
      </span>
    </span>
  )
}

/** Pick an official visit (one of the user's home games still to come) or an unofficial one. */
export function VisitPicker({ name, overview, opened, busy, onClose, onPick }: {
  name: string
  overview: RecruitingOut
  opened: boolean
  busy: boolean
  onClose: () => void
  onPick: (kind: 'official' | 'unofficial', gameId?: number) => void
}) {
  const [game, setGame] = useState<number | null>(null)
  const games = overview.home_games
  const chosen = game ?? games[0]?.game_id ?? null
  return (
    <Modal opened={opened} onClose={onClose} title={`Host ${name}`} centered>
      <div className="cc-confirm">
        <Text size="sm">An official visit is at one of your home games: a big win sways most. An unofficial visit is this week.</Text>
        {games.length === 0 ? (
          <Text size="sm" c="dimmed">
            No home games left for an official visit.
          </Text>
        ) : (
          <div className="cc-rec-games" role="radiogroup" aria-label="Home game">
            {games.map((g) => (
              <button key={g.game_id} type="button" role="radio" aria-checked={g.game_id === chosen} data-active={g.game_id === chosen || undefined} className="cc-seg-option cc-rec-game" onClick={() => setGame(g.game_id)}>
                {shortDate(g.date)} · {g.opponent.school}
              </button>
            ))}
          </div>
        )}
        <div className="cc-game-buttons">
          <Button loading={busy} disabled={chosen === null} onClick={() => chosen !== null && onPick('official', chosen)}>
            Official visit
          </Button>
          <Button variant="default" loading={busy} onClick={() => onPick('unofficial')}>
            Unofficial visit
          </Button>
        </div>
      </div>
    </Modal>
  )
}
