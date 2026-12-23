import { Button, Text } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import type { GameLine } from '../api/types'
import { useContinue } from '../lib/advance'
import { watchRequest } from '../lib/league'
import GameCard from './GameCard'
import LivePrefsCard from './live/LivePrefsCard'
import ScoutingReport from './ScoutingReport'
import WatchButton from './WatchButton'

/** Game day on Home: Continue stopped on the day of the player's game, before any of its games. The
 * opponent; Watch (call the plays live) or Sim (the game at once); the play-call settings. Continue
 * from here plays the rest of the day, and his game too (simmed) if he hasn't played it. */
export default function GameDayCard({ game, mine }: { game: GameLine; mine: string }) {
  const { run, pending } = useContinue()
  return (
    <section className="cc-stat-section cc-gameday" aria-labelledby="home-gameday">
      <h3 className="cc-stat-title" id="home-gameday">
        Game day{game.name ? `: ${game.name}` : ''}
      </h3>
      <GameCard game={game} mine={mine} />
      <div className="cc-game-buttons cc-gameday-buttons">
        <WatchButton request={watchRequest(game)} size="lg" />
        <Button size="lg" variant="default" loading={pending} onClick={() => run('user_game')}>
          Sim
        </Button>
      </div>
      <Text size="sm" c="dimmed">
        Watch to call the plays, or Sim for the result now. Continue then plays the day’s other games.
      </Text>
      <ScoutingReport gameId={game.game_id} />
      <details className="cc-gameday-settings">
        <summary>Play-call settings</summary>
        <LivePrefsCard />
        <Link to="/playbook" className="cc-text-link">
          Game plan and playbook ›
        </Link>
      </details>
    </section>
  )
}
