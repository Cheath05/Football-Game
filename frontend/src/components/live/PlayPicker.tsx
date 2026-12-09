import { Button, NativeSelect, Text } from '@mantine/core'
import { useMemo, useState } from 'react'

import type { DefenseCall, LiveClientMessage, LiveDecision, NamedKey, OffenseCall } from '../../api/types'
import { type OffenseDiagrams, useDefensePicture, useOffenseDiagrams } from '../../api/liveDiagrams'
import { DEFENSE_INTENTS, OFFENSE_INTENTS, reasonFor } from '../../lib/live/calls'
import Segmented from '../Segmented'
import { DefenseDiagram, OffenseDiagram } from './PlayDiagram'

// The play-call picker (docs/LIVE.md, "Play-call sheet"): picture cards for every call. Simple
// mode (the default) asks what you want to do: run inside, a deep shot, stop the run, blitz, each
// card showing what the OC or DC would call for it now. "All plays" shows the coordinator's top
// picks with a reason, then the whole playbook by formation (offense), or any front, coverage and
// blitz (defense). A card opens a bigger picture with "Call it". 4th-down, try and kickoff choices
// come first, with small icons.

const TAGS = ['ALL', 'RUN', 'PASS', 'RPO', 'PA', 'SCREEN', 'SHOT'] as const
type TagFilter = (typeof TAGS)[number]

const CHOICES: Record<string, { name: string; about: string }> = {
  go: { name: 'Go for it', about: 'Run a play for the first down.' },
  punt: { name: 'Punt', about: 'Kick it away and pin them back.' },
  fg: { name: 'Field goal', about: 'Kick for three points.' },
  kick: { name: 'Kick the PAT', about: 'One point, almost certain.' },
  two: { name: 'Go for two', about: 'Two points from the 3.' },
  deep: { name: 'Kick deep', about: 'A normal kickoff.' },
  onside: { name: 'Onside kick', about: 'A short kick to get it back.' },
}

type Detail = { kind: 'offense'; call: OffenseCall; reason?: string } | { kind: 'defense'; call: DefenseCall }

const sameOffense = (a: OffenseCall | null | undefined, b: OffenseCall) => !!a && a.play === b.play && a.formation === b.formation
const sameDefense = (a: DefenseCall | null | undefined, b: DefenseCall) => !!a && a.front === b.front && a.coverage === b.coverage && a.blitz === b.blitz

function ChoiceIcon({ choice }: { choice: string }) {
  const common = { width: 26, height: 26, viewBox: '0 0 24 24', 'aria-hidden': true as const, className: 'cc-call-icon' }
  switch (choice) {
    case 'go':
      return <svg {...common}><path d="M5 19 L12 5 L19 19" /><path d="M12 5 V21" /></svg>
    case 'punt':
    case 'deep':
      return <svg {...common}><path d="M3 20 Q12 -2 21 20" /><ellipse cx="12" cy="9" rx="3" ry="1.8" /></svg>
    case 'fg':
    case 'kick':
      return <svg {...common}><path d="M6 3 V12 H18 V3" /><path d="M12 12 V21" /></svg>
    case 'two':
      return <svg {...common}><text x="4" y="18" fontSize="15" fontWeight="800">2</text><path d="M15 6 H21 M18 3 V9" /></svg>
    case 'onside':
      return <svg {...common}><path d="M3 20 Q8 14 12 18 T21 16" /><ellipse cx="12" cy="18" rx="2.6" ry="1.6" /></svg>
    default:
      return null
  }
}

export interface PickerProps {
  decision: LiveDecision
  liveId: string
  offenseBook: string | null
  onAnswer: (calls: LiveClientMessage[]) => void
  clock?: SheetClock
}

/** The play clock at the top of the sheet (docs/LIVE.md, "Clocks") and the Timeout button. */
export interface SheetClock {
  play: number | null // seconds left (null: none to show)
  frozen: boolean // a timeout stopped it
  realtime: boolean // it runs while you choose
  timeouts: number // yours left
  canTimeout: boolean
  onTimeout: () => void
}

function ClockBar({ clock }: { clock: SheetClock }) {
  const left = clock.play === null ? null : Math.max(0, Math.ceil(clock.play - 1e-6))
  const state = clock.frozen ? 'Clock stopped' : clock.realtime ? 'Running' : 'Waits for you'
  return (
    <div className="cc-call-clock" role="group" aria-label="Clock">
      {left !== null && (
        <span className="cc-call-playclock" data-low={(clock.realtime && left <= 10) || undefined} data-frozen={clock.frozen || undefined}>
          <span className="cc-call-playclock-label">Play clock</span>
          <span className="cc-call-playclock-n" data-testid="sheet-play-clock">
            {left}
          </span>
        </span>
      )}
      <span className="cc-call-clock-state">{state}</span>
      <Button size="md" variant="default" disabled={!clock.canTimeout || clock.timeouts === 0} onClick={clock.onTimeout}>
        Timeout ({clock.timeouts})
      </Button>
    </div>
  )
}

