import { Alert, Button, Skeleton, Text, Title } from '@mantine/core'

import { errorText } from '../api/client'
import { useScheme, useSetScheme } from '../api/hooks'
import { PLAN_KEYS, type GamePlan, type PlaybookBrief, type SchemeOut } from '../api/types'
import PlanSlider from '../components/PlanSlider'
import QueryProblem from '../components/QueryProblem'
import SavedPlans from '../components/SavedPlans'
import { SLIDERS, fitShare, fitWord } from '../lib/management'
import { usePageHeader } from '../lib/pageHeader'

type Side = 'offense' | 'defense'

// The playbook (M6): the offense and defense the team runs, with how well the roster suits each and
// which one the coordinator likes; the nine game-plan sliders, each with what it makes the team do;
// a reset to the playbooks' own settings; and the saved game plans, to bring a set-up back.
export default function PlaybookPage() {
  usePageHeader('Playbook')
  const scheme = useScheme()
  const set = useSetScheme()

  if (scheme.error) return <QueryProblem error={scheme.error} onRetry={() => void scheme.refetch()} />
  const s = scheme.data
  if (!s) {
    return (
      <div className="cc-manage">
        <Skeleton h={40} w={200} />
        <Skeleton h={300} radius="lg" />
        <Skeleton h={300} radius="lg" />
      </div>
    )
  }
  // A pick shows at once; the server's answer follows.
  const pending = set.isPending ? set.variables : undefined
  const chosen = { offense: pending?.offense ?? s.offense, defense: pending?.defense ?? s.defense }
  return (
    <div className="cc-manage">
      <div className="cc-section-head cc-plans-head">
        <Title order={2}>Playbook</Title>
        <SavedPlans scheme={s} />
      </div>
      {set.error && (
        <Alert color="red" variant="light" role="alert">
          {errorText(set.error)}
        </Alert>
      )}
      <div className="cc-manage-cols">
        {(['offense', 'defense'] as const).map((side) => (
          <Playbooks key={side} side={side} scheme={s} chosen={chosen[side]} onPick={(key) => set.mutate({ [side]: key })} />
        ))}
      </div>
      <GamePlanCard scheme={s} plan={{ ...s.plan, ...pending?.plan }} onChange={(plan) => set.mutate({ plan })} busy={set.isPending} />
    </div>
  )
}

function Playbooks({ side, scheme, chosen, onPick }: { side: Side; scheme: SchemeOut; chosen: string; onPick: (key: string) => void }) {
  const books = scheme.catalog[side]
  const fits = books.map((b) => scheme.fit[side][b.key] ?? 0)
  const coordinator = scheme.coordinators[side]
  const role = side === 'offense' ? 'offensive coordinator' : 'defensive coordinator'
  const favourite = coordinator?.prefers ? books.find((b) => b.key === coordinator.prefers)?.name : null
  const id = `playbook-${side}`
  return (
    <section className="cc-stat-section" aria-labelledby={id}>
      <h3 className="cc-stat-title" id={id}>
        {side === 'offense' ? 'Offense' : 'Defense'}
      </h3>
      <Text size="sm" c="dimmed">
        {coordinator ? `${coordinator.name}, your ${role}${favourite ? `, likes the ${favourite}.` : '.'}` : `No ${role}: hire one on the Staff page.`}
      </Text>
      <div className="cc-books" role="radiogroup" aria-label={`${side === 'offense' ? 'Offensive' : 'Defensive'} playbook`}>
        {books.map((book) => (
          <Book key={book.key} book={book} fit={scheme.fit[side][book.key] ?? 0} fits={fits} active={book.key === chosen} favourite={book.key === coordinator?.prefers} onPick={() => onPick(book.key)} />
        ))}
      </div>
    </section>
  )
}

function Book({ book, fit, fits, active, favourite, onPick }: { book: PlaybookBrief; fit: number; fits: number[]; active: boolean; favourite: boolean; onPick: () => void }) {
  const word = fitWord(fit, fits)
  return (
    <button type="button" role="radio" aria-checked={active} className="cc-mode cc-book" data-active={active || undefined} onClick={onPick}>
      <span className="cc-book-head">
        <span className="cc-mode-title">{book.name}</span>
        {favourite && <span className="cc-book-tag">Coordinator’s pick</span>}
      </span>
      <span className="cc-mode-about">{book.summary}</span>
      <span className="cc-book-fit">
        <span className="cc-bar" aria-hidden="true">
          <span className="cc-bar-fill" style={{ width: `${fitShare(fit, fits) * 100}%`, background: word === 'Best fit' ? 'var(--cc-good)' : word === 'Poor fit' ? '#f59f00' : '#7aa2c8' }} />
        </span>
        <span className="cc-book-fit-word">{word} for your roster</span>
      </span>
    </button>
  )
}

function GamePlanCard({ scheme, plan, onChange, busy }: { scheme: SchemeOut; plan: GamePlan; onChange: (plan: Partial<GamePlan>) => void; busy: boolean }) {
  const custom = PLAN_KEYS.filter((k) => plan[k] !== null).length
  const reset = Object.fromEntries(PLAN_KEYS.map((k) => [k, null])) as GamePlan
  return (
    <section className="cc-stat-section" aria-labelledby="plan-title">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="plan-title">
          Game plan
        </h3>
        <Button variant="default" disabled={custom === 0 || busy} onClick={() => onChange(reset)}>
          Reset to the playbooks’
        </Button>
      </div>
      <Text size="sm" c="dimmed">
        The sliders change what gets called and the risks taken, never how well the players play. Left alone, each follows the playbook.
      </Text>
      <div className="cc-manage-cols">
        {(['offense', 'defense'] as const).map((side) => (
          <div key={side} className="cc-sliders" role="group" aria-label={side === 'offense' ? 'Offense sliders' : 'Defense sliders'}>
            <div className="cc-label">{side === 'offense' ? 'Offense' : 'Defense'}</div>
            {SLIDERS.filter((sl) => sl.side === side).map((sl) => (
              <PlanSlider key={sl.key} slider={sl} value={plan[sl.key]} fallback={scheme.defaults?.[sl.key] ?? null} onChange={(v) => onChange({ [sl.key]: v })} />
            ))}
          </div>
        ))}
      </div>
    </section>
  )
}
