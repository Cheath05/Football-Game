import { Button, Card, Container, Stack, Text, Title } from '@mantine/core'
import { useNavigate } from '@tanstack/react-router'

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