export default function PlayPicker({ decision: d, liveId, offenseBook, onAnswer, clock }: PickerProps) {
  const choiceKind = d.need.includes('kickoff') ? 'kickoff' : d.need.includes('try') ? 'try' : d.need.includes('fourth') ? 'fourth' : null
  const [choice, setChoice] = useState<string | null>(choiceKind ? (d.suggested?.choice ?? d.options?.[0] ?? null) : null)
  const offenseOpen = d.need.includes('offense') && !!d.offense && (choiceKind !== 'fourth' || choice === 'go')
  const defenseOpen = d.need.includes('defense') && !!d.defense
  const [simple, setSimple] = useState(true)
  const [detail, setDetail] = useState<Detail | null>(null)
  const diagrams = useOffenseDiagrams(offenseOpen ? offenseBook : null)

  const submit = (offense?: OffenseCall, defense?: DefenseCall) => {
    const calls: LiveClientMessage[] = []
    if (choiceKind && choice) calls.push({ type: 'choice', kind: choiceKind, choice })
    const call: Extract<LiveClientMessage, { type: 'call' }> = { type: 'call' }
    if (offenseOpen && offense) call.offense = { play: offense.play, formation: offense.formation }
    if (defenseOpen && defense) call.defense = { front: defense.front, coverage: defense.coverage, blitz: defense.blitz }
    if (call.offense || call.defense) calls.push(call)
    onAnswer(calls)
  }

  if (detail) {
    return (
      <div className="cc-call cc-call-detail">
        {clock && <ClockBar clock={clock} />}
        {detail.kind === 'offense' ? (
          <OffenseDetail call={detail.call} reason={detail.reason} diagrams={diagrams.data} />
        ) : (
          <DefenseDetail call={detail.call} liveId={liveId} />
        )}
        <div className="cc-call-foot">
          <Button variant="default" size="md" onClick={() => setDetail(null)}>
            Back
          </Button>
          <Button size="md" onClick={() => (detail.kind === 'offense' ? submit(detail.call) : submit(undefined, detail.call))}>
            Call it
          </Button>
        </div>
      </div>
    )
  }

  return (
    <div className="cc-call">
      {clock && <ClockBar clock={clock} />}
      {choiceKind && (
        <section aria-label="Choice" className="cc-call-section">
          <div className="cc-call-choices" role="radiogroup" aria-label={choiceKind === 'fourth' ? 'Fourth down' : choiceKind === 'try' ? 'The try' : 'Kickoff'}>
            {(d.options ?? []).map((option) => (
              <button key={option} type="button" role="radio" aria-checked={choice === option} className="cc-call-option" data-active={choice === option || undefined} onClick={() => setChoice(option)}>
                <span className="cc-call-option-head">
                  <ChoiceIcon choice={option} />
                  {CHOICES[option]?.name ?? option}
                </span>
                <span className="cc-call-play-tag">
                  {CHOICES[option]?.about}
                  {d.suggested?.choice === option && <span className="cc-call-hint">Suggested</span>}
                </span>
              </button>
            ))}
          </div>
        </section>
      )}
      {(offenseOpen || defenseOpen) && (
        <Segmented label="Show" grow options={[{ value: 'simple', label: 'Simple' }, { value: 'all', label: offenseOpen ? 'All plays' : 'All calls' }]} value={simple ? 'simple' : 'all'} onChange={(v) => setSimple(v === 'simple')} />
      )}
      {offenseOpen && d.offense && (simple ? <OffenseSimple d={d} diagrams={diagrams.data} onOpen={setDetail} /> : <OffenseAll d={d} diagrams={diagrams.data} onOpen={setDetail} />)}
      {defenseOpen && d.defense && (simple ? <DefenseSimple d={d} onOpen={setDetail} /> : <DefenseAll d={d} onOpen={setDetail} />)}
      <div className="cc-call-foot">
        <Button variant="default" size="md" onClick={() => onAnswer([])}>
          AI call
        </Button>
        {(choiceKind || (!offenseOpen && !defenseOpen)) && (
          <Button size="md" onClick={() => submit()}>
            Snap it
          </Button>
        )}
      </div>
    </div>
  )
}

