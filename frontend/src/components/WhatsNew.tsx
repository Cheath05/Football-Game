// Adapted from footsim frontend/src/components/WhatsNew.tsx @124b08b
import { Accordion, Alert, Badge, Button, Collapse, List, Loader, Modal, Paper, ScrollArea, Stack, Tabs, Text, TextInput } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useState } from 'react'

import { useChangelog } from '../api/hooks'
import type { Changelog, ChangelogEntry } from '../api/types'
import { useDevice } from '../lib/device'
import { dateTime, longDate } from '../lib/format'
import { HELP_TOPICS, type HelpBlock, matchingTopics } from '../lib/help'

const UNKNOWN = 'unknown'

// What is above the list in the window: its title bar, the "You're on" line with its buttons and
// the tab bar. The list gets the rest of the window's height and scrolls inside it, so the tabs
// and the copy button stay in view. The build details, when open, take more room; the guide's
// search box takes some of the list's.
const CHROME = { phone: '15.25rem', computer: '14rem' }
const DETAILS = '6.5rem'
const SEARCH = '3.5rem'
const SAFE = 'env(safe-area-inset-top) - env(safe-area-inset-bottom)'

function versionKey(version: string): [number, number] {
  const [major, minor] = version.split('.').map(Number)
  return [major || 0, minor || 0]
}

// Negative when `a` is the older version.
function compareVersions(a: string, b: string): number {
  const [a1, a2] = versionKey(a)
  const [b1, b2] = versionKey(b)
  return a1 - b1 || a2 - b2
}

async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    // fall through to the textarea route
  }
  // The clipboard API needs a secure page (https or localhost); over plain http, select and copy.
  const box = document.createElement('textarea')
  box.value = text
  box.setAttribute('readonly', '')
  box.style.position = 'fixed'
  box.style.opacity = '0'
  document.body.appendChild(box)
  box.select()
  try {
    return document.execCommand('copy')
  } catch {
    return false
  } finally {
    document.body.removeChild(box)
  }
}

function Bullets({ items }: { items: string[] }) {
  return (
    <List size="sm" spacing={4}>
      {items.map((item) => (
        <List.Item key={item} style={{ overflowWrap: 'anywhere' }}>
          {item}
        </List.Item>
      ))}
    </List>
  )
}

function Entry({ entry, note, current }: { entry: ChangelogEntry; note: string | null; current: boolean }) {
  return (
    <Paper
      withBorder
      p="sm"
      radius="md"
      data-testid="changelog-entry"
      data-current={current || undefined}
      style={current ? { borderColor: 'var(--mantine-primary-color-filled)', borderWidth: 2 } : undefined}
    >
      <Stack gap={6}>
        <div>
          <Badge variant={current ? 'filled' : 'light'} radius="sm" size="lg" tt="none" mr="xs" style={{ verticalAlign: 'middle' }}>
            v{entry.version}
          </Badge>
          <Text span fw={600} style={{ verticalAlign: 'middle', overflowWrap: 'anywhere' }}>
            {entry.title}
          </Text>
          <Text span size="xs" c="dimmed" ml="xs" style={{ verticalAlign: 'middle', whiteSpace: 'nowrap' }}>
            {longDate(entry.date)}
          </Text>
        </div>
        {note && (
          <Text size="xs" fw={600} c={current ? 'teal' : 'dimmed'}>
            {note}
          </Text>
        )}
        <Bullets items={entry.changes} />
      </Stack>
    </Paper>
  )
}

// Every version, newest first. `running` is the version the game runs ("0.10"), or null where it
// has no number: the entry for it is marked, or the newest one before it where it has none.
function Versions({ changelog, running, maxHeight }: { changelog: ReturnType<typeof useChangelog>; running: string | null; maxHeight: string | undefined }) {
  if (changelog.isPending) return <Loader size="sm" />
  if (changelog.error || !changelog.data) {
    return <Alert color="red">The update log couldn&apos;t be loaded{changelog.error ? `: ${changelog.error.message}` : ''}.</Alert>
  }
  const entries = changelog.data.entries
  const here = running ? entries.find((entry) => compareVersions(entry.version, running) <= 0) : undefined
  return (
    <ScrollArea.Autosize mah={maxHeight} type="auto" offsetScrollbars>
      <Stack gap="sm">
        <Text size="xs" c="dimmed">
          Newest first. A version that isn&apos;t listed changed nothing you&apos;d see in the game.
        </Text>
        {entries.map((entry) => {
          const newer = running !== null && compareVersions(entry.version, running) > 0
          const current = entry === here
          const note = current
            ? entry.version === running
              ? `You're on this version`
              : `The latest update you have (you're on v${running})`
            : newer
              ? 'Not in your copy of the game yet'
              : null
          return <Entry key={entry.version} entry={entry} note={note} current={current} />
        })}
      </Stack>
    </ScrollArea.Autosize>
  )
}

