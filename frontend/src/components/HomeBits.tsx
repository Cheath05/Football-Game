import { Button, NativeSelect, Text } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { errorText } from '../api/client'
import { useHeismanWatch, usePractice, useSetPractice } from '../api/hooks'
import type { GameLine } from '../api/types'
import { useContinue } from '../lib/advance'
import { watchRequest } from '../lib/league'
import { practiceEffects } from '../lib/management'
import HonourRow from './HonourRow'
import WatchButton from './WatchButton'

// The parts of Home a college coach's (pages/HomePage.tsx) and an NFL coach's (NflHome.tsx) share.

/** The coming game: watch it live, or sim to it (and through it) at once. */
export function WatchOrSim({ game }: { game: GameLine }) {
  const { run, pending } = useContinue()
  return (
    <div className="cc-game-buttons">
      <WatchButton request={watchRequest(game)} />
      <Button size="md" variant="default" loading={pending} onClick={() => run('user_game')}>
        Sim
      </Button>
    </div>
  )
}

/** The user's next game is in a later week (a bye first): Continue goes on to its game day (only the
 * coming week's game can be watched live). */
export function SimToGameWeek() {
  const { run, pending } = useContinue()
  return (
    <div className="cc-game-buttons">
      <Button size="md" variant="default" loading={pending} onClick={() => run('week')}>
        Continue to game day
      </Button>
    </div>
  )
}

/** The week's practice focus (M6): what the team works on before each of its games, and what that
 * does. */
export function PracticeCard() {
  const practice = usePractice()
  const set = useSetPractice()
  const p = practice.data
  if (!p) return null
  const focus = (set.isPending ? set.variables : undefined) ?? p.focus
  const chosen = p.options.find((o) => o.key === focus) ?? p.options[0]
  return (
    <section className="cc-stat-section cc-practice" aria-labelledby="home-practice">
      <h3 className="cc-stat-title" id="home-practice">
        Practice
      </h3>
      <NativeSelect
        className="cc-select"
        label="This week’s focus"
        value={focus}
        onChange={(e) => set.mutate(e.currentTarget.value)}
        data={p.options.map((o) => ({ value: o.key, label: o.name }))}
        size="md"
      />
      {chosen && (
        <ul className="cc-practice-effects" aria-label={`${chosen.name}: what it does`}>
          {practiceEffects(chosen).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {set.error && (
        <Text size="sm" c="red" role="alert">
          {errorText(set.error)}
        </Text>
      )}
      <details className="cc-practice-all">
        <summary>What each focus does</summary>
        <dl>
          {p.options.map((o) => (
            <div key={o.key}>
              <dt>{o.name}</dt>
              <dd>{practiceEffects(o).join('. ')}.</dd>
            </div>
          ))}
        </dl>
      </details>
    </section>
  )
}

/** The Heisman watch (M9): the leaders on the season's stats, or the vote once it's in. */
export function HeismanWatch({ mine }: { mine: string }) {
  const watch = useHeismanWatch()
  const w = watch.data
  if (!w || w.players.length === 0) return null
  return (
    <section className="cc-stat-section" aria-labelledby="home-heisman">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="home-heisman">
          {w.final ? `${w.season} Heisman vote` : 'Heisman watch'}
        </h3>
        {w.final ? (
          <Link to="/awards" className="cc-text-link">
            All awards ›
          </Link>
        ) : (
          <Link to="/leaders" search={{ view: 'heisman' }} className="cc-text-link">
            Leaders ›
          </Link>
        )}
      </div>
      <ol className="cc-honours-list" aria-label={w.final ? 'Heisman vote' : 'Heisman watch'}>
        {w.players.slice(0, 5).map((p) => (
          <li key={p.rank}>
            <HonourRow lead={p.rank} player={p.player} team={p.team} line={p.reason ?? p.line} mine={p.team?.key === mine} />
          </li>
        ))}
      </ol>
    </section>
  )
}
