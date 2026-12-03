// Adapted from footsim frontend/src/pages/StartPage.tsx @124b08b
import { ActionIcon, Alert, Badge, Button, Card, CheckIcon, Group, Modal, SimpleGrid, Skeleton, Stack, Text, Title } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { useState } from 'react'

import { errorText, unreachable } from '../api/client'
import { useDeleteSave, useGame, useLoadSave, useSaves, useWorld } from '../api/hooks'
import type { Milestone, MilestoneStatus, SaveSlot } from '../api/types'
import NewCareer from '../components/NewCareer'
import { Crest } from '../components/PhoneNav'
import VersionTag from '../components/VersionTag'
import { careerAbbr, careerDetail, careerName, careerSchool } from '../lib/career'
import { longDate, recently } from '../lib/format'
import { count, ratingsSource } from '../lib/players'

// The first screen: the game's name, the three career slots, the world careers start from, and
// the roadmap of what is built and what is coming. Also shown at /start with a career loaded, with
// a way back to it.
export default function StartPage({ hasCareer, error }: { hasCareer: boolean; error: Error | null }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const goHome = () => void navigate({ to: '/' })
  // With the server out of reach the sections have nothing to show, and the one message says why.
  const offline = error !== null && unreachable(error)

  return (
    <div className="cc-start">
      <header className="cc-start-hero">
        <FieldLines />
        <div className="cc-start-hero-inner">
          <Title order={1} className="cc-start-title">
            CFB <span className="cc-accent">Coach</span>
          </Title>
          <Text className="cc-start-tagline" mt={10}>
            Run a college football program: recruit, call plays, chase the playoff.
          </Text>
          {hasCareer && (
            <Button mt="lg" size="md" onClick={goHome}>
              Back to career
            </Button>
          )}
        </div>
      </header>
      <main className="cc-start-body">
        <Stack gap={36}>
          {error && (
            <Alert color="red" variant="light" title={offline ? 'No connection' : 'Something went wrong'}>
              <Stack gap="sm" align="flex-start">
                <Text size="sm">{errorText(error)}</Text>
                <Button variant="default" onClick={() => void client.invalidateQueries()}>
                  Try again
                </Button>
              </Stack>
            </Alert>
          )}
          <Careers offline={offline} onLoaded={goHome} />
          <World offline={offline} />
          <Roadmap offline={offline} />
        </Stack>
      </main>
      <footer className="cc-start-footer">
        <VersionTag />
      </footer>
    </div>
  )
}

/** A football field seen from above, drawn faintly behind the name: end zones, a line every five
 * yards, hash marks at every yard and the yard numbers along the top. It is cut to fit, so a phone
 * sees the middle of the field and a wide screen nearly all of it; it fades out towards the name. */
function FieldLines() {
  const x = (yard: number) => 100 + 10 * yard // the goal lines are at 100 and 1100
  let hashes = ''
  for (let yard = 1; yard < 100; yard++) {
    if (yard % 5 === 0) continue
    const at = x(yard)
    hashes += `M${at} 2v12M${at} 143v14M${at} 243v14M${at} 386v12`
  }
  const lines = Array.from({ length: 21 }, (_, i) => i * 5)
  const numbers = Array.from({ length: 9 }, (_, i) => (i + 1) * 10)
  return (
    <svg className="cc-start-field" viewBox="0 0 1200 400" preserveAspectRatio="xMidYMin slice" aria-hidden="true">
      <rect x="0" y="0" width="100" height="400" fill="currentColor" opacity="0.4" />
      <rect x="1100" y="0" width="100" height="400" fill="currentColor" opacity="0.4" />
      <g fill="none" stroke="currentColor">
        <rect x="1" y="1" width="1198" height="398" strokeWidth="3" />
        {lines.map((yard) => (
          <line key={yard} x1={x(yard)} y1="0" x2={x(yard)} y2="400" strokeWidth={yard % 50 === 0 ? 4 : 2} />
        ))}
        <path d={hashes} strokeWidth="2" />
      </g>
      <g fill="currentColor" opacity="0.75" textAnchor="middle" fontSize="44" fontWeight="700" style={{ fontFamily: 'var(--cc-heading)' }}>
        {numbers.map((yard) => (
          <text key={yard} x={x(yard)} y="84">
            {yard <= 50 ? yard : 100 - yard}
          </text>
        ))}
      </g>
    </svg>
  )
}

