import { Alert, Button, Drawer, Modal, Stack, Text } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { type ReactNode, useState } from 'react'

import { errorText } from '../api/client'
import { type CoachOut, type JobOffer, useCoach, useOfferMove, useRetire } from '../api/coach'
import { useAdvanceSummary } from '../lib/advance'
import { useDevice } from '../lib/device'
import { longDate } from '../lib/format'
import { recordText } from '../lib/league'
import { money } from '../lib/management'

/** The coach career's sheets (M9), in the frame so they come up on any page once Continue stops:
 * the job offers (accept or decline each), and being fired (look for a job, or retire). They wait
 * while Continue's own summary is up. */
export default function CoachSheets() {
  const coach = useCoach().data
  const [summary] = useAdvanceSummary()
  // Closed for now: offers stay open until they expire, so the Coach page has them too.
  const [later, setLater] = useState<string | null>(null)
  if (!coach || summary !== null) return null
  const key = sheetKey(coach)
  const opened = key !== null && key !== later
  if (!opened) return null
  return coach.offers.length > 0 ? (
    <Sheet title={coach.status === 'unemployed' ? 'Teams want you' : 'A job offer'} onClose={() => setLater(key)}>
      <Offers coach={coach} onDone={() => setLater(key)} />
    </Sheet>
  ) : (
    <Sheet title="You’ve been fired" onClose={() => setLater(key)}>
      <Fired coach={coach} onLook={() => setLater(key)} />
    </Sheet>
  )
}

/** What the sheet shows, as a key: a new set of offers, or a new firing, opens it again. */
function sheetKey(coach: CoachOut): string | null {
  if (coach.status === 'retired') return null
  if (coach.offers.length > 0) return `offers:${coach.offers.map((o) => o.team).join(',')}`
  if (coach.status === 'unemployed') return `fired:${coach.history[0]?.season ?? 0}`
  return null
}

function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const { phone } = useDevice()
  if (phone) {
    return (
      <Drawer
        opened
        onClose={onClose}
        position="bottom"
        size="auto"
        title={title}
        radius="lg"
        classNames={{ content: 'cc-sheet', header: 'cc-sheet-head', title: 'cc-sheet-title', body: 'cc-sheet-body' }}
      >
        {children}
      </Drawer>
    )
  }
  return (
    <Modal opened onClose={onClose} title={title} size="lg" centered>
      {children}
    </Modal>
  )
}

/** The open offers: each school, its prestige and its contract, with Accept and Decline. */
export function Offers({ coach, onDone }: { coach: CoachOut; onDone?: () => void }) {
  const move = useOfferMove()
  const { phone } = useDevice()
  return (
    <Stack gap="md" className="cc-summary" data-testid="coach-offers">
      <Text size="sm" c="dimmed">
        {coach.status === 'employed'
          ? coach.league === 'nfl'
            ? `Taking one leaves the ${coach.school ?? 'club'} today: the rest of the season is your next team’s.`
            : `Taking one leaves ${coach.school ?? 'your school'}: your staff may not follow, and some of your commits may look elsewhere.`
          : 'Take a job to coach again next season.'}{' '}
        Your reputation is {Math.round(coach.reputation)}.
      </Text>
      {move.error && (
        <Alert color="red" variant="light" role="alert">
          {errorText(move.error)}
        </Alert>
      )}
      <ul className="cc-staff" aria-label="Job offers">
        {coach.offers.map((offer) => (
          <OfferRow key={offer.team} offer={offer} busy={move.isPending} onMove={(m) => move.mutate({ move: m, team: offer.team }, { onSuccess: () => m === 'accept' && onDone?.() })} />
        ))}
      </ul>
      {onDone && (
        <Button variant="default" size="md" onClick={onDone} fullWidth={phone}>
          Decide later
        </Button>
      )}
    </Stack>
  )
}

function OfferRow({ offer, busy, onMove }: { offer: JobOffer; busy: boolean; onMove: (move: 'accept' | 'decline') => void }) {
  return (
    <li className="cc-staff-row">
      <div className="cc-staff-who">
        <span className="cc-label">{offer.league === 'nfl' ? `NFL · roster ${offer.prestige}/100` : `College · prestige ${offer.prestige}`}</span>
        <span className="cc-staff-name">{offer.school}</span>
        <span className="cc-staff-sub">
          {money(offer.salary)} a year for {offer.years} years · answer by {longDate(offer.expires)}
        </span>
      </div>
      <div className="cc-staff-act" style={{ display: 'flex', gap: 8 }}>
        <Button loading={busy} onClick={() => onMove('accept')} aria-label={`Accept ${offer.school}`}>
          Accept
        </Button>
        <Button variant="default" disabled={busy} onClick={() => onMove('decline')} aria-label={`Decline ${offer.school}`}>
          Decline
        </Button>
      </div>
    </li>
  )
}

/** Fired: the season that did it and the buyout; then look for a job (offers come with the next
 * coaching carousel) or retire. */
export function Fired({ coach, onLook }: { coach: CoachOut; onLook?: () => void }) {
  const retire = useRetire()
  const { phone } = useDevice()
  const last = coach.history.find((s) => s.outcome === 'fired')
  return (
    <Stack gap="md" className="cc-summary" data-testid="coach-fired">
      <Text size="sm">
        {last ? `${last.school} let you go ${last.note ? `(${last.note})` : `after ${recordText(last)}`}.` : 'You were let go.'} Your reputation is now{' '}
        {Math.round(coach.reputation)}.
      </Text>
      <Text size="sm" c="dimmed">
        Out of work, you can still follow the season, but you can’t change a team. Teams with an opening make offers after their regular seasons: colleges in December, NFL clubs in January{coach.mode === 'coach' ? '' : ' (in a coach career)'}; the better your reputation, the better the jobs.
      </Text>
      {retire.error && (
        <Alert color="red" variant="light" role="alert">
          {errorText(retire.error)}
        </Alert>
      )}
      <div className="cc-game-buttons">
        <Button size="md" onClick={onLook} fullWidth={phone} component={Link} to="/coach">
          Look for a job
        </Button>
        <Button size="md" variant="default" color="red" loading={retire.isPending} onClick={() => retire.mutate()} fullWidth={phone}>
          Retire
        </Button>
      </div>
    </Stack>
  )
}
