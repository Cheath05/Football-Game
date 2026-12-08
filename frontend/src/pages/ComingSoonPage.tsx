import { Button, Card, Container, Stack, Text, Title } from '@mantine/core'
import { useNavigate } from '@tanstack/react-router'

import { useGame } from '../api/hooks'
import { NAV, type NavEntry, type NavPath } from '../nav'

/** A career page that arrives in a later milestone: which milestone, and what it brings. */
export default function ComingSoonPage({ to }: { to: NavPath }) {
  const game = useGame()
  const item: NavEntry | undefined = NAV.find((n) => n.to === to) // every page may have arrived
  const milestone = game.data?.roadmap.find((m) => m.id === item?.milestone)

  return (
    <Container size="sm" px={0} py="md">
      <Card withBorder padding="lg" className="cc-hero">
        <Stack gap="xs">
          {item?.milestone && <span className="cc-label">Coming in {item.milestone}</span>}
          <Title order={2}>{item?.label ?? 'Coming soon'}</Title>
          {milestone && (
            <Text c="dark.1">
              {milestone.title}: {milestone.summary}
            </Text>
          )}
        </Stack>
      </Card>
    </Container>
  )
}

/** An address the game has no page for. */
export function NotFoundPage() {
  const navigate = useNavigate()
  return (
    <Container size="sm" px={0} py="md">
      <Card withBorder padding="lg">
        <Stack gap="sm" align="flex-start">
          <Title order={2}>No such page</Title>
          <Text c="dimmed">This address isn’t part of the game.</Text>
          <Button onClick={() => void navigate({ to: '/' })}>Home</Button>
        </Stack>
      </Card>
    </Container>
  )
}
