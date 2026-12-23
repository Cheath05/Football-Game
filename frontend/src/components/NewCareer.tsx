import { Alert, Button, Modal, Skeleton, Stack, Text, TextInput } from '@mantine/core'
import { useState, type ReactNode } from 'react'

import { errorText } from '../api/client'
import { useConferences, useNewCareer, useOpenings, useStartProgress, useTeam } from '../api/hooks'
import type { CareerMode, League, TeamBrief } from '../api/types'
import { useDevice } from '../lib/device'
import { briefColors } from '../lib/games'
import ClubPicker, { PickedClub } from './ClubPicker'
import Segmented from './Segmented'
import StartProgress from './StartProgress'
import TeamCrest from './TeamCrest'
import TeamPicker, { TeamFigures as Figures } from './TeamPicker'

type Step = 'mode' | 'school' | 'coach' | 'start'
const STEPS: readonly Step[] = ['mode', 'school', 'coach', 'start']
const STEP_NAMES: Record<Step, string> = { mode: 'Mode', school: 'School', coach: 'Coach', start: 'Start' }

const MODES: { value: CareerMode; label: string; about: string }[] = [
  { value: 'classic', label: 'Classic', about: 'Take over any FBS program, from the blue bloods down.' },
  { value: 'coach', label: 'Coach career', about: 'Start at one of a few low-prestige openings and make your name.' },
]

const NFL_MODES: typeof MODES = [
  { value: 'classic', label: 'Classic', about: 'Take over any of the 32 clubs, as head coach and general manager.' },
  { value: 'coach', label: 'Coach career', about: 'Start at one of a few struggling clubs and make your name. Colleges may call too.' },
]
/** Who runs an NFL club's front office: the assistant, or the user. */
const OFFICES: { assistant: boolean; label: string; about: string }[] = [
  { assistant: true, label: 'My assistant', about: 'You coach. Your assistant GM handles the cap, contracts, free agency, trades and the draft.' },
  { assistant: false, label: 'I do', about: 'You make every call. The season stops for each decision.' },
]
const LEAGUES: { value: League; label: string }[] = [
  { value: 'ncaa', label: 'College' },
  { value: 'nfl', label: 'NFL' },
]

/** A new career in an empty slot, a step at a time: the league and the mode, the school or club, the coach's name, then
 * Start. Full screen on a phone; Back and Next stay at the foot. ``onStarted`` runs once the career
 * is loaded. */