function OffenseCard({ call, diagrams, title, note, onOpen, picked }: { call: OffenseCall; diagrams?: OffenseDiagrams; title: string; note?: string; onOpen: () => void; picked?: boolean }) {
  const formation = diagrams?.formations[call.formation]
  const diagram = diagrams?.diagrams.find((x) => x.play === call.play && x.formation === call.formation)
  return (
    <button type="button" className="cc-call-card" data-active={picked || undefined} onClick={onOpen} aria-label={`${title}: ${call.play_name}, ${call.formation_name}`}>
      {formation && diagram ? <OffenseDiagram formation={formation} diagram={diagram} label={`${call.play_name} from ${call.formation_name}`} /> : <span className="cc-diagram cc-diagram-empty" />}
      <span className="cc-call-card-title">{title}</span>
      <span className="cc-call-play-tag">{note ?? `${call.play_name} · ${call.formation_name}`}</span>
    </button>
  )
}

function OffenseSimple({ d, diagrams, onOpen }: { d: LiveDecision; diagrams?: OffenseDiagrams; onOpen: (detail: Detail) => void }) {
  const intents = d.offense?.intents ?? {}
  const shown = OFFENSE_INTENTS.filter((i) => intents[i.key])
  return (
    <section aria-label="What do you want to do?" className="cc-call-section">
      <div className="cc-call-grid">
        {shown.map((i) => {
          const call = intents[i.key]!
          return <OffenseCard key={i.key} call={call} diagrams={diagrams} title={i.label} note={call.play_name} onOpen={() => onOpen({ kind: 'offense', call })} picked={sameOffense(d.offense?.suggested, call)} />
        })}
      </div>
      {shown.length === 0 && <Text size="sm" c="dimmed">No calls to show.</Text>}
    </section>
  )
}

function OffenseAll({ d, diagrams, onOpen }: { d: LiveDecision; diagrams?: OffenseDiagrams; onOpen: (detail: Detail) => void }) {
  const [tag, setTag] = useState<TagFilter>('ALL')
  const top = useMemo(() => {
    const calls = d.offense ? [d.offense.suggested, ...d.offense.top] : []
    return calls.filter((c, i) => calls.findIndex((x) => sameOffense(x, c)) === i).slice(0, 3)
  }, [d.offense])
  const groups = useMemo(() => {
    const out = new Map<string, { name: string; calls: OffenseCall[] }>()
    for (const entry of d.offense?.playbook ?? []) {
      if (tag !== 'ALL' && !entry.tags.includes(tag)) continue
      const group = out.get(entry.formation) ?? { name: entry.formation_name, calls: [] }
      group.calls.push({ play: entry.key, formation: entry.formation, play_name: entry.name, formation_name: entry.formation_name, tag: (entry.tags[0] ?? 'PASS') as OffenseCall['tag'] })
      out.set(entry.formation, group)
    }
    return [...out.values()]
  }, [d.offense, tag])
  return (
    <>
      <section aria-labelledby="call-oc" className="cc-call-section">
        <h3 className="cc-summary-title" id="call-oc">
          OC suggests
        </h3>
        <div className="cc-call-grid">
          {top.map((call, i) => {
            const info = diagrams?.plays[call.play]
            const reason = reasonFor(d, info?.intent, info?.good ?? [])
            return <OffenseCard key={`${call.formation}/${call.play}`} call={call} diagrams={diagrams} title={i === 0 ? `${call.play_name} · top pick` : call.play_name} note={reason} onOpen={() => onOpen({ kind: 'offense', call, reason })} />
          })}
        </div>
      </section>
      <section aria-label="Playbook" className="cc-call-section">
        <h3 className="cc-summary-title">Playbook</h3>
        <Segmented label="Play type" variant="chips" options={TAGS.map((t) => ({ value: t, label: t === 'ALL' ? 'All' : t }))} value={tag} onChange={setTag} />
        {groups.map((group) => (
          <div key={group.name} className="cc-call-formation">
            <div className="cc-label">{group.name}</div>
            <div className="cc-call-grid">
              {group.calls.map((call) => (
                <OffenseCard key={call.play} call={call} diagrams={diagrams} title={call.play_name} note={diagrams?.plays[call.play]?.tag ?? call.tag} onOpen={() => onOpen({ kind: 'offense', call })} />
              ))}
            </div>
          </div>
        ))}
        {groups.length === 0 && <Text size="sm" c="dimmed">No {tag} plays in this playbook.</Text>}
      </section>
    </>
  )
}

function OffenseDetail({ call, reason, diagrams }: { call: OffenseCall; reason?: string; diagrams?: OffenseDiagrams }) {
  const formation = diagrams?.formations[call.formation]
  const diagram = diagrams?.diagrams.find((x) => x.play === call.play && x.formation === call.formation)
  const info = diagrams?.plays[call.play]
  return (
    <section className="cc-call-section" aria-label={call.play_name}>
      <h3 className="cc-call-detail-title">{call.play_name}</h3>
      <Text size="sm" c="dimmed">
        {call.formation_name} · {info?.tag ?? call.tag}
      </Text>
      {formation && diagram && <OffenseDiagram formation={formation} diagram={diagram} label={`${call.play_name} from ${call.formation_name}`} size="big" />}
      {info && <Text size="sm">{info.text}</Text>}
      {info && info.good.length > 0 && <Text size="sm" c="dimmed">Good against {info.good.join(' and ')}.</Text>}
      {reason && <Text size="sm" className="cc-call-reason">OC: {reason}.</Text>}
    </section>
  )
}

