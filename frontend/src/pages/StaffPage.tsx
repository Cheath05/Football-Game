import { Alert, Button, Modal, NativeSelect, Skeleton, Text, Title } from '@mantine/core'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useCandidates, usePlaybooks, useStaff, useStaffMove } from '../api/hooks'
import type { Coach, StaffOut } from '../api/types'
import QueryProblem from '../components/QueryProblem'
import { ratingColor } from '../lib/players'
import { useLeague } from '../lib/league'
import { SKILLS, money } from '../lib/management'
import { usePageHeader } from '../lib/pageHeader'

const RATINGS = ['play_calling', 'development', 'recruiting', 'discipline'] as const
const SHORT: Record<(typeof RATINGS)[number], string> = { play_calling: 'CALL', development: 'DEV', recruiting: 'REC', discipline: 'DIS' }

// The staff (M6): the user's fourteen jobs with who holds them, their ratings, contracts and pay;
// the assistants' budget and the room left in it; letting a coach go; and the free agents for any
// role, with a way to hire one into an open job. Other programs poach good assistants: the news says
// when.
export default function StaffPage() {
  const nfl = useLeague() === 'nfl'
  usePageHeader(nfl ? 'Coordinators' : 'Staff')
  const staff = useStaff()
  const move = useStaffMove()
  const [role, setRole] = useState<string | null>(null)
  const [firing, setFiring] = useState<Coach | null>(null)

  if (staff.error) return <QueryProblem error={staff.error} onRetry={() => void staff.refetch()} />
  const s = staff.data
  if (!s) {
    return (
      <div className="cc-manage">
        <Skeleton h={40} w={160} />
        <Skeleton h={90} radius="lg" />
        <Skeleton h={520} radius="lg" />
      </div>
    )
  }
  const open = s.coaches.filter((j) => !j.coach)
  // The candidates shown: the role picked, else the first opening, else the offensive coordinator.
  const shownRole = role ?? open[0]?.role ?? 'OC'
  return (
    <div className="cc-manage">
      <Title order={2}>{nfl ? 'Coordinators' : 'Staff'}</Title>
      {nfl && (
        <Text size="sm" c="dimmed">
          Your coordinators call the plays you don’t: a better play-caller picks better plays, and each has a playbook he likes.
        </Text>
      )}
      {move.error && (
        <Alert color="red" variant="light" role="alert">
          {errorText(move.error)}
        </Alert>
      )}
      <Budget staff={s} />
      <section className="cc-stat-section" aria-labelledby="staff-jobs">
        <div className="cc-section-head">
          <h3 className="cc-stat-title" id="staff-jobs">
            {nfl ? 'Your coordinators' : 'Your staff'}
          </h3>
          <Text size="sm" c="dimmed">
            {open.length === 0 ? 'Every job filled' : `${open.length} open ${open.length === 1 ? 'job' : 'jobs'}`}
          </Text>
        </div>
        <ul className="cc-staff" aria-label="Your staff">
          {s.coaches.map((job) => (
            <li key={job.role} className="cc-staff-row" data-open={!job.coach || undefined}>
              <div className="cc-staff-who">
                <span className="cc-label">{job.role_name}</span>
                {job.coach ? <span className="cc-staff-name">{name(job.coach)}{job.coach.is_user && <span className="cc-dim"> (you)</span>}</span> : <span className="cc-staff-name cc-dim">Open</span>}
                {job.coach && <span className="cc-staff-sub">{terms(job.coach)}</span>}
              </div>
              {job.coach && <Ratings coach={job.coach} />}
              <div className="cc-staff-act">
                {!job.coach ? (
                  <Button variant="light" onClick={() => setRole(job.role)}>
                    Find a coach
                  </Button>
                ) : !job.coach.is_user ? (
                  <Button variant="light" color="red" onClick={() => setFiring(job.coach)} aria-label={`Fire ${name(job.coach)}`}>
                    Fire
                  </Button>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      </section>
      <Candidates staff={s} role={shownRole} onRole={setRole} onHire={(c) => move.mutate({ move: 'hire', staffId: c.id })} busy={move.isPending} />
      <Modal opened={!!firing} onClose={() => setFiring(null)} title={firing ? `Let ${name(firing)} go?` : ''} centered>
        {firing && (
          <div className="cc-confirm">
            <Text size="sm">
              He joins the free agents and his {money(firing.salary)} comes off the payroll. The {firing.role_name.toLowerCase()} job stays open until you hire someone.
            </Text>
            <div className="cc-game-buttons">
              <Button
                color="red"
                loading={move.isPending}
                onClick={() => move.mutate({ move: 'fire', staffId: firing.id }, { onSettled: () => setFiring(null), onSuccess: () => setRole(firing.role) })}
              >
                Fire {firing.last_name}
              </Button>
              <Button variant="default" onClick={() => setFiring(null)}>
                Keep him
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}

const name = (c: Coach) => `${c.first_name} ${c.last_name}`
const terms = (c: Coach) => `Age ${c.age} · ${money(c.salary)} a year · ${c.contract_years} ${c.contract_years === 1 ? 'year' : 'years'} left`

function Budget({ staff: s }: { staff: StaffOut }) {
  const used = s.budget > 0 ? Math.min(1, s.payroll / s.budget) : 1
  return (
    <section className="cc-stat-section" aria-label="Staff budget">
      <div className="cc-budget">
        <div>
          <div className="cc-label" title="For the assistants: the head coach is paid apart">Budget</div>
          <div className="cc-budget-value">{money(s.budget)}</div>
        </div>
        <div>
          <div className="cc-label">Payroll</div>
          <div className="cc-budget-value">{money(s.payroll)}</div>
        </div>
        <div>
          <div className="cc-label">Room</div>
          <div className="cc-budget-value" style={{ color: s.room < 0 ? '#fa5252' : s.room === 0 ? 'var(--cc-dim)' : 'var(--cc-good)' }}>
            {money(s.room)}
          </div>
        </div>
      </div>
      <div className="cc-bar cc-budget-bar" role="img" aria-label={`${Math.round(used * 100)}% of the budget used`}>
        <span className="cc-bar-fill" style={{ width: `${used * 100}%`, background: used >= 1 ? '#fa5252' : 'var(--cc-accent)' }} />
      </div>
      <span className="cc-staff-sub">For the assistants: the head coach’s own salary is paid apart.</span>
    </section>
  )
}

/** A coach's four ratings, the one his role is about first and marked. */
function Ratings({ coach }: { coach: Coach }) {
  // a pro coordinator is hired for his play-calling: the rest is a college coach's work
  const shown = useLeague() === 'nfl' ? RATINGS.slice(0, 1) : RATINGS
  const order = [...shown].sort((a, b) => Number(b === coach.skill) - Number(a === coach.skill))
  return (
    <div className="cc-figures cc-staff-ratings" role="list" aria-label="Ratings">
      {order.map((r) => (
        <span key={r} className="cc-figure" role="listitem" data-key={r === coach.skill || undefined} aria-label={`${SKILLS[r]} ${coach[r]}`} title={SKILLS[r]}>
          <span className="cc-num" style={{ color: ratingColor(coach[r]) }}>
            {coach[r]}
          </span>
          <span className="cc-figure-label">{SHORT[r]}</span>
        </span>
      ))}
    </div>
  )
}

function Candidates({ staff, role, onRole, onHire, busy }: { staff: StaffOut; role: string; onRole: (role: string) => void; onHire: (coach: Coach) => void; busy: boolean }) {
  const candidates = useCandidates(role)
  const books = usePlaybooks().data
  const bookName = (key: string) => books?.offense.find((b) => b.key === key)?.name ?? books?.defense.find((b) => b.key === key)?.name ?? key
  const job = staff.coaches.find((j) => j.role === role)
  const roles = staff.coaches.filter((j) => !j.coach?.is_user)
  const why = (c: Coach): string | null =>
    job?.coach ? `Fire ${job.coach.last_name} first` : c.salary > staff.room ? `Over budget by ${money(c.salary - staff.room)}` : null
  return (
    <section className="cc-stat-section" aria-labelledby="staff-candidates">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="staff-candidates">
          Free agents
        </h3>
      </div>
      <NativeSelect
        className="cc-select"
        label="Role"
        value={role}
        onChange={(e) => onRole(e.currentTarget.value)}
        data={roles.map((j) => ({ value: j.role, label: `${j.role_name}${j.coach ? '' : ' (open)'}` }))}
        size="md"
      />
      {job?.coach && (
        <Text size="sm" c="dimmed">
          {name(job.coach)} has this job: let him go to hire one of these.
        </Text>
      )}
      {candidates.error ? (
        <Text size="sm" c="red">
          {errorText(candidates.error)}
        </Text>
      ) : !candidates.data ? (
        <Skeleton h={200} radius="md" />
      ) : candidates.data.candidates.length === 0 ? (
        <p className="cc-stat-empty">No free agents for this role.</p>
      ) : (
        <ul className="cc-staff" aria-label="Free agents">
          {candidates.data.candidates.map((c) => {
            const blocked = why(c)
            return (
              <li key={c.id} className="cc-staff-row cc-candidate">
                <div className="cc-staff-who">
                  <span className="cc-staff-name">{name(c)}</span>
                  <span className="cc-staff-sub">{terms(c)}</span>
                  {(c.offense || c.defense) && <span className="cc-staff-sub">Likes {[c.offense, c.defense].filter((k): k is string => !!k).map(bookName).join(' and ')}</span>}
                </div>
                <Ratings coach={c} />
                <div className="cc-staff-act">
                  <Button onClick={() => onHire(c)} disabled={!!blocked || busy} aria-label={`Hire ${name(c)}`}>
                    Hire
                  </Button>
                  {blocked && <span className="cc-staff-why">{blocked}</span>}
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