function Blocks({ blocks }: { blocks: HelpBlock[] }) {
  return (
    <Stack gap="xs">
      {blocks.map((block, i) =>
        typeof block === 'string' ? (
          <Text key={i} size="sm" style={{ overflowWrap: 'anywhere' }}>
            {block}
          </Text>
        ) : (
          <Bullets key={i} items={block} />
        ),
      )}
    </Stack>
  )
}

// How to play, a section at a time, with a search box: the list of sections is the contents.
function Guide({ maxHeight }: { maxHeight: string | undefined }) {
  const { phone, touch } = useDevice()
  const [query, setQuery] = useState('')
  const topics = matchingTopics(HELP_TOPICS, query)
  const searching = query.trim() !== ''
  return (
    <Stack gap="xs">
      <TextInput
        type="search"
        placeholder="Search the guide"
        aria-label="Search the guide"
        size={phone || touch ? 'md' : 'sm'}
        value={query}
        onChange={(event) => setQuery(event.currentTarget.value)}
      />
      <ScrollArea.Autosize mah={maxHeight && `calc(${maxHeight} - ${SEARCH})`} type="auto" offsetScrollbars>
        {topics.length === 0 ? (
          <Text size="sm" c="dimmed">
            Nothing in the guide matches &ldquo;{query.trim()}&rdquo;.
          </Text>
        ) : (
          // Remounted as the search changes, so a single match opens by itself.
          <Accordion key={searching ? query : 'all'} variant="separated" defaultValue={searching && topics.length === 1 ? topics[0].id : null}>
            {topics.map((topic) => (
              <Accordion.Item key={topic.id} value={topic.id} data-testid="help-topic">
                <Accordion.Control>
                  <Text span display="block" fw={600} size="sm">
                    {topic.title}
                  </Text>
                  <Text span display="block" size="xs" c="dimmed">
                    {topic.summary}
                  </Text>
                </Accordion.Control>
                <Accordion.Panel>
                  <Blocks blocks={topic.blocks} />
                </Accordion.Panel>
              </Accordion.Item>
            ))}
          </Accordion>
        )}
      </ScrollArea.Autosize>
    </Stack>
  )
}

// The build, for the details and the bug-report line: the server's (from the update log's answer,
// else what the version tag knew from /api/health) and the page's own.
function buildFacts(build: BuildProps, log: Changelog | undefined) {
  const version = log?.version ?? build.serverVersion ?? UNKNOWN
  const commit = log?.commit ?? build.serverCommit ?? UNKNOWN
  const name = version !== UNKNOWN ? `v${version}` : commit
  const dirty = log?.dirty ? '+' : ''
  const date = log && log.commit_date !== UNKNOWN ? log.commit_date : null
  const branch = log?.branch ?? UNKNOWN
  const summary = build.mismatch
    ? `CFB Coach server ${name}${dirty} (${commit}) / page ${build.pageName} (${__BUILD_COMMIT__}) (${branch}) built ${__BUILD_TIME__}`
    : `CFB Coach ${name === UNKNOWN ? build.pageName : name}${dirty} (${commit === UNKNOWN ? __BUILD_COMMIT__ : commit}, ${branch}) built ${__BUILD_TIME__}`
  return { version, commit, name, dirty, date, branch, summary }
}

