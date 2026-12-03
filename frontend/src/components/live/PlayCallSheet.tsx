import { Button, Drawer, Modal, NativeSelect, Stack, Text } from '@mantine/core'
import { useMemo, useState } from 'react'

import type { DefenseCall, LiveClientMessage, LiveDecision, NamedKey, OffenseCall, PlaybookEntry } from '../../api/types'
import { useDevice } from '../../lib/device'
import { ordinal } from '../../lib/gameReport'
import Segmented from '../Segmented'

const TAGS = ['ALL', 'RUN', 'PASS', 'RPO', 'PA', 'SCREEN', 'SHOT'] as const
type TagFilter = (typeof TAGS)[number]

const CHOICE_NAMES: Record<string, string> = { go: 'Go for it', punt: 'Punt', fg: 'Field goal', kick: 'Kick', two: 'Go for two', deep: 'Deep', onside: 'Onside' }

const sameOffense = (a: OffenseCall | null, b: OffenseCall) => !!a && a.play === b.play && a.formation === b.formation

/** The calls the user owes for the coming snap (``decision.need``): a 4th-down, try or kickoff
 * choice; the offense's play (the coordinator's suggestions first, then the playbook by formation,
 * filtered by tag); the defense's front, coverage and blitz. A sheet from the bottom on a phone. */
export default function PlayCallSheet({ decision, onAnswer }: { decision: LiveDecision | null; onAnswer: (calls: LiveClientMessage[]) => void }) {
  const { phone } = useDevice()
  const title = decision ? sheetTitle(decision) : ''
  const body = decision ? <SheetBody key={decision.snap} decision={decision} onAnswer={onAnswer} /> : null
  if (phone) {
    return (
      <Drawer
        opened={decision !== null}
        onClose={() => onAnswer([])}
        position="bottom"
        size="auto"
        title={title}
        radius="lg"
        closeButtonProps={{ 'aria-label': 'Let the AI call it' }}
        classNames={{ content: 'cc-sheet', header: 'cc-sheet-head', title: 'cc-sheet-title', body: 'cc-sheet-body' }}
      >
        {body}
      </Drawer>
    )
  }
  return (
    <Modal opened={decision !== null} onClose={() => onAnswer([])} title={title} size="lg" closeButtonProps={{ 'aria-label': 'Let the AI call it' }}>
      {body}
    </Modal>
  )
}

function sheetTitle(d: LiveDecision): string {
  if (d.need.includes('kickoff')) return 'Kickoff'
  if (d.need.includes('try')) return 'The try'
  const situation = d.down ? `${ordinal(d.down)} & ${d.distance !== null && d.distance !== undefined && d.yardline !== undefined && d.distance >= 100 - d.yardline ? 'Goal' : d.distance}` : null
  const side = d.need.includes('offense') || d.need.includes('fourth') ? 'Your offense' : 'Your defense'
  return [side, situation, d.ball_on].filter(Boolean).join(' · ')
}

