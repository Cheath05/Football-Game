import { Alert, Button, Modal, Skeleton, Stack, Text, TextInput } from '@mantine/core'
import { useState, type ReactNode } from 'react'

import { errorText } from '../api/client'
import { useConferences, useNewCareer, useOpenings, useTeam } from '../api/hooks'
import type { CareerMode, TeamBrief } from '../api/types'
import { useDevice } from '../lib/device'
import { briefColors } from '../lib/games'
import { ratingColor } from '../lib/players'
import SearchBox from './SearchBox'
import TeamCrest from './TeamCrest'
import TeamList from './TeamList'

type Step = 'mode' | 'school' | 'coach' | 'start'
const STEPS: readonly Step[] = ['mode', 'school', 'coach', 'start']
const STEP_NAMES: Record<Step, string> = { mode: 'Mode', school: 'School', coach: 'Coach', start: 'Start' }

const MODES: { value: CareerMode; label: string; about: string }[] = [
  { value: 'classic', label: 'Classic', about: 'Take over any FBS program, from the blue bloods down.' },
  { value: 'coach', label: 'Coach career', about: 'Start at one of a few low-prestige openings and make your name.' },
]

/** A new career in an empty slot, a step at a time: the mode, the school, the coach's name, then
 * Start. Full screen on a phone; Back and Next stay at the foot. ``onStarted`` runs once the career
 * is loaded. */
export default function NewCareer({ slot, onClose, onStarted }: { slot: number | null; onClose: () => void; onStarted: () => void }) {
  const { phone, touch } = useDevice()
  const [step, setStep] = useState<Step>('mode')
  const [mode, setMode] = useState<CareerMode | null>(null)
  const [school, setSchool] = useState<string | null>(null)
  const [coach, setCoach] = useState('')
  const [query, setQuery] = useState('')
  const opened = slot !== null
  const conferences = useConferences()
  const openings = useOpenings(opened && mode === 'coach')
  const start = useNewCareer()
  const at = STEPS.indexOf(step)
  const name = coach.trim().replace(/\s+/g, ' ')
  const ready = step === 'mode' ? mode !== null : step === 'school' ? school !== null : step === 'coach' ? name.length >= 2 : true
  const opening = mode === 'coach' ? (openings.data?.openings.find((o) => o.key === school) ?? null) : null
  // A brief names its conference by key ("sun-belt"): shown by its short name ("Sun Belt").
  const conferenceName = (key: string) => conferences.data?.conferences.find((c) => c.key === key)?.short_name ?? key

  const close = () => {
    onClose()
    setStep('mode')
    setMode(null)
    setSchool(null)
    setCoach('')
    setQuery('')
    start.reset()
  }
  const next = () => {
    if (!ready) return
    if (step !== 'start') {
      setStep(STEPS[at + 1])
      return
    }
    if (slot === null || mode === null || school === null) return
    const request = mode === 'classic' ? { slot, mode, team: school, coach: name } : { slot, mode, team: null, coach: name, opening: school }
    void start.mutateAsync(request).then(() => {
      close()
      onStarted()
    }, () => undefined) // the error shows from the mutation's state
  }

  let content: ReactNode
  if (step === 'mode') {
    content = (
      <div className="cc-modes" role="radiogroup" aria-label="Mode">
        {MODES.map((m) => (
          <button
            key={m.value}
            type="button"
            role="radio"
            aria-checked={mode === m.value}
            className="cc-mode"
            data-active={mode === m.value || undefined}
            onClick={() => {
              if (mode !== m.value) setSchool(null)
              setMode(m.value)
            }}
          >
            <span className="cc-mode-title">{m.label}</span>
            <span className="cc-mode-about">{m.about}</span>
          </button>
        ))}
      </div>
    )
  } else if (step === 'school' && mode === 'classic') {
    content = conferences.error ? (
      <Alert color="red" variant="light">
        {errorText(conferences.error)}
      </Alert>
    ) : !conferences.data ? (
      <Skeleton h={400} />
    ) : (
      <TeamList conferences={conferences.data.conferences} levels={['FBS']} query={query} value={school} onPick={setSchool} />
    )
  } else if (step === 'school') {
    content = openings.error ? (
      <Alert color="red" variant="light">
        {errorText(openings.error)}
      </Alert>
    ) : !openings.data ? (
      <Skeleton h={300} />
    ) : (
      <Stack gap="sm" p="md">
        <Text size="sm" c="dimmed">
          These programs are looking for a head coach. Win, and bigger jobs will call.
        </Text>
        <div className="cc-openings" role="radiogroup" aria-label="Openings">
          {openings.data.openings.map((team) => (
            <Opening key={team.key} team={team} conference={conferenceName(team.conference)} active={team.key === school} onPick={() => setSchool(team.key)} />
          ))}
        </div>
      </Stack>
    )
  } else if (step === 'coach') {
    content = (
      <Stack p="md" gap="sm">
        <TextInput
          className="cc-input"
          size="md"
          label="Your name"
          description="The head coach: you."
          placeholder="Pat Smith"
          maxLength={40}
          autoComplete="off"
          value={coach}
          onChange={(e) => setCoach(e.currentTarget.value)}
          onKeyDown={(e) => e.key === 'Enter' && next()}
          data-autofocus={!touch || undefined}
        />
      </Stack>
    )
  } else {
    content = (
      <Stack p="md" gap="md">
        <div className="cc-new-summary">
          <span className="cc-label">
            Slot {slot} · {MODES.find((m) => m.value === mode)?.label}
          </span>
          {mode === 'classic' && school ? <PickedSchool team={school} /> : opening && <OpeningSummary team={opening} conference={conferenceName(opening.conference)} />}
          <Text fw={700}>Coach {name}</Text>
          <Text size="sm" c="dimmed">
            The career starts on July 1, before the season: the schedule is set and the preseason polls are out.
          </Text>
        </div>
        {start.error && (
          <Alert color="red" variant="light" title="The career couldn’t start">
            {errorText(start.error)}
          </Alert>
        )}
      </Stack>
    )
  }

  return (
    <Modal.Root opened={opened} onClose={close} fullScreen={phone} size="lg" yOffset="5dvh">
      <Modal.Overlay backgroundOpacity={0.6} blur={2} />
      <Modal.Content className="cc-picker cc-new">
        <Modal.Header className="cc-picker-head">
          <Modal.Title className="cc-picker-title">New career</Modal.Title>
          <Modal.CloseButton aria-label="Close" size="lg" />
          <div className="cc-new-steps">
            <span>
              Step {at + 1} of {STEPS.length} · {step === 'school' && mode === 'coach' ? 'Opening' : STEP_NAMES[step]}
            </span>
            <span className="cc-new-dots" aria-hidden="true">
              {STEPS.map((s, i) => (
                <span key={s} data-done={i <= at || undefined} />
              ))}
            </span>
          </div>
          {step === 'school' && mode === 'classic' && (
            <div className="cc-picker-search">
              <SearchBox label="Search teams" value={query} onChange={setQuery} autoFocus={!touch} />
            </div>
          )}
        </Modal.Header>
        <Modal.Body className="cc-new-body">{content}</Modal.Body>
        <div className="cc-new-foot">
          {at > 0 ? (
            <Button variant="default" size="md" onClick={() => setStep(STEPS[at - 1])} disabled={start.isPending}>
              Back
            </Button>
          ) : (
            <span />
          )}
          <Button size="md" onClick={next} disabled={!ready} loading={start.isPending}>
            {step === 'start' ? 'Start career' : 'Next'}
          </Button>
        </div>
      </Modal.Content>
    </Modal.Root>
  )
}

