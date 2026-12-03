import { Alert, Button, Card, NativeSelect, Skeleton, Stack, Text, TextInput, Title, VisuallyHidden } from '@mantine/core'
import { useCallback, useMemo, useState } from 'react'

import { errorText } from '../api/client'
import { useConferences, usePlaybooks, usePlayExhibition } from '../api/hooks'
import type { Conference, ExhibitionRequest, PlaybookCatalog, Side } from '../api/types'
import GameReportView from '../components/game/GameReportView'
import Segmented from '../components/Segmented'
import TeamCrest from '../components/TeamCrest'
import TeamPicker from '../components/TeamPicker'
import Toggle from '../components/Toggle'
import WatchButton from '../components/WatchButton'
import { WorldProblem } from '../components/WorldProblem'
import { useDevice } from '../lib/device'
import {
  PLAYBOOK_SLOTS,
  updateExhibition,
  updateSetup,
  useExhibition,
  type ExhibitionSetup,
  type PlaybookSlot,
  type PlayedGame,
} from '../lib/exhibition'
import { finalLabel, otherSide, teamColors } from '../lib/gameReport'
import { useInBrowseShell, usePageHeader } from '../lib/pageHeader'
import { teamIndex, type TeamIndex } from '../lib/teamSearch'

type Pending = 'play' | 'again' | 'replay'

const KIND: Record<PlaybookSlot, 'offense' | 'defense'> = {
  home_offense: 'offense',
  home_defense: 'defense',
  away_offense: 'offense',
  away_defense: 'defense',
}

/** What's wrong with a typed seed, if anything: a whole number the page can send back exactly. */
function seedProblem(text: string): string | null {
  const seed = text.trim()
  if (!seed) return null
  if (!/^\d+$/.test(seed)) return 'A whole number, or leave it empty for a random one'
  if (Number(seed) > Number.MAX_SAFE_INTEGER) return `At most ${Number.MAX_SAFE_INTEGER.toLocaleString('en-US')}`
  return null
}

/** The game the setup asks for, or null while it can't be played (a team missing, the same team
 * twice, a seed that isn't one). A playbook no longer in the catalog is left to the team. */
function requestFor(setup: ExhibitionSetup, catalog: PlaybookCatalog | undefined): ExhibitionRequest | null {
  if (!setup.home || !setup.away || setup.home === setup.away || seedProblem(setup.seed)) return null
  const request: ExhibitionRequest = { home: setup.home, away: setup.away, neutral: setup.neutral }
  const seed = setup.seed.trim()
  if (seed) request.seed = Number(seed)
  for (const slot of PLAYBOOK_SLOTS) {
    const key = setup.playbooks[slot]
    if (key && (!catalog || catalog[KIND[slot]].some((p) => p.key === key))) request[slot] = key
  }
  return request
}

// An exhibition game (M2): any two teams in the world, FBS or FCS, an instant result. The setup picks
// the teams, their playbooks if not their own, a neutral site and a seed; the result is the
// scoreboard and the game's report, with ways to play again (a new seed), replay the same game (the
// same seed: the same result) or change the teams. Nothing here touches a career. The page keeps its
// state outside itself (lib/exhibition.ts), so a player's page and back finds the game as it was.
export default function ExhibitionPage() {
  usePageHeader('Exhibition')
  const inShell = useInBrowseShell()
  const state = useExhibition()
  const conferences = useConferences()
  const catalog = usePlaybooks()
  const play = usePlayExhibition()
  const [pending, setPending] = useState<Pending | null>(null)
  const teams = useMemo(() => teamIndex(conferences.data?.conferences ?? []), [conferences.data])

  const playbookName = useCallback(
    (kind: 'offense' | 'defense', key: string) => catalog.data?.[kind].find((p) => p.key === key)?.name ?? key,
    [catalog.data],
  )

  const run = (request: ExhibitionRequest, how: Pending) => {
    setPending(how)
    // Awaited on the mutation itself: the result is kept even if the page is left meanwhile.
    void play
      .mutateAsync(request)
      .then(
        (report) => {
          updateExhibition((current) => ({ game: { request, report }, view: 'result', tab: how === 'play' ? 'box' : current.tab }))
          window.scrollTo({ top: 0 })
        },
        () => undefined, // the error shows from the mutation's state
      )
      .finally(() => setPending(null))
  }

  const game = state.view === 'result' ? state.game : null
  return (
    <Stack gap="md">
      {!inShell && <Title order={2}>Exhibition</Title>}
      <VisuallyHidden aria-live="polite">
        {pending ? 'Playing the game…' : game ? `Final: ${game.report.away.school} ${game.report.away.score}, ${game.report.home.school} ${game.report.home.score}` : ''}
      </VisuallyHidden>
      {conferences.error ? (
        <WorldProblem error={conferences.error} onRetry={() => void conferences.refetch()} />
      ) : game ? (
        <Result
          game={game}
          pending={pending}
          error={play.error}
          playbookName={playbookName}
          onAgain={() => {
            const again = { ...game.request }
            delete again.seed // the server picks a new one
            run(again, 'again')
          }}
          onReplay={() => run({ ...game.request, seed: game.report.seed }, 'replay')}
          onChangeTeams={() => {
            play.reset()
            updateExhibition({ view: 'setup' })
            window.scrollTo({ top: 0 })
          }}
        />
      ) : !conferences.data ? (
        <Stack gap="md">
          <Skeleton h={150} radius="lg" />
          <Skeleton h={150} radius="lg" />
          <Skeleton h={120} radius="lg" />
        </Stack>
      ) : (
        <Setup
          setup={state.setup}
          conferences={conferences.data.conferences}
          teams={teams}
          catalog={catalog.data}
          catalogFailed={!!catalog.error}
          lastGame={state.game}
          pending={pending === 'play'}
          error={play.error}
          onPlay={(request) => run(request, 'play')}
        />
      )}
    </Stack>
  )
}

