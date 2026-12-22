import { Button, NativeSelect, Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useTransactions, type MoveGroup } from '../api/nflFront'
import { useNflConferences } from '../api/hooks'
import NflMoves from '../components/NflMoves'
import { NflTabs } from '../components/NflNav'
import QueryProblem from '../components/QueryProblem'
import { clubName } from '../lib/nfl'
import { usePageHeader } from '../lib/pageHeader'

const GROUPS: { value: MoveGroup; label: string }[] = [
  { value: 'signings', label: 'Signings' },
  { value: 'trades', label: 'Trades' },
  { value: 'cuts', label: 'Cuts' },
  { value: 'tags', label: 'Tags and options' },
  { value: 'retirements', label: 'Retirements' },
  { value: 'draft', label: 'Draft' },
  { value: 'roster', label: 'Practice squad and IR' },
]

// The NFL's transactions, newest first, a page at a time: by kind, club and season, all kept in the
// address (?group=trades&team=…&season=…&offset=…).
export default function NflTransactionsPage() {
  usePageHeader('NFL transactions')
  const search = useSearch({ from: '/nfl/transactions' })
  const navigate = useNavigate({ from: '/nfl/transactions' })
  const moves = useTransactions(search)
  const nfl = useNflConferences()
  const data = moves.data
  const set = (next: Partial<typeof search>) => void navigate({ search: (s) => ({ ...s, offset: undefined, ...next }), replace: true })
  if (moves.error && !data) return <QueryProblem error={moves.error} onRetry={() => void moves.refetch()} />
  const teams = (nfl.data?.conferences ?? []).flatMap((c) => c.teams).sort((a, b) => clubName(a).localeCompare(clubName(b)))
  const end = data ? data.offset + data.moves.length : 0
  return (
    <Stack gap="md">
      <Title order={2}>NFL transactions</Title>
      <NflTabs />
      <div className="cc-rec-filters" role="group" aria-label="Filter the moves">
        <NativeSelect
          className="cc-select"
          label="Moves"
          size="md"
          value={search.group ?? ''}
          onChange={(e) => set({ group: (e.currentTarget.value || undefined) as MoveGroup | undefined })}
          data={[{ value: '', label: 'The main ones' }, ...GROUPS]}
        />
        <NativeSelect
          className="cc-select"
          label="Team"
          size="md"
          value={search.team ?? ''}
          onChange={(e) => set({ team: e.currentTarget.value || undefined })}
          data={[{ value: '', label: 'Every team' }, ...teams.map((t) => ({ value: t.key, label: clubName(t) }))]}
        />
        {data && data.seasons.length > 1 && (
          <NativeSelect
            className="cc-select"
            label="Season"
            size="md"
            value={String(search.season ?? '')}
            onChange={(e) => set({ season: Number(e.currentTarget.value) || undefined })}
            data={[{ value: '', label: 'Every season' }, ...data.seasons.map((s) => ({ value: String(s), label: String(s) }))]}
          />
        )}
      </div>
      {!data ? (
        <Skeleton h={420} radius="lg" />
      ) : data.moves.length === 0 ? (
        <Text c="dimmed">No moves yet.</Text>
      ) : (
        <>
          <Text size="sm" c="dimmed">
            {data.offset + 1}–{end} of {data.total.toLocaleString('en-US')}
          </Text>
          <NflMoves moves={data.moves} label="Transactions" />
          <div className="cc-nfl-pager">
            <Button variant="default" size="md" disabled={data.offset === 0} onClick={() => set({ offset: Math.max(0, data.offset - data.size) || undefined })}>
              Newer
            </Button>
            <Button variant="default" size="md" disabled={end >= data.total} onClick={() => set({ offset: data.offset + data.size })}>
              Older
            </Button>
          </div>
        </>
      )}
    </Stack>
  )
}
