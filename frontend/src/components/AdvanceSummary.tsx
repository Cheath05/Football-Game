import { Alert, Button, Drawer, Modal, Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

import { useAdvanceSummary, type Rollover } from '../lib/advance'
import { useDevice } from '../lib/device'
import { longDate } from '../lib/format'
import GameCard from './GameCard'

/** What Continue just played: the weeks, the player's results and the headlines; or why it couldn't
 * go on. A sheet from the bottom on a phone, a dialog on a computer. The frame shows it once, for
 * whichever Continue was pressed. */
export default function AdvanceSummary({ team }: { team: string | null }) {
  const [state, close] = useAdvanceSummary()
  const { phone } = useDevice()
  const result = state?.result ?? null
  const weeks = result?.weeks_played ?? []
  const title = state?.error ? 'Couldn’t continue' : state?.rollover ? `The ${result?.date.slice(0, 4)} season` : weeks.length === 0 ? 'On to the season' : weeks.length === 1 ? `Week ${weeks[0]}` : `Weeks ${weeks[0]}–${weeks[weeks.length - 1]}`

  let body: ReactNode = null
  if (state?.error) {
    body = (
      <Alert color="red" variant="light">
        {state.error}
      </Alert>
    )
  } else if (result) {
    body = (
      <>
        <Text size="sm" c="dimmed">
          {longDate(result.date)}
          {result.week !== null && ` · Week ${result.week} next`}
        </Text>
        <section aria-labelledby="advance-games" className="cc-summary-section">
          <h3 className="cc-summary-title" id="advance-games">
            {result.user_games.length === 1 ? 'Your game' : 'Your games'}
          </h3>
          {result.user_games.length ? (
            <div className="cc-summary-games">
              {result.user_games.map((game) => (
                <GameCard key={game.game_id} game={game} mine={team} />
              ))}
            </div>
          ) : (
            <Text size="sm" c="dimmed">
              {weeks.length ? 'No game for you: an open date.' : 'No games yet: the season starts next.'}
            </Text>
          )}
        </section>
        {state?.rollover && <RolloverLists rollover={state.rollover} />}
        {result.headlines.length > 0 && (
          <section aria-labelledby="advance-news" className="cc-summary-section">
            <h3 className="cc-summary-title" id="advance-news">
              Headlines
            </h3>
            <ul className="cc-headlines">
              {result.headlines.map((headline, i) => (
                <li key={i}>{headline}</li>
              ))}
            </ul>
          </section>
        )}
      </>
    )
  }
  const content = (
    <Stack gap="md" className="cc-summary">
      {body}
      <Button size="md" onClick={close} fullWidth={phone}>
        Done
      </Button>
    </Stack>
  )
  if (phone) {
    return (
      <Drawer
        opened={state !== null}
        onClose={close}
        position="bottom"
        size="auto"
        title={title}
        radius="lg"
        classNames={{ content: 'cc-sheet', header: 'cc-sheet-head', title: 'cc-sheet-title', body: 'cc-sheet-body' }}
      >
        {content}
      </Drawer>
    )
  }
  return (
    <Modal opened={state !== null} onClose={close} title={title} size="lg" centered>
      {content}
    </Modal>
  )
}

/** The rollover: the players who left the program (their eligibility ran out) and the new class. */
function RolloverLists({ rollover }: { rollover: Rollover }) {
  const line = (p: Rollover['left'][number]) => `${p.first_name} ${p.last_name}, ${p.position} (${p.overall})`
  return (
    <>
      <section aria-labelledby="rollover-left" className="cc-summary-section">
        <h3 className="cc-summary-title" id="rollover-left">
          Left the program ({rollover.left.length})
        </h3>
        {rollover.left.length ? (
          <ul className="cc-rollover">{rollover.left.map((p) => <li key={p.id}>{line(p)}</li>)}</ul>
        ) : (
          <Text size="sm" c="dimmed">Nobody.</Text>
        )}
      </section>
      <section aria-labelledby="rollover-joined" className="cc-summary-section">
        <h3 className="cc-summary-title" id="rollover-joined">
          The new class ({rollover.joined.length})
        </h3>
        {rollover.joined.length ? (
          <ul className="cc-rollover">{[...rollover.joined].sort((a, b) => b.overall - a.overall).map((p) => <li key={p.id}>{line(p)}</li>)}</ul>
        ) : (
          <Text size="sm" c="dimmed">Nobody yet.</Text>
        )}
      </section>
    </>
  )
}