function Body({ build, scrolls }: { build: BuildProps; scrolls: boolean }) {
  const { phone, touch } = useDevice()
  const changelog = useChangelog(true)
  const [tab, setTab] = useState<string | null>('new')
  const [showDetails, setShowDetails] = useState(false)
  const [copied, setCopied] = useState(false)
  const facts = buildFacts(build, changelog.data)
  const running = facts.version !== UNKNOWN ? facts.version : null

  let heading: string
  if (!build.reachable) heading = `This page is ${build.pageName}. The game's server can't be reached.`
  else if (facts.name === UNKNOWN) heading = "This copy of the game doesn't say which version it is."
  else heading = `You're on ${facts.name}${facts.dirty}${facts.date ? ` · ${longDate(facts.date)}` : ''}`

  const copy = () => {
    void copyText(facts.summary).then((ok) => {
      if (!ok) return
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    })
  }

  // The part under the tab bar: the rest of the window, less what is above it. (On a screen too
  // short for that, the whole window scrolls instead.)
  const above = `${phone ? CHROME.phone : CHROME.computer}${showDetails ? ` - ${DETAILS}` : ''}`
  const maxHeight = !scrolls ? undefined : phone ? `calc(100dvh - ${above} - ${SAFE})` : `calc(90dvh - ${above})`
  const big = phone || touch
  return (
    <Stack gap="xs">
      <Stack gap={4}>
        <Text fw={600} style={{ overflowWrap: 'anywhere' }}>
          {heading}
        </Text>
        {build.mismatch && (
          <Text size="xs" c="orange">
            The page and the server are on different builds: reload the page, or rebuild it.
          </Text>
        )}
        <div className="cc-whatsnew-actions">
          <Button variant="default" size={big ? 'sm' : 'compact-sm'} onClick={copy}>
            {copied ? 'Copied' : 'Copy for a bug report'}
          </Button>
          <Button variant="subtle" color="gray" size={big ? 'sm' : 'compact-sm'} aria-expanded={showDetails} onClick={() => setShowDetails((open) => !open)}>
            {showDetails ? 'Hide build details' : 'Build details'}
          </Button>
        </div>
        <Collapse expanded={showDetails}>
          <Text component="div" size="xs" c="dimmed" pt={4} data-testid="build-details" style={{ overflowWrap: 'anywhere' }}>
            <div>
              Version: {facts.name}
              {facts.dirty && ' (files changed since)'}
            </div>
            <div>Branch: {facts.branch}</div>
            <div>Commit: {facts.commit}</div>
            {facts.date && <div>Committed: {dateTime(facts.date)}</div>}
            <div>
              Page built at {build.pageName} ({__BUILD_COMMIT__}): {dateTime(__BUILD_TIME__)}
            </div>
            <div>For a bug report: {facts.summary}</div>
          </Text>
        </Collapse>
      </Stack>
      <Tabs value={tab} onChange={setTab} keepMounted={false}>
        <Tabs.List grow>
          <Tabs.Tab value="new">What&apos;s new</Tabs.Tab>
          <Tabs.Tab value="guide">How to play</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="new" pt="sm">
          <Versions changelog={changelog} running={running} maxHeight={maxHeight} />
        </Tabs.Panel>
        <Tabs.Panel value="guide" pt="sm">
          <Guide maxHeight={maxHeight} />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}

/** What the version tag knows of the build. */
export interface BuildProps {
  /** The server answered /api/health. */
  reachable: boolean
  /** The server's MAJOR.MINOR ("0.10"), or null where it has none. */
  serverVersion: string | null
  serverCommit: string | null
  /** The page's own version, as shown ("v0.10"), or its commit. */
  pageName: string
  /** The page and the server are on different commits. */
  mismatch: boolean
}

// Opened from the version tag: what changed in each version (the one the game runs marked), and
// how to play. The line to paste into a bug report is copied from here. On a phone (or a screen as
// short as one held sideways) it fills the screen.
export default function WhatsNew({ opened, onClose, build }: { opened: boolean; onClose: () => void; build: BuildProps }) {
  const { phone } = useDevice()
  const short = useMediaQuery('(max-height: 31.25em)', false, { getInitialValueInEffect: false })
  const full = phone || !!short
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title="What's new and how to play"
      fullScreen={full}
      centered={!full}
      size="lg"
      classNames={{ content: 'cc-whatsnew' }}
      closeButtonProps={{ 'aria-label': 'Close', size: full ? 44 : undefined }}
      // Clear of the notch and the home bar in the iPhone app.
      styles={{
        header: { paddingTop: 'calc(var(--mantine-spacing-md) + env(safe-area-inset-top))' },
        body: { paddingBottom: 'calc(var(--mantine-spacing-md) + env(safe-area-inset-bottom))' },
      }}
    >
      <Body build={build} scrolls={!short} />
    </Modal>
  )
}
