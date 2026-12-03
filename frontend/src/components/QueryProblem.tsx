import { Alert, Button, Stack, Text } from '@mantine/core'

import { errorText, unreachable } from '../api/client'

/** Why one of the career's pages has nothing to show, and a way to try again. */
export default function QueryProblem({ error, onRetry }: { error: Error; onRetry: () => void }) {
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
