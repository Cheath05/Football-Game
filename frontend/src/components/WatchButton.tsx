import { Alert, Button } from '@mantine/core'
import { useNavigate } from '@tanstack/react-router'

import { errorText } from '../api/client'
import { useStartLive } from '../api/hooks'
import type { LiveStartRequest } from '../api/types'

/** Opens a live game (POST /api/live) and goes to it. */
export default function WatchButton({ request, label = 'Watch', variant = 'filled', size = 'md', disabled = false, name }: {
  request: LiveStartRequest | null
  label?: string
  variant?: 'filled' | 'default' | 'light'
  size?: 'md' | 'lg'
  disabled?: boolean
  name?: string // what a screen reader says, where several buttons read the same
}) {
  const start = useStartLive()
  const navigate = useNavigate()
  return (
    <>
      <Button
        size={size}
        variant={variant}
        loading={start.isPending}
        disabled={disabled || !request}
        aria-label={name}
        onClick={() => request && void start.mutateAsync(request).then((out) => navigate({ to: '/live/$id', params: { id: out.live_id } }), () => undefined)}
      >
        {label}
      </Button>
      {start.error && (
        <Alert color="red" variant="light" className="cc-watch-error">
          {errorText(start.error)}
        </Alert>
      )}
    </>
  )
}