function Setup({ setup, conferences, teams, catalog, catalogFailed, lastGame, pending, error, onPlay }: {
  setup: ExhibitionSetup
  conferences: readonly Conference[]
  teams: TeamIndex
  catalog: PlaybookCatalog | undefined
  catalogFailed: boolean
  lastGame: PlayedGame | null
  pending: boolean
  error: Error | null
  onPlay: (request: ExhibitionRequest) => void
}) {
  const { phone } = useDevice()
  const request = requestFor(setup, catalog)
  const seedError = seedProblem(setup.seed)
  const swap = () => {
    const pb = setup.playbooks
    updateSetup({
      home: setup.away,
      away: setup.home,
      playbooks: { home_offense: pb.away_offense, home_defense: pb.away_defense, away_offense: pb.home_offense, away_defense: pb.home_defense },
    })
  }
  const hint = !setup.away || !setup.home ? 'Pick both teams to play.' : setup.home === setup.away ? 'A team can’t play itself.' : null
  const [coach, setCoach] = useState<'home' | 'away' | 'watch'>('home')

  return (
    <Stack gap="md">
      <Text className="cc-exh-intro">Any two teams, FBS or FCS, played on the spot: the final score, the box score and every play. It changes nothing in a career.</Text>
      {lastGame && <LastGame game={lastGame} />}
      <div className="cc-matchup">
        <TeamSlot side="away" setup={setup} conferences={conferences} teams={teams} catalog={catalog} />
        <div className="cc-matchup-at">
          <span className="cc-matchup-sign" aria-hidden="true">
            {setup.neutral ? 'vs' : 'at'}
          </span>
          <button type="button" className="cc-swap" aria-label="Swap home and away" title="Swap home and away" onClick={swap} disabled={!setup.home && !setup.away}>
            <SwapGlyph />
          </button>
        </div>
        <TeamSlot side="home" setup={setup} conferences={conferences} teams={teams} catalog={catalog} />
      </div>
      {catalogFailed && (
        <Text size="sm" c="dimmed">
          The playbooks can’t be listed right now: each team runs its own.
        </Text>
      )}
      <Card withBorder padding="md" className="cc-options">
        <Toggle
          checked={setup.neutral}
          onChange={(neutral) => updateSetup({ neutral })}
          label="Neutral site"
          description="No home field: neither side has the crowd behind it."
        />
        <TextInput
          className="cc-input"
          size="md"
          label="Seed"
          description="Optional. The same seed, teams and playbooks always play the same game."
          placeholder="Random"
          inputMode="numeric"
          autoComplete="off"
          maxLength={16}
          value={setup.seed}
          error={seedError}
          onChange={(e) => updateSetup({ seed: e.currentTarget.value.replace(/\s+/g, '') })}
        />
      </Card>
      <div className="cc-watch-row">
        <span className="cc-label">Watch it live, coaching</span>
        <Segmented
          label="Coach"
          grow
          options={[
            { value: 'home', label: 'Home' },
            { value: 'away', label: 'Away' },
            { value: 'watch', label: 'Just watch' },
          ]}
          value={coach}
          onChange={setCoach}
        />
      </div>
      <div className="cc-play-row">
        <Button size="lg" className="cc-play-button" fullWidth={phone} disabled={!request} loading={pending} onClick={() => request && onPlay(request)}>
          Play
        </Button>
        <WatchButton size="lg" variant="default" request={request ? { exhibition: request, user_side: coach === 'watch' ? null : coach } : null} />
        {hint && (
          <Text size="sm" c="dimmed">
            {hint}
          </Text>
        )}
      </div>
      {error && (
        <Alert color="red" variant="light" title="The game couldn’t be played">
          {errorText(error)}
        </Alert>
      )}
    </Stack>
  )
}

