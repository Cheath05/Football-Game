import { Alert, Card, Skeleton, Stack, Text, Title } from '@mantine/core'

import { errorText } from '../api/client'
import { useQuickResults, useSetQuickResults } from '../api/league'
import Toggle from './Toggle'

/** Settings: quick results for the conferences the user doesn't follow (off by default). Those
 * games get the fast score model instead of a play-by-play sim, with box scores made up from the
 * score, so a week sims faster. His own conference, the ones he picks here, his own games, the
 * playoff and every game with an FCS team are always played out in full. */
export default function QuickResultsCard() {
  const quick = useQuickResults()
  const save = useSetQuickResults()
  const q = quick.data
  const pending = save.isPending ? save.variables : undefined
  const on = pending?.on ?? q?.on ?? false
  const followed = pending?.followed ?? q?.followed ?? []
  const set = (next: { on?: boolean; followed?: string[] }) => save.mutate({ on: next.on ?? on, followed: next.followed ?? followed })
  if (quick.error) return null
  return (
    <Card withBorder padding="lg">
      <Stack gap="sm">
        <div>
          <Title order={3}>Quick results</Title>
          <Text size="sm" c="dimmed">
            Sim the weeks faster. Games between two teams from conferences you don’t follow get a final score from the quick model instead of being played snap by snap, and their box
            scores are made up from that score. Leaders, the Heisman, awards and the draft still count them, but their stat lines are rougher, they have no play-by-play, and nobody
            gets hurt in them. Your own games, your conference, the ones you follow below, the playoff and games against FCS teams are always played out in full. The NFL’s regular-season games count as not followed unless you pick NFL; its playoffs and your favorite NFL team’s
            games are always played out in full.
          </Text>
        </div>
        {!q ? (
          <Skeleton h={56} radius="md" />
        ) : (
          <>
            <Toggle label="Quick results" description="For conferences you don’t follow. Off: every game is played out in full." checked={on} onChange={(value) => set({ on: value })} />
            {on && (
              <div className="cc-follow">
                <Text size="sm" c="dark.1" id="quick-follow">
                  {q.own ? `Conferences you follow (played in full). Yours, the ${q.conferences.find((c) => c.key === q.own)?.short_name ?? q.own}, always is.` : 'Who else you follow (played in full). Your own club’s games always are.'}
                </Text>
                <div className="cc-follow-list" role="group" aria-labelledby="quick-follow">
                  {q.conferences
                    .filter((c) => c.key !== q.own)
                    .map((c) => {
                      const picked = followed.includes(c.key)
                      return (
                        <button
                          key={c.key}
                          type="button"
                          className="cc-follow-chip"
                          aria-pressed={picked}
                          data-on={picked || undefined}
                          onClick={() => set({ followed: picked ? followed.filter((k) => k !== c.key) : [...followed, c.key] })}
                        >
                          {c.short_name}
                        </button>
                      )
                    })}
                </div>
              </div>
            )}
          </>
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
