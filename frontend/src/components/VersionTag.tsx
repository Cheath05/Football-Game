// Adapted from footsim frontend/src/components/VersionTag.tsx @124b08b
import { Stack, Text, Tooltip, UnstyledButton } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { Suspense, lazy, useState } from 'react'

import { useHealth } from '../api/hooks'
import { useDevice } from '../lib/device'
import { dateTime } from '../lib/format'

// The window and its guide load the first time the tag is clicked, not with every page.
const WhatsNew = lazy(() => import('./WhatsNew'))

const UNKNOWN = 'unknown'

// A version number as shown ("v0.12"), or the commit where there isn't one (a copy without git).
function shown(version: string, commit: string): string {
  return version !== UNKNOWN ? `v${version}` : commit
}

// Two short hashes name the same commit when one starts with the other: git prints as many
// characters as the repository needs, so two checkouts can differ in length.
function sameCommit(a: string, b: string): boolean {
  return a.startsWith(b) || b.startsWith(a)
}

// Which build this is, for saying "I'm on v0.12": the server's version and commit. If the page was
// built from another commit (the server was updated and the page wasn't rebuilt, or the other way
// round) a line in orange says the page needs a rebuild. On a computer, hovering shows the details.
// Clicking it opens what's new in each version and the How to play guide (WhatsNew), which also has
// the line to copy into a bug report.
export default function VersionTag() {
  const health = useHealth()
  const { phone, touch } = useDevice()
  const [opened, { open, close }] = useDisclosure(false)
  const [wanted, setWanted] = useState(false) // opened at least once: keep it for the closing animation

  if (health.isPending) return null
  const data = health.data
  const page = __BUILD_COMMIT__
  const pageName = shown(__BUILD_VERSION__, page)
  const server = data?.commit || UNKNOWN
  const version = data?.version || UNKNOWN
  const mismatch = !!data && server !== UNKNOWN && page !== UNKNOWN && !sameCommit(server, page)

  let label: string
  if (!data) label = `page ${pageName} · server unreachable`
  else if (version === UNKNOWN && server === UNKNOWN) label = 'version unknown'
  else if (version === UNKNOWN) label = server
  else label = `v${version} · ${server}`

  const details = (
    <>
      <div>Server: {data ? `${shown(version, server)} (${server})` : "can't be reached"}</div>
      <div>
        Page: {pageName} ({page}), built {dateTime(__BUILD_TIME__)}
      </div>
      <div>Click for what&apos;s new and how to play.</div>
    </>
  )

  return (
    <Stack gap={2} align="center">
      <Tooltip label={details} multiline maw={320} withArrow openDelay={300} disabled={touch}>
        {/* On a phone or a touch screen the small line is padded out to 44 px (without moving
            anything) so it is easy to hit. */}
        <UnstyledButton
          className="cc-version-tag"
          data-big={phone || touch || undefined}
          onClick={() => {
            setWanted(true)
            open()
          }}
          aria-label={`What's new and how to play. ${label}`}
          aria-haspopup="dialog"
        >
          <Text component="span" size="xs" c={data ? 'dimmed' : 'orange'} ta="center">
            {label}
          </Text>
        </UnstyledButton>
      </Tooltip>
      {mismatch && (
        <Text size="xs" c="orange" ta="center" maw={320}>
          This page was built from {page}, the server runs {server}: rebuild the page and reload.
        </Text>
      )}
      {wanted && (
        <Suspense fallback={null}>
          <WhatsNew
            opened={opened}
            onClose={close}
            build={{ reachable: !!data, serverVersion: version !== UNKNOWN ? version : null, serverCommit: server !== UNKNOWN ? server : null, pageName, mismatch }}
          />
        </Suspense>
      )}
    </Stack>
  )
}