/** One side of the setup: its team, and its playbooks (the team's own unless one is picked). */
function TeamSlot({ side, setup, conferences, teams, catalog }: {
  side: Side
  setup: ExhibitionSetup
  conferences: readonly Conference[]
  teams: TeamIndex
  catalog: PlaybookCatalog | undefined
}) {
  return (
    <section className="cc-matchup-team" aria-label={side === 'home' ? 'Home team' : 'Away team'}>
      <TeamPicker
        side={side}
        value={setup[side]}
        taken={setup[otherSide(side)]}
        conferences={conferences}
        teams={teams}
        onPick={(key) => updateSetup(side === 'home' ? { home: key } : { away: key })}
      />
      <div className="cc-playbooks">
        <PlaybookSelect slot={`${side}_offense`} setup={setup} catalog={catalog} />
        <PlaybookSelect slot={`${side}_defense`} setup={setup} catalog={catalog} />
      </div>
    </section>
  )
}

function PlaybookSelect({ slot, setup, catalog }: { slot: PlaybookSlot; setup: ExhibitionSetup; catalog: PlaybookCatalog | undefined }) {
  const kind = KIND[slot]
  const options = catalog?.[kind] ?? []
  const value = setup.playbooks[slot] ?? ''
  const chosen = options.find((p) => p.key === value)
  const side = slot.startsWith('home') ? 'Home' : 'Away'
  return (
    <div className="cc-playbook">
      <NativeSelect
        className="cc-select"
        size="md"
        label={kind === 'offense' ? 'Offense' : 'Defense'}
        aria-label={`${side} ${kind} playbook`}
        value={chosen ? value : ''}
        disabled={!catalog}
        data={[{ value: '', label: 'Team default' }, ...options.map((p) => ({ value: p.key, label: p.name }))]}
        onChange={(e) => {
          const key = e.currentTarget.value
          updateSetup({ playbooks: { ...setup.playbooks, [slot]: key || undefined } })
        }}
      />
      {chosen && <p className="cc-playbook-note">{chosen.summary}</p>}
    </div>
  )
}

/** The last game played, a tap away while the teams are being changed. */
function LastGame({ game }: { game: PlayedGame }) {
  const { report } = game
  return (
    <button type="button" className="cc-last-game" onClick={() => updateExhibition({ view: 'result' })}>
      <span className="cc-label">Last game</span>
      <span className="cc-last-game-score">
        <TeamCrest abbr={report.away.abbr} colors={teamColors(report.away)} size={26} />
        <span>
          {report.away.abbr} {report.away.score}
        </span>
        <span className="cc-dim">–</span>
        <span>
          {report.home.score} {report.home.abbr}
        </span>
        <TeamCrest abbr={report.home.abbr} colors={teamColors(report.home)} size={26} />
      </span>
      <span className="cc-last-game-final">{finalLabel(report.overtimes)}</span>
    </button>
  )
}

function Result({ game, pending, error, playbookName, onAgain, onReplay, onChangeTeams }: {
  game: PlayedGame
  pending: Pending | null
  error: Error | null
  playbookName: (kind: 'offense' | 'defense', key: string) => string
  onAgain: () => void
  onReplay: () => void
  onChangeTeams: () => void
}) {
  const state = useExhibition()
  const { report } = game
  const busy = pending !== null
  return (
    <Stack gap="md">
      {error && (
        <Alert color="red" variant="light" title="The game couldn’t be played">
          {errorText(error)}
        </Alert>
      )}
      <GameReportView
        report={report}
        tab={state.tab}
        onTab={(tab) => updateExhibition({ tab })}
        side={state.playersSide}
        onSide={(playersSide) => updateExhibition({ playersSide })}
        playbookName={playbookName}
        busy={busy}
        actions={
          <div className="cc-game-actions">
            <div className="cc-game-buttons">
              <Button size="md" onClick={onAgain} loading={pending === 'again'} disabled={busy && pending !== 'again'}>
                Play again
              </Button>
              <Button size="md" variant="default" onClick={onReplay} loading={pending === 'replay'} disabled={busy && pending !== 'replay'}>
                Replay this game
              </Button>
              <Button size="md" variant="subtle" color="gray" className="cc-change" onClick={onChangeTeams} disabled={busy}>
                Change teams
              </Button>
            </div>
            <span className="cc-seed">
              {report.season} season · seed <span className="cc-seed-value">{report.seed}</span>
            </span>
          </div>
        }
      />
    </Stack>
  )
}

function SwapGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M8 4v15M4.5 15.5 8 19l3.5-3.5M16 20V5M12.5 8.5 16 5l3.5 3.5" />
    </svg>
  )
}