function Opening({ team, conference, active, onPick }: { team: TeamBrief; conference: string; active: boolean; onPick: () => void }) {
  return (
    <button type="button" role="radio" aria-checked={active} className="cc-team-row cc-pick-option cc-opening" data-active={active || undefined} onClick={onPick} aria-label={`${team.school} ${team.nickname}`}>
      <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={40} />
      <span className="cc-team-row-name">
        <span className="cc-team-row-school">{team.school}</span>
        <span className="cc-team-row-nickname">
          {team.nickname} · {conference}
        </span>
      </span>
      <Figures overall={team.overall} prestige={team.prestige} />
    </button>
  )
}

/** A team's overall rating and its prestige, labelled. */
function Figures({ overall, prestige }: { overall: number | null; prestige: number | null }) {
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

function OpeningSummary({ team, conference }: { team: TeamBrief; conference: string }) {
  return (
    <div className="cc-new-school">
      <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={56} />
      <div className="cc-new-school-text">
        <span className="cc-new-school-name">{team.school}</span>
        <span className="cc-dim">
          {team.nickname} · {conference}
        </span>
      </div>
      <Figures overall={team.overall} prestige={team.prestige} />
    </div>
  )
}

/** The Classic school picked: its rating and prestige from its page. */
function PickedSchool({ team: key }: { team: string }) {
  const team = useTeam(key)
  const t = team.data
  if (!t) return <Skeleton h={64} />
  return (
    <div className="cc-new-school">
      <TeamCrest abbr={t.abbr} colors={t.colors} size={56} />
      <div className="cc-new-school-text">
        <span className="cc-new-school-name">{t.school}</span>
        <span className="cc-dim">
          {t.nickname}
          {t.conference && ` · ${t.conference.short_name}`}
        </span>
      </div>
      <Figures overall={t.rating?.overall ?? null} prestige={t.prestige} />
    </div>
  )
}
