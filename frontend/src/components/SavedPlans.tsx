// Adapted from footsim frontend/src/components/SavedTactics.tsx @124b08b
import { Alert, Button, Modal, Text, TextInput } from '@mantine/core'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useDeletePlan, useLoadPlan, useSavePlan, useSavedPlans, type SavedPlan } from '../api/manage'
import type { SchemeOut } from '../api/types'
import { shortDate } from '../lib/recruiting'
import Toggle from './Toggle'

const MAX_NAME = 40 // management.yaml's saved_plans.name_length

/** The user's saved game plans on the Playbook page: save the playbooks and sliders now under a
 * name (and the depth chart too, if asked), load one back, or delete one. A list in a window, each
 * row with its own 44 px buttons, so it works the same on a phone. */
export default function SavedPlans({ scheme }: { scheme: SchemeOut }) {
  const plans = useSavedPlans()
  const save = useSavePlan()
  const load = useLoadPlan()
  const remove = useDeletePlan()
  const [open, setOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const [name, setName] = useState('')
  const [withDepth, setWithDepth] = useState(false)
  const [deleting, setDeleting] = useState<number | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const list = plans.data ?? []
  const book = (side: 'offense' | 'defense', key: string) => scheme.catalog[side].find((b) => b.key === key)?.name ?? key
  const trimmed = name.trim().replace(/\s+/g, ' ')

  const onSave = () =>
    void save.mutateAsync({ name: trimmed, with_depth: withDepth }).then(
      () => {
        setSaving(false)
        setNotice(`Saved “${trimmed}”.`)
      },
      () => undefined,
    )
  const onLoad = (p: SavedPlan) =>
    void load.mutateAsync(p.id).then(
      (out) => {
        setOpen(false)
        const left = out.dropped ? ` ${out.dropped === 1 ? 'One player' : `${out.dropped} players`} in its depth chart ${out.dropped === 1 ? 'has' : 'have'} left: the chart is filled in behind the rest.` : ''
        setNotice(`Loaded “${p.name}”.${left}`)
      },
      () => undefined,
    )

  return (
    <div className="cc-plans">
      <Button
        variant="default"
        onClick={() => {
          setDeleting(null)
          load.reset()
          setOpen(true)
        }}
      >
        Saved plans{list.length ? ` (${list.length})` : ''}
      </Button>
      {notice && (
        <Text size="sm" c="dimmed" role="status" className="cc-plans-notice">
          {notice}
        </Text>
      )}
      <Modal opened={open} onClose={() => setOpen(false)} title="Saved game plans" centered>
        <div className="cc-confirm">
          <Button
            onClick={() => {
              setName('')
              setWithDepth(false)
              save.reset()
              setOpen(false)
              setSaving(true)
            }}
          >
            Save this plan…
          </Button>
          {load.error && (
            <Alert color="red" variant="light" role="alert">
              {errorText(load.error)}
            </Alert>
          )}
          {list.length === 0 ? (
            <Text size="sm" c="dimmed">
              No saved plans yet. Save the playbooks and sliders you have now to bring them back later: for a big game, or a rival.
            </Text>
          ) : (
            <ul className="cc-plans-list" aria-label="Saved game plans">
              {list.map((p) => (
                <li key={p.id} className="cc-plans-row">
                  <div className="cc-plans-what">
                    <span className="cc-plans-name">{p.name}</span>
                    <span className="cc-staff-sub">
                      {book('offense', p.offense)} · {book('defense', p.defense)}
                      {p.sliders ? ` · ${p.sliders} ${p.sliders === 1 ? 'slider' : 'sliders'} set` : ''}
                      {p.with_depth ? ' · with depth chart' : ''} · {shortDate(p.saved)}
                    </span>
                  </div>
                  <div className="cc-plans-act">
                    <Button size="sm" loading={load.isPending && load.variables === p.id} onClick={() => onLoad(p)} aria-label={`Load ${p.name}`}>
                      Load
                    </Button>
                    {deleting === p.id ? (
                      <Button size="sm" color="red" onClick={() => void remove.mutateAsync(p.id).then(() => setDeleting(null))} aria-label={`Delete ${p.name} for good`}>
                        Delete it
                      </Button>
                    ) : (
                      <Button size="sm" variant="subtle" color="gray" onClick={() => setDeleting(p.id)} aria-label={`Delete ${p.name}`}>
                        Delete
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Modal>
      <Modal opened={saving} onClose={() => setSaving(false)} title="Save this game plan" centered>
        <div className="cc-confirm">
          <TextInput
            className="cc-input"
            label="Name"
            placeholder="e.g. Rivalry week, Protect the lead"
            size="md"
            value={name}
            maxLength={MAX_NAME}
            onChange={(e) => setName(e.currentTarget.value)}
            data-autofocus
            onKeyDown={(e) => e.key === 'Enter' && trimmed && onSave()}
          />
          <Toggle label="Save the depth chart too" description="Otherwise loading it keeps your depth chart as it is then." checked={withDepth} onChange={setWithDepth} />
          {list.some((p) => p.name === trimmed) && (
            <Text size="sm" c="orange">
              This replaces the plan saved as “{trimmed}”.
            </Text>
          )}
          {save.error && (
            <Alert color="red" variant="light" role="alert">
              {errorText(save.error)}
            </Alert>
          )}
          <div className="cc-game-buttons">
            <Button disabled={!trimmed} loading={save.isPending} onClick={onSave}>
              Save
            </Button>
            <Button variant="default" onClick={() => setSaving(false)}>
              Cancel
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