function SectionTitle({ id, children, aside }: { id: string; children: string; aside?: string | null }) {
  return (
    <Group justify="space-between" align="baseline" gap="xs">
      <Title order={3} id={id}>
        {children}
      </Title>
      {aside && (
        <Text size="sm" c="dimmed">
          {aside}
        </Text>
      )}
    </Group>
  )
}

/** The three save slots: each empty, or a career to load or delete. */
function Careers({ offline, onLoaded }: { offline: boolean; onLoaded: () => void }) {
  const saves = useSaves()
  const loadSave = useLoadSave()
  const deleteSave = useDeleteSave()
  // The save waiting for the player to confirm its deletion.
  const [deleting, setDeleting] = useState<SaveSlot | null>(null)
  // The empty slot a new career is being set up in.
  const [starting, setStarting] = useState<number | null>(null)
  const ignore = () => undefined
  // Go home once a career is loaded. Awaited on the mutation itself rather than through mutate's
  // onSuccess, which TanStack Query drops if this page unmounts first; errors show from its state.
  const load = (slot: number, autosave: boolean) => void loadSave.mutateAsync({ slot, autosave }).then(onLoaded, ignore)
  const loading = (slot: number, autosave: boolean) =>
    loadSave.isPending && loadSave.variables?.slot === slot && !!loadSave.variables.autosave === autosave

  if (offline && !saves.data) return null
  return (
    <Stack component="section" gap="sm" aria-labelledby="careers-title">
      <SectionTitle id="careers-title">Your careers</SectionTitle>
      {saves.error && (
        <Alert color="red" variant="light">
          {errorText(saves.error)}
        </Alert>
      )}
      <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
        {saves.isPending
          ? [1, 2, 3].map((n) => <Skeleton key={n} h={92} radius="lg" />)
          : (saves.data ?? []).map((slot) => (
              <SlotCard
                key={slot.slot}
                slot={slot}
                loading={loading(slot.slot, false)}
                loadingAutosave={loading(slot.slot, true)}
                busy={loadSave.isPending}
                onLoad={(autosave) => load(slot.slot, autosave)}
                onDelete={() => {
                  deleteSave.reset() // a new window, without an earlier attempt's error
                  setDeleting(slot)
                }}
                onNew={() => setStarting(slot.slot)}
              />
            ))}
      </SimpleGrid>
      <NewCareer slot={starting} onClose={() => setStarting(null)} onStarted={onLoaded} />
      {loadSave.error && (
        <Alert color="red" variant="light">
          {errorText(loadSave.error)}
        </Alert>
      )}
      <Modal opened={deleting !== null} onClose={() => setDeleting(null)} title="Delete this career?" centered>
        {deleting && (
          <Stack gap="md">
            <Text size="sm">
              Slot {deleting.slot}: <b>{careerName(deleting.meta)}</b>
              {careerDetail(deleting.meta) ? ` (${careerDetail(deleting.meta)})` : ''}. Its save, autosave and backups are
              deleted for good: this can’t be undone.
            </Text>
            {deleteSave.error && (
              <Alert color="red" variant="light">
                {errorText(deleteSave.error)}
              </Alert>
            )}
            <Group justify="flex-end" gap="xs">
              <Button variant="default" onClick={() => setDeleting(null)}>
                Keep it
              </Button>
              <Button
                color="red"
                loading={deleteSave.isPending}
                onClick={() => void deleteSave.mutateAsync(deleting.slot).then(() => setDeleting(null), ignore)}
              >
                Delete
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  )
}

function SlotCard({ slot, loading, loadingAutosave, busy, onLoad, onDelete, onNew }: {
  slot: SaveSlot
  loading: boolean
  loadingAutosave: boolean
  busy: boolean
  onLoad: (autosave: boolean) => void
  onDelete: () => void
  onNew: () => void
}) {
  const label = `Slot ${slot.slot}`
  if (!slot.has_save && !slot.has_autosave) {
    return (
      <Card component="article" withBorder padding="md" className="cc-slot" data-empty data-slot={slot.slot} aria-label={label}>
        <Group gap="md" wrap="nowrap">
          <span className="cc-slot-disc" aria-hidden="true">
            {slot.slot}
          </span>
          <div style={{ minWidth: 0 }}>
            <Text className="cc-num" fz={22} lh={1.1} tt="uppercase" c="dark.1">
              Empty
            </Text>
            <Text size="sm" c="dimmed" mt={2}>
              No career in this slot yet
            </Text>
          </div>
        </Group>
        <Button size="md" variant="light" mt="auto" disabled={busy} onClick={onNew} aria-label={`New career in slot ${slot.slot}`}>
          New career
        </Button>
      </Card>
    )
  }
  const school = careerSchool(slot.meta)
  const detail = careerDetail(slot.meta)
  return (
    <Card component="article" withBorder padding="md" className="cc-slot cc-hero" data-slot={slot.slot} aria-label={label}>
      <Group gap="md" wrap="nowrap" align="flex-start">
        {school ? (
          <Crest name={school} abbr={careerAbbr(slot.meta)} size={44} mine />
        ) : (
          <span className="cc-slot-disc" data-filled aria-hidden="true">
            {slot.slot}
          </span>
        )}
        <div style={{ flex: 1, minWidth: 0 }}>
          <Text className="cc-num" fz={22} lh={1.1} tt="uppercase" truncate>
            {school ?? 'Career'}
          </Text>
          {detail && (
            <Text size="sm" c="dimmed" lineClamp={2}>
              {detail}
            </Text>
          )}
          <Text size="xs" c="dimmed" mt={2}>
            {label}
            {slot.saved_at && (
              <>
                {' · '}
                <span style={{ whiteSpace: 'nowrap' }}>saved {recently(slot.saved_at)}</span>
              </>
            )}
          </Text>
        </div>
        <ActionIcon
          variant="subtle"
          color="red.5"
          size="lg"
          radius="xl"
          onClick={onDelete}
          aria-label={`Delete the career in slot ${slot.slot}`}
          style={{ flexShrink: 0 }}
        >
          <TrashIcon />
        </ActionIcon>
      </Group>
      <Group gap="xs" mt="auto" grow wrap="nowrap">
        {slot.has_save && (
          <Button size="md" px="sm" loading={loading} disabled={busy && !loading} onClick={() => onLoad(false)}>
            Load
          </Button>
        )}
        {slot.has_autosave && (
          <Button
            size="md"
            px="sm"
            variant="default"
            loading={loadingAutosave}
            disabled={busy && !loadingAutosave}
            onClick={() => onLoad(true)}
          >
            Load autosave
          </Button>
        )}
      </Group>
    </Card>
  )
}

function TrashIcon() {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 12.5h9l1-12.5M10.5 10.5v6M13.5 10.5v6" />
    </svg>
  )
}

/** The world every career starts from: built or not, where its ratings come from, how many teams
 * and players it has, and the ways in: browse its teams, or play an exhibition between any two. */
function World({ offline }: { offline: boolean }) {
  const world = useWorld()
  const game = useGame()
  const navigate = useNavigate()
  const error = world.error ?? game.error

  if (offline && !(world.data && game.data)) return null
  return (
    <Stack component="section" gap="sm" aria-labelledby="world-title">
      <SectionTitle id="world-title">The world</SectionTitle>
      <Card withBorder padding="md">
        {error ? (
          <Alert color="red" variant="light">
            {errorText(error)}
          </Alert>
        ) : !world.data || !game.data ? (
          <Stack gap="sm">
            <Skeleton h={22} w="40%" />
            <Skeleton h={16} />
            <Skeleton h={40} />
          </Stack>
        ) : (
          <Stack gap="md">
            <Group justify="space-between" align="center" wrap="nowrap" gap="sm">
              <Text className="cc-num" fz={24} lh={1.1} tt="uppercase">
                {world.data.season} season
              </Text>
              {world.data.built ? (
                <Badge color="green" variant="light" size="lg" leftSection={<CheckIcon size={10} />}>
                  Built
                </Badge>
              ) : (
                <Badge variant="default" c="dimmed" size="lg">
                  Not built yet
                </Badge>
              )}
            </Group>
            {world.data.built ? (
              <>
                <div className="cc-world-counts">
                  <Count label="FBS teams" value={world.data.teams_fbs} />
                  <Count label="FCS teams" value={world.data.teams_fcs} />
                  <Count label="Players" value={world.data.players} />
                </div>
                <div>
                  <div className="cc-label">Ratings</div>
                  <Text size="sm" fw={600} mt={2}>
                    {ratingsSource(world.data) ?? game.data.ratings_source}
                  </Text>
                </div>
                <Text size="sm" c="dark.1">
                  Every new career starts from this world, on {longDate(game.data.career_start)}.
                </Text>
                <div className="cc-world-actions">
                  <Button size="md" className="cc-world-browse" onClick={() => void navigate({ to: '/world' })} rightSection={<ArrowGlyph />}>
                    Browse teams
                  </Button>
                  <Button size="md" variant="default" className="cc-world-browse" onClick={() => void navigate({ to: '/exhibition' })} leftSection={<FootballGlyph />}>
                    Exhibition game
                  </Button>
                </div>
              </>
            ) : (
              <>
                <Text size="sm" c="dark.1">
                  M1 brings all 138 FBS teams with real CFB 27 ratings and the FCS schools.
                </Text>
                <div className="cc-facts">
                  <Fact label="First season" value={String(game.data.first_season)} />
                  <Fact label="Careers start" value={longDate(game.data.career_start)} />
                  <Fact label="Ratings" value={game.data.ratings_source} wide />
                </div>
              </>
            )}
          </Stack>
        )}
      </Card>
    </Stack>
  )
}

/** One of the world's counts, big: "138 / FBS teams". */
function Count({ label, value }: { label: string; value: number | null }) {
  return (
    <div>
      <Text className="cc-num" fz={30} lh={1}>
        {value === null ? '–' : count(value)}
      </Text>
      <div className="cc-label" style={{ marginTop: 4 }}>
        {label}
      </div>
    </div>
  )
}

function ArrowGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M5 12h13M13 6.5l5.5 5.5-5.5 5.5" />
    </svg>
  )
}

