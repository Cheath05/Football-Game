import { Alert, Card, NativeSelect, Skeleton, Stack, Text, Title } from '@mantine/core'

import { errorText } from '../api/client'
import { useNflFavorite, useSetNflFavorite } from '../api/nfl'

/** Settings: the user's favourite NFL team. Nothing when the world has no NFL. */
export default function FavoriteNflCard() {
  const favorite = useNflFavorite()
  const save = useSetNflFavorite()
  if (favorite.error) return null
  const team = (save.isPending ? save.variables : favorite.data?.team) ?? ''
  return (
    <Card withBorder padding="lg">
      <Stack gap="sm">
        <div>
          <Title order={3}>Favorite NFL team</Title>
          <Text size="sm" c="dimmed">
            Its last result and next game lead Home’s Around the NFL card, its news has a star, and Sim to can go to its next game. Its games are always played out in full, even with quick results
            on, so you can watch them again.
          </Text>
        </div>
        {!favorite.data ? (
          <Skeleton h={46} radius="md" />
        ) : (
          <NativeSelect
            className="cc-select"
            size="md"
            aria-label="Favorite NFL team"
            value={team}
            onChange={(e) => save.mutate(e.currentTarget.value || null)}
            data={[{ value: '', label: 'None' }, ...favorite.data.teams.map((t) => ({ value: t.key, label: `${t.school} ${t.nickname}` }))]}
          />
        )}
        {save.error && (
          <Alert color="red" variant="light">
            {errorText(save.error)}
          </Alert>
        )}
      </Stack>
    </Card>
  )
}
