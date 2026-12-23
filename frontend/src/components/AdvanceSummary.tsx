import { Accordion, Alert, Button, Drawer, Modal, Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

import { useAdvanceSummary, type Rollover } from '../lib/advance'
import { useDevice } from '../lib/device'
import { longDate } from '../lib/format'
import { matchup } from '../lib/games'
import { useLeague, weekName } from '../lib/league'
import { placeName } from '../lib/nfl'
import GameCard from './GameCard'
import GameSummaryCard from './GameSummaryCard'
import SeasonSummary, { SectionHead } from './SeasonSummary'
import UndoSim from './UndoSim'

/** What Continue just played: the weeks, the player's results, then the headlines in a closed section
 * with its one line; when a season ended, the season in brief (SeasonSummary); or why it couldn't
 * go on. A sheet from the bottom on a phone, a dialog on a computer. The frame shows it once, for
 * whichever Continue was pressed. */
export default function AdvanceSummary({ team }: { team: string | null }) {
  const [state, close] = useAdvanceSummary()
  const { phone } = useDevice()
  const league = useLeague()
  const result = state?.result ?? null
  const weeks = result?.weeks_played ?? []
  const ended = result?.season_over ?? null
  const title = state?.error
    ? 'Couldn’t continue'
    : ended !== null
      ? `The ${ended} season`
      : state?.rollover
        ? `The ${result?.date.slice(0, 4)} season`
        : weeks.length === 0
          ? 'On to the season'
          : weeks.length === 1
            ? weekName(weeks[0], league)
            : league === 'nfl' && weeks[weeks.length - 1] > 18
              ? `${weekName(weeks[0], league)} to the ${weekName(weeks[weeks.length - 1], league)}`
              : `Weeks ${weeks[0]}–${weeks[weeks.length - 1]}`

  let body: ReactNode = null
  if (state?.error) {
    body = (
      <Alert color="red" variant="light">
        {state.error}
      </Alert>
    )
  } else if (result && ended !== null) {
    // A season ended: the season in brief (and with the rollover, who left and who joined).
    body = (
      <>
        <SeasonSummary season={ended} team={team} />
        {state?.rollover && (
          <Accordion multiple variant="separated" className="cc-summary-accordion">
            <RolloverLists rollover={state.rollover} />
          </Accordion>
        )}
      </>
    )
  } else if (result) {
    const next = result.game_day ? matchup(result.game_day, team ?? '') : null
    body = (
      <>
        <Text size="sm" c="dimmed">
          {longDate(result.date)}
          {next ? ` · Game day: ${next.where} ${placeName(next.them)}` : result.week !== null && ` · ${weekName(result.week, league)} next`}
        </Text>
        <section aria-labelledby="advance-games" className="cc-summary-section">
          <h3 className="cc-summary-title" id="advance-games">
            {!result.user_games.length && result.phase === 'offseason' ? 'The offseason' : result.user_games.length === 1 ? 'Your game' : 'Your games'}
          </h3>
          {result.user_games.length ? (
            <div className="cc-summary-games">
              {result.user_games.map((game) => (
                <div key={game.game_id} className="cc-summary-game">
                  <GameCard game={game} mine={team} />
                  {game.status === 'final' && <GameSummaryCard gameId={game.game_id} />}
                </div>
              ))}
            </div>
          ) : (
            <Text size="sm" c="dimmed">
              {next ? 'Your game is next: watch it or sim it on Home.' : weeks.length ? (league === 'nfl' ? 'No game for you this time.' : 'No game for you: an open date.') : result.phase === 'offseason' ? 'The offseason goes on.' : 'No games yet: the season starts next.'}
            </Text>
          )}
        </section>
        {(state?.rollover || result.headlines.length > 0) && (
          <Accordion multiple variant="separated" className="cc-summary-accordion">
            {state?.rollover && <RolloverLists rollover={state.rollover} />}
            {result.headlines.length > 0 && (
              <Accordion.Item value="headlines">
                <SectionHead title="Headlines" line={headlineLine(result.headlines)} />
                <Accordion.Panel>
                  <ul className="cc-headlines">
                    {[...result.headlines].reverse().map((headline, i) => (
                      <li key={i}>{headline}</li>
                    ))}
                  </ul>
                </Accordion.Panel>
              </Accordion.Item>
            )}
          </Accordion>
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
      {result && <UndoSim variant="link" onDone={close} />}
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

/** The rollover: the players who left the program (their eligibility ran out) and the new class, each
 * a closed section with its count. */
function RolloverLists({ rollover }: { rollover: Rollover }) {
  const nfl = useLeague() === 'nfl'
  const line = (p: Rollover['left'][number]) => `${p.first_name} ${p.last_name}, ${p.position} (${p.overall})`
  const joined = [...rollover.joined].sort((a, b) => b.overall - a.overall)
  return (
    <>
      <Accordion.Item value="left">
        <SectionHead title={nfl ? 'Left the club' : 'Left the program'} line={rollover.left.length ? `${rollover.left.length} players` : 'Nobody'} />
        <Accordion.Panel>
          <ul className="cc-rollover">{rollover.left.map((p) => <li key={p.id}>{line(p)}</li>)}</ul>
        </Accordion.Panel>
      </Accordion.Item>
      <Accordion.Item value="joined">
        <SectionHead title={nfl ? 'New to the club' : 'The new class'} line={joined.length ? `${joined.length} players; the best: ${line(joined[0])}` : 'Nobody yet'} />
        <Accordion.Panel>
          <ul className="cc-rollover">{joined.map((p) => <li key={p.id}>{line(p)}</li>)}</ul>
        </Accordion.Panel>
      </Accordion.Item>
    </>
  )
}

/** The headlines' one line: how many, and the newest. */
function headlineLine(headlines: string[]): string {
  const newest = headlines[headlines.length - 1]
  return headlines.length === 1 ? newest : `${headlines.length} stories; latest: ${newest}`
}