function defenseTitle(c: DefenseCall) {
  return `${c.front_name}, ${c.coverage_name}${c.blitz_name && !/^(none|no blitz|base)/i.test(c.blitz_name) ? `, ${c.blitz_name}` : ''}`
}

function DefenseCard({ call, title, onOpen, picked }: { call: DefenseCall; title: string; onOpen: () => void; picked?: boolean }) {
  return (
    <button type="button" className="cc-call-card" data-active={picked || undefined} onClick={onOpen} aria-label={`${title}: ${defenseTitle(call)}`}>
      {call.picture ? <DefenseDiagram picture={call.picture} label={defenseTitle(call)} /> : <span className="cc-diagram cc-diagram-empty" />}
      <span className="cc-call-card-title">{title}</span>
      <span className="cc-call-play-tag">{call.picture ? plainWords(call.picture.words) : defenseTitle(call)}</span>
    </button>
  )
}

/** "Safe: two deep safeties …" without its label (the card's title says it). */
function plainWords(words: string) {
  const rest = words.replace(/^[^:]+:\s*/, '')
  return rest.charAt(0).toUpperCase() + rest.slice(1)
}

function DefenseSimple({ d, onOpen }: { d: LiveDecision; onOpen: (detail: Detail) => void }) {
  const intents = d.defense?.intents ?? {}
  return (
    <section aria-label="What do you want to stop?" className="cc-call-section">
      <div className="cc-call-grid">
        {DEFENSE_INTENTS.filter((i) => intents[i.key]).map((i) => {
          const call = intents[i.key]!
          return <DefenseCard key={i.key} call={call} title={i.label} onOpen={() => onOpen({ kind: 'defense', call })} picked={sameDefense(d.defense?.suggested, call)} />
        })}
      </div>
    </section>
  )
}

function DefenseAll({ d, onOpen }: { d: LiveDecision; onOpen: (detail: Detail) => void }) {
  const suggested = d.defense!.suggested
  const others = d.defense!.top.filter((c) => !sameDefense(c, suggested)).slice(0, 3)
  const menu = defenseMenu(d)
  const [own, setOwn] = useState<DefenseCall>(suggested)
  return (
    <>
      <section aria-labelledby="call-dc" className="cc-call-section">
        <h3 className="cc-summary-title" id="call-dc">
          DC suggests
        </h3>
        <div className="cc-call-grid">
          <DefenseCard call={suggested} title="DC's call" onOpen={() => onOpen({ kind: 'defense', call: suggested })} />
          {others.map((call) => (
            <DefenseCard key={`${call.front}/${call.coverage}/${call.blitz}`} call={call} title={call.coverage_name} onOpen={() => onOpen({ kind: 'defense', call })} />
          ))}
        </div>
      </section>
      <section aria-label="Your own call" className="cc-call-section">
        <h3 className="cc-summary-title">Your own call</h3>
        <div className="cc-call-defense">
          <DefenseSelect label="Front" options={menu.fronts} value={own.front} onChange={(front, name) => setOwn({ ...own, front, front_name: name, picture: undefined })} />
          <DefenseSelect label="Coverage" options={menu.coverages} value={own.coverage} onChange={(coverage, name) => setOwn({ ...own, coverage, coverage_name: name, picture: undefined })} />
          <DefenseSelect label="Blitz" options={menu.blitzes} value={own.blitz} onChange={(blitz, name) => setOwn({ ...own, blitz, blitz_name: name, picture: undefined })} />
        </div>
        <Button variant="light" size="md" onClick={() => onOpen({ kind: 'defense', call: own })}>
          See it
        </Button>
      </section>
    </>
  )
}

function DefenseDetail({ call, liveId }: { call: DefenseCall; liveId: string }) {
  const fetched = useDefensePicture(liveId, call.picture ? null : call)
  const picture = call.picture ?? fetched.data
  return (
    <section className="cc-call-section" aria-label={defenseTitle(call)}>
      <h3 className="cc-call-detail-title">{defenseTitle(call)}</h3>
      {picture ? <DefenseDiagram picture={picture} label={defenseTitle(call)} size="big" /> : <span className="cc-diagram cc-diagram-empty" data-size="big" />}
      {picture && <Text size="sm">{picture.words}</Text>}
    </section>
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
