// Adapted from footsim frontend/src/components/VersionTag.tsx @124b08b
import { Stack, Text, Tooltip } from '@mantine/core'

import { useHealth } from '../api/hooks'
import { useDevice } from '../lib/device'
import { dateTime } from '../lib/format'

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
export default function VersionTag() {
  const health = useHealth()
  const { touch } = useDevice()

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
    </>
  )

  return (
    <Stack gap={2} align="center">
      <Tooltip label={details} multiline maw={320} withArrow openDelay={300} disabled={touch}>
        <Text size="xs" c={data ? 'dimmed' : 'orange'} ta="center">
          {label}
        </Text>
      </Tooltip>
      {mismatch && (
        <Text size="xs" c="orange" ta="center" maw={320}>
          This page was built from {page}, the server runs {server}: rebuild the page and reload.
        </Text>
      )}
    </Stack>
  )
}