/** A football, laces up (the menu's exhibition icon). */
function FootballGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4.7 19.3C3.9 14.5 5.1 11.1 8.1 8.1S14.5 3.9 19.3 4.7C20.1 9.5 18.9 12.9 15.9 15.9S9.5 20.1 4.7 19.3Z" />
      <path d="m10 14 4-4M10.3 12.3l1.4 1.4M11.3 11.3l1.4 1.4M12.3 10.3l1.4 1.4" />
    </svg>
  )
}

function Fact({ label, value, wide = false }: { label: string; value: string; wide?: boolean }) {
  return (
    <div data-wide={wide || undefined}>
      <div className="cc-label">{label}</div>
      <Text size="sm" fw={600} mt={2}>
        {value}
      </Text>
    </div>
  )
}

/** The build plan, M0 to M9, with how far along each milestone is. */
function Roadmap({ offline }: { offline: boolean }) {
  const game = useGame()
  const roadmap = game.data?.roadmap ?? []
  const done = roadmap.filter((m) => m.status === 'done').length

  if (offline && !game.data) return null
  return (
    <Stack component="section" gap="sm" aria-labelledby="roadmap-title">
      <SectionTitle id="roadmap-title" aside={game.data ? `${done} of ${roadmap.length} done` : null}>
        Roadmap
      </SectionTitle>
      <Card withBorder padding="md">
        {game.error ? (
          <Alert color="red" variant="light">
            {errorText(game.error)}
          </Alert>
        ) : game.isPending ? (
          <Stack gap="md">
            {[1, 2, 3, 4].map((n) => (
              <Skeleton key={n} h={40} />
            ))}
          </Stack>
        ) : (
          <ol className="cc-roadmap">
            {roadmap.map((milestone) => (
              <MilestoneRow key={milestone.id} milestone={milestone} />
            ))}
          </ol>
        )}
      </Card>
    </Stack>
  )
}

function MilestoneRow({ milestone }: { milestone: Milestone }) {
  return (
    <li className="cc-milestone" data-status={milestone.status} aria-current={milestone.status === 'current' ? 'step' : undefined}>
      <span className="cc-milestone-id">{milestone.id}</span>
      <div className="cc-milestone-text">
        <Group justify="space-between" align="flex-start" gap="xs" wrap="nowrap">
          <Text className="cc-milestone-title" fw={700} lh={1.3}>
            {milestone.title}
          </Text>
          <StatusBadge status={milestone.status} />
        </Group>
        <Text className="cc-milestone-summary" c="dimmed" lh={1.4} mt={2}>
          {milestone.summary}
        </Text>
      </div>
    </li>
  )
}

function StatusBadge({ status }: { status: MilestoneStatus }) {
  const style = { flexShrink: 0 }
  if (status === 'done') {
    return (
      <Badge color="green" variant="light" leftSection={<CheckIcon size={9} />} style={style}>
        Done
      </Badge>
    )
  }
  if (status === 'current') {
    return (
      <Badge color="amber" variant="filled" style={style}>
        Building now
      </Badge>
    )
  }
  return (
    <Badge variant="default" c="dimmed" style={style}>
      Planned
    </Badge>
  )
}