export default function NewCareer({ slot, onClose, onStarted }: { slot: number | null; onClose: () => void; onStarted: () => void }) {
  const { phone, touch } = useDevice()
  const [step, setStep] = useState<Step>('mode')
  const [league, setLeague] = useState<League>('ncaa')
  const nfl = league === 'nfl'
  const [mode, setMode] = useState<CareerMode | null>(null)
  const [school, setSchool] = useState<string | null>(null)
  const [coach, setCoach] = useState('')
  const [assistant, setAssistant] = useState(true)
  const opened = slot !== null
  const conferences = useConferences()
  const openings = useOpenings(opened && !nfl && mode === 'coach')
  const start = useNewCareer()
  const progress = useStartProgress(start.isPending)
  const at = STEPS.indexOf(step)
  const name = coach.trim().replace(/\s+/g, ' ')
  const ready = step === 'mode' ? mode !== null : step === 'school' ? school !== null : step === 'coach' ? name.length >= 2 : true
  const opening = mode === 'coach' ? (openings.data?.openings.find((o) => o.key === school) ?? null) : null
  // A brief names its conference by key ("sun-belt"): shown by its short name ("Sun Belt").
  const conferenceName = (key: string) => conferences.data?.conferences.find((c) => c.key === key)?.short_name ?? key

  const close = () => {
    onClose()
    setStep('mode')
    setLeague('ncaa')
    setMode(null)
    setSchool(null)
    setCoach('')
    setAssistant(true)
    start.reset()
  }
  const next = () => {
    if (!ready) return
    if (step !== 'start') {
      setStep(STEPS[at + 1])
      return
    }
    if (slot === null || mode === null || school === null) return
    const where = nfl ? { slot, league, assistant } : { slot }
    const request = mode === 'classic' ? { ...where, mode, team: school, coach: name } : { ...where, mode, team: null, coach: name, opening: school }
    void start.mutateAsync(request).then(() => {
      close()
      onStarted()
    }, () => undefined) // the error shows from the mutation's state
  }

  const modes = nfl ? NFL_MODES : MODES
  let content: ReactNode
  if (step === 'mode') {
    content = (
      <>
      <div className="cc-new-league">
        <Segmented
          label="League"
          grow
          options={LEAGUES}
          value={league}
          onChange={(next) => {
            if (next !== league) setSchool(null)
            setLeague(next)
          }}
        />
        <Text size="sm" c="dimmed">
          {nfl ? 'Coach a pro club and run its front office: the cap, contracts, free agency, trades and the draft.' : 'Coach a program: recruiting, the portal, NIL and the road to the playoff.'}
        </Text>
      </div>
      <div className="cc-modes" role="radiogroup" aria-label="Mode">
        {modes.map((m) => (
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
      </>
    )
  } else if (step === 'school' && nfl) {
    content = <ClubPicker mode={mode ?? 'classic'} value={school} onPick={setSchool} />
  } else if (step === 'school' && mode === 'classic') {
    content = conferences.error ? (
      <Alert color="red" variant="light">
        {errorText(conferences.error)}
      </Alert>
    ) : !conferences.data ? (
      <Skeleton h={400} />
    ) : (
      <Stack p="md" gap="sm">
        <TeamPicker variant="select" label="School" conferences={conferences.data.conferences} value={school} onPick={setSchool} />
        {!school && (
          <Text size="sm" c="dimmed">
            Every FBS program, strongest first: OVR is the team’s rating, PRS its prestige (what recruits and the money follow).
          </Text>
        )}
      </Stack>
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
          description={nfl ? 'The head coach and general manager: you.' : 'The head coach: you.'}
          placeholder="Pat Smith"
          maxLength={40}
          autoComplete="off"
          value={coach}
          onChange={(e) => setCoach(e.currentTarget.value)}
          onKeyDown={(e) => e.key === 'Enter' && next()}
          data-autofocus={!touch || undefined}
        />
        {nfl && (
          <>
            <Text fw={600} mt="md">
              Who runs the front office?
            </Text>
            <div className="cc-modes cc-new-office" role="radiogroup" aria-label="Who runs the front office?">
              {OFFICES.map((o) => (
                <button key={o.label} type="button" role="radio" aria-checked={assistant === o.assistant} className="cc-mode" data-active={assistant === o.assistant || undefined} onClick={() => setAssistant(o.assistant)}>
                  <span className="cc-mode-title">{o.label}</span>
                  <span className="cc-mode-about">{o.about}</span>
                </button>
              ))}
            </div>
            <Text size="sm" c="dimmed">
              You can change this any time, area by area, under Front office.
            </Text>
          </>
        )}
      </Stack>
    )
  } else {
    content = (
      <Stack p="md" gap="md">
        <div className="cc-new-summary">
          <span className="cc-label">
            Slot {slot} · {nfl ? 'NFL · ' : ''}
            {modes.find((m) => m.value === mode)?.label}
          </span>
          {nfl && school ? <PickedClub club={school} /> : mode === 'classic' && school ? <PickedSchool team={school} /> : opening && <OpeningSummary team={opening} conference={conferenceName(opening.conference)} />}
          <Text fw={700}>Coach {name}</Text>
          {nfl && <Text size="sm">{assistant ? 'Your assistant GM runs the front office.' : 'You run the front office.'}</Text>}
          <Text size="sm" c="dimmed">
            {nfl ? 'The career starts on July 1, before the season: the schedule is out, and rosters are cut to 53 at the end of August.' : 'The career starts on July 1, before the season: the schedule is set and the preseason polls are out.'}
          </Text>
        </div>
        {start.isPending && <StartProgress progress={progress.data ?? null} />}
        {start.error && (
          <Alert color="red" variant="light" title="The career couldn’t start">
            {errorText(start.error)}
          </Alert>
        )}
      </Stack>
    )
  }

  return (
    <Modal.Root opened={opened} onClose={start.isPending ? () => undefined : close} fullScreen={phone} size="lg" yOffset="5dvh">
      <Modal.Overlay backgroundOpacity={0.6} blur={2} />
      <Modal.Content className="cc-picker cc-new">
        <Modal.Header className="cc-picker-head">
          <Modal.Title className="cc-picker-title">New career</Modal.Title>
          <Modal.CloseButton aria-label="Close" size="lg" />
          <div className="cc-new-steps">
            <span>
              Step {at + 1} of {STEPS.length} · {step === 'school' ? (mode === 'coach' ? 'Opening' : nfl ? 'Club' : 'School') : step === 'mode' ? (nfl ? 'League and mode' : 'Mode') : STEP_NAMES[step]}
            </span>
            <span className="cc-new-dots" aria-hidden="true">
              {STEPS.map((s, i) => (
                <span key={s} data-done={i <= at || undefined} />
              ))}
            </span>
          </div>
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