function SheetBody({ decision: d, onAnswer }: { decision: LiveDecision; onAnswer: (calls: LiveClientMessage[]) => void }) {
  const choiceKind = d.need.includes('kickoff') ? 'kickoff' : d.need.includes('try') ? 'try' : d.need.includes('fourth') ? 'fourth' : null
  const [choice, setChoice] = useState<string | null>(choiceKind ? (d.suggested?.choice ?? d.options?.[0] ?? null) : null)
  const offenseOpen = d.need.includes('offense') && (choiceKind !== 'fourth' || choice === 'go')
  const [offense, setOffense] = useState<OffenseCall | null>(d.offense?.suggested ?? null)
  const [tag, setTag] = useState<TagFilter>('ALL')
  const [defense, setDefense] = useState<DefenseCall | null>(d.defense?.suggested ?? null)

  const suggestions = useMemo(() => (d.offense ? [d.offense.suggested, ...d.offense.top] : []), [d.offense])
  const byFormation = useMemo(() => {
    const groups = new Map<string, { name: string; plays: (OffenseCall & { tags: string[] })[] }>()
    for (const call of (d.offense?.playbook ?? []).map(asCall)) {
      if (tag !== 'ALL' && !call.tags.includes(tag)) continue
      const group = groups.get(call.formation) ?? { name: call.formation_name, plays: [] }
      group.plays.push(call)
      groups.set(call.formation, group)
    }
    return [...groups.values()]
  }, [d.offense, tag])
  const menu = useMemo(() => defenseMenu(d), [d])

  const submit = () => {
    const calls: LiveClientMessage[] = []
    if (choiceKind && choice) calls.push({ type: 'choice', kind: choiceKind, choice })
    const call: Extract<LiveClientMessage, { type: 'call' }> = { type: 'call' }
    if (offenseOpen && offense) call.offense = { play: offense.play, formation: offense.formation }
    if (d.need.includes('defense') && defense) call.defense = { front: defense.front, coverage: defense.coverage, blitz: defense.blitz }
    if (call.offense || call.defense) calls.push(call)
    onAnswer(calls)
  }

  return (
    <Stack gap="md" className="cc-call">
      {choiceKind && (
        <section aria-label="Choice" className="cc-call-section">
          <div className="cc-call-choices" role="radiogroup" aria-label={choiceKind === 'fourth' ? 'Fourth down' : choiceKind === 'try' ? 'The try' : 'Kickoff'}>
            {(d.options ?? []).map((option) => (
              <button key={option} type="button" role="radio" aria-checked={choice === option} className="cc-call-option" data-active={choice === option || undefined} onClick={() => setChoice(option)}>
                {CHOICE_NAMES[option] ?? option}
                {d.suggested?.choice === option && <span className="cc-call-hint">Suggested</span>}
              </button>
            ))}
          </div>
        </section>
      )}
      {offenseOpen && d.offense && (
        <section aria-labelledby="call-oc" className="cc-call-section">
          <h3 className="cc-summary-title" id="call-oc">
            OC suggests
          </h3>
          <div className="cc-call-plays">
            {suggestions.map((call, i) => (
              <PlayButton key={`${call.formation}/${call.play}`} call={call} picked={sameOffense(offense, call)} top={i === 0} onPick={() => setOffense(call)} />
            ))}
          </div>
          {d.offense.playbook && d.offense.playbook.length > 0 && (
            <>
              <h3 className="cc-summary-title">Playbook</h3>
              <Segmented label="Play type" variant="chips" options={TAGS.map((t) => ({ value: t, label: t === 'ALL' ? 'All' : t }))} value={tag} onChange={setTag} />
              {byFormation.map((group) => (
                <div key={group.name} className="cc-call-formation">
                  <div className="cc-label">{group.name}</div>
                  <div className="cc-call-plays">
                    {group.plays.map((call) => (
                      <PlayButton key={call.play} call={call} picked={sameOffense(offense, call)} onPick={() => setOffense(call)} />
                    ))}
                  </div>
                </div>
              ))}
              {byFormation.length === 0 && <Text size="sm" c="dimmed">No {tag} plays in this playbook.</Text>}
            </>
          )}
        </section>
      )}
      {d.need.includes('defense') && d.defense && defense && (
        <section aria-labelledby="call-dc" className="cc-call-section">
          <h3 className="cc-summary-title" id="call-dc">
            Defense
          </h3>
          <button type="button" className="cc-call-play" data-active={defense === d.defense.suggested || undefined} onClick={() => setDefense(d.defense!.suggested)}>
            <span className="cc-call-play-name">DC suggests: {d.defense.suggested.front_name}, {d.defense.suggested.coverage_name}</span>
            <span className="cc-call-play-tag">{d.defense.suggested.blitz_name}</span>
          </button>
          <div className="cc-call-defense">
            <DefenseSelect label="Front" options={menu.fronts} value={defense.front} onChange={(front, name) => setDefense({ ...defense, front, front_name: name })} />
            <DefenseSelect label="Coverage" options={menu.coverages} value={defense.coverage} onChange={(coverage, name) => setDefense({ ...defense, coverage, coverage_name: name })} />
            <DefenseSelect label="Blitz" options={menu.blitzes} value={defense.blitz} onChange={(blitz, name) => setDefense({ ...defense, blitz, blitz_name: name })} />
          </div>
        </section>
      )}
      <div className="cc-call-foot">
        <Button variant="default" size="md" onClick={() => onAnswer([])}>
          AI call
        </Button>
        <Button size="md" onClick={submit}>
          Snap it
        </Button>
      </div>
    </Stack>
  )
}

function PlayButton({ call, picked, top = false, onPick }: { call: OffenseCall; picked: boolean; top?: boolean; onPick: () => void }) {
  return (
    <button type="button" className="cc-call-play" data-active={picked || undefined} aria-pressed={picked} onClick={onPick}>
      <span className="cc-call-play-name">
        {call.play_name}
        {top && <span className="cc-call-hint">Top pick</span>}
      </span>
      <span className="cc-call-play-tag">
        {call.formation_name} · {call.tag}
      </span>
    </button>
  )
}

/** What the defense can call: the server's menu, or else what the suggestions name. */
function defenseMenu(d: LiveDecision): { fronts: NamedKey[]; coverages: NamedKey[]; blitzes: NamedKey[] } {
  if (d.defense?.options) return d.defense.options
  const calls = d.defense ? [d.defense.suggested, ...d.defense.top] : []
  const unique = (pairs: NamedKey[]) => pairs.filter((p, i) => pairs.findIndex((q) => q.key === p.key) === i)
  return {
    fronts: unique(calls.map((c) => ({ key: c.front, name: c.front_name }))),
    coverages: unique(calls.map((c) => ({ key: c.coverage, name: c.coverage_name }))),
    blitzes: unique(calls.map((c) => ({ key: c.blitz, name: c.blitz_name }))),
  }
}

function DefenseSelect({ label, options, value, onChange }: { label: string; options: NamedKey[]; value: string; onChange: (key: string, name: string) => void }) {
  return (
    <NativeSelect
      className="cc-select"
      size="md"
      label={label}
      value={value}
      data={options.map((o) => ({ value: o.key, label: o.name }))}
      onChange={(e) => {
        const key = e.currentTarget.value
        onChange(key, options.find((o) => o.key === key)?.name ?? key)
      }}
    />
  )
}

/** A playbook entry as a call: its key and name as the play's, its first tag as the play's type. */
function asCall(entry: PlaybookEntry): OffenseCall & { tags: string[] } {
  const tag = (TAGS.find((t) => entry.tags.includes(t)) ?? 'PASS') as OffenseCall['tag']
  return { play: entry.key, formation: entry.formation, play_name: entry.name, formation_name: entry.formation_name, tag, tags: entry.tags }
}
