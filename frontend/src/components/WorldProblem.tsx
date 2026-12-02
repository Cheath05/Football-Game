import { Alert, Button, Card, Group, Stack, Text, Title } from '@mantine/core'
import { useNavigate } from '@tanstack/react-router'

import { ApiError, errorText, unreachable } from '../api/client'

/** Why one of the world's pages has nothing to show: the world isn't built (or can't be read), the
 * team or player doesn't exist, or the server can't be reached or failed. */
export function WorldProblem({ error, onRetry, missing }: {
  error: Error
  onRetry: () => void
  missing?: string // what a 404 means here: "No such team"
}) {
  const navigate = useNavigate()
  const status = error instanceof ApiError && error.answered ? error.status : null
  if (status === 409 || (status === 404 && missing)) {
    const notBuilt = status === 409
    return (
      <Card withBorder padding="lg" className="cc-hero">
        <Stack gap="sm" align="flex-start">
          <Title order={2}>{notBuilt ? 'No world yet' : missing}</Title>
          <Text c="dark.1">{notBuilt ? capitalized(error.message) : 'It isn’t in this world. Pick one from the teams.'}</Text>
          <Group gap="xs">
            {!notBuilt && <Button onClick={() => void navigate({ to: '/world' })}>All teams</Button>}
            <Button variant={notBuilt ? 'filled' : 'default'} onClick={() => void navigate({ to: '/' })}>
              Start page
            </Button>
          </Group>
        </Stack>
      </Card>
    )
  }
  return (
    <Alert color="red" variant="light" title={unreachable(error) ? 'No connection' : 'Something went wrong'}>
      <Stack gap="sm" align="flex-start">
        <Text size="sm">{errorText(error)}</Text>
        <Button variant="default" onClick={onRetry}>
          Try again
        </Button>
      </Stack>
    </Alert>
  )
}

function capitalized(text: string): string {
  return text ? text[0].toUpperCase() + text.slice(1) + (/[.!?]$/.test(text) ? '' : '.') : text
}
