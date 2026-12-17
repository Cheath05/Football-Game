import { Alert, Button, Group, Modal, Stack, Text } from '@mantine/core'
import { useNavigate } from '@tanstack/react-router'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useUndoSim, useUndoState } from '../api/weekly'
import { UNDO_LOSES, undoPoint } from '../lib/weekly'

/** Undo last sim: the button, and the dialog that says when the game goes back to and what's lost.
 * After it, every page is fetched again and the player is taken Home. ``variant``: a quiet link
 * under a sim's summary, or a full button in Settings (with why it can't, when it can't).
 * ``onDone`` runs once it's undone (closing the summary). */
export default function UndoSim({ variant = 'button', onDone }: { variant?: 'button' | 'link'; onDone?: () => void }) {
  const state = useUndoState()
  const undo = useUndoSim()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const s = state.data
  if (!s) return null
  if (!s.available && variant === 'link') return null
  const point = undoPoint(s)
  const confirm = () =>
    void undo.mutateAsync().then(
      () => {
        setOpen(false)
        onDone?.()
        void navigate({ to: '/' }).then(undo.refresh)
      },
      () => undefined,
    )
  return (
    <>
      {variant === 'link' ? (
        <Button variant="subtle" color="gray" size="sm" className="cc-undo-link" onClick={() => setOpen(true)}>
          Undo this sim
        </Button>
      ) : (
        <Stack gap="xs">
          <Button variant="default" size="md" disabled={!s.available} onClick={() => setOpen(true)} style={{ alignSelf: 'flex-start' }}>
            Undo last sim
          </Button>
          <Text size="sm" c="dimmed">
            {s.available && point ? `Goes back to ${point}.` : s.reason ? `Not now: ${s.reason}.` : null}
          </Text>
        </Stack>
      )}
      <Modal opened={open} onClose={() => setOpen(false)} title="Undo the last sim?" centered>
        <Stack gap="md">
          {point && (
            <Text size="sm">
              The career goes back to <b>{point}</b>.
            </Text>
          )}
          <Text size="sm">{UNDO_LOSES}</Text>
          {undo.error && (
            <Alert color="red" variant="light">
              {errorText(undo.error)}
            </Alert>
          )}
          <Group justify="flex-end" gap="xs">
            <Button variant="default" size="md" onClick={() => setOpen(false)}>
              Keep it
            </Button>
            <Button color="red" size="md" loading={undo.isPending} onClick={confirm}>
              Undo sim
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  )
}
