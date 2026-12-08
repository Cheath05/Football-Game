import { Button, Modal, NativeSelect, NumberInput, Text } from '@mantine/core'
import { useState } from 'react'

import type { PayRole } from '../api/types'
import { money } from '../lib/management'

export interface PayTerms {
  revenue_share: number // cents
  nil: number // cents
  role: PayRole | null
}

/** Thousands of dollars from cents, and back: the inputs take $K. */
const toK = (cents: number) => Math.round(cents / 100_000)
const fromK = (k: number | string) => Math.max(0, Math.round(Number(k) || 0)) * 100_000

/** An offer of pay (M8): next season's revenue share, NIL from the collective and a promised role.
 * A retention offer to one of the user's players, or an offer to a portal entrant. */
export default function PayOffer({ title, about, worth, start, cap, nil, opened, busy, onClose, onSend, send }: {
  title: string
  about: string
  worth: number
  start: PayTerms
  cap: number // next season's revenue-share cap
  nil: number // NIL the collective has
  opened: boolean
  busy: boolean
  onClose: () => void
  onSend: (terms: PayTerms) => void
  send: string
}) {
  const [share, setShare] = useState(toK(start.revenue_share))
  const [nilK, setNil] = useState(toK(start.nil))
  const [role, setRole] = useState<PayRole | ''>(start.role ?? '')
  const total = fromK(share) + fromK(nilK)
  return (
    <Modal opened={opened} onClose={onClose} title={title} centered>
      <div className="cc-confirm">
        <Text size="sm">{about}</Text>
        <Text size="sm" c="dimmed">
          Worth {money(worth)} a year · your offer {money(total)} ({worth > 0 ? Math.round((total / worth) * 100) : 0}% of it)
        </Text>
        <NumberInput className="cc-input" label="Revenue share next season ($K)" description={`Next season's cap: ${money(cap)}`} value={share} onChange={(v) => setShare(Number(v) || 0)} min={0} step={10} hideControls size="md" />
        <NumberInput className="cc-input" label="NIL from the collective ($K)" description={`The collective has ${money(nil)}`} value={nilK} onChange={(v) => setNil(Number(v) || 0)} min={0} step={10} hideControls size="md" />
        <NativeSelect
          className="cc-select"
          label="Promised role"
          size="md"
          value={role}
          onChange={(e) => setRole(e.currentTarget.value as PayRole | '')}
          data={[
            { value: '', label: 'No promise' },
            { value: 'starter', label: 'Starter' },
            { value: 'rotation', label: 'Rotation' },
          ]}
        />
        <div className="cc-game-buttons">
          <Button loading={busy} onClick={() => onSend({ revenue_share: fromK(share), nil: fromK(nilK), role: role || null })}>
            {send}
          </Button>
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </div>
    </Modal>
  )
}
