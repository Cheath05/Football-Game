import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { useRecords } from '../api/hooks'
import type { RecordKind } from '../api/types'
import HonourRow from '../components/HonourRow'
import PageBack from '../components/PageBack'
import QueryProblem from '../components/QueryProblem'
import Segmented from '../components/Segmented'
import { shortDate } from '../lib/games'
import { usePageHeader } from '../lib/pageHeader'

type Scope = 'program' | 'fbs'

// Records (M9): single-game, single-season and career, the top five in each category, for the
// user's program or the whole FBS, since the career began.
export default function RecordsPage() {
  usePageHeader('Records', '/history')
  const search = useSearch({ from: '/records' })
  const navigate = useNavigate({ from: '/records' })
  const scope: Scope = search.scope ?? 'program'
  const kind: RecordKind = search.kind ?? 'game'
  const records = useRecords(scope)

  if (records.error) return <QueryProblem error={records.error} onRetry={() => void records.refetch()} />
  const r = records.data
  if (!r) return <Skeleton h={480} radius="lg" />
  const set = (next: { scope?: 'fbs'; kind?: RecordKind }) => void navigate({ search: (s) => ({ ...s, ...next }), replace: true })
  const shown = r.kinds.find((k) => k.kind === kind) ?? r.kinds[0]
  const value = (v: number) => (Number.isInteger(v) ? v.toLocaleString('en-US') : v.toFixed(1))
  return (
    <Stack gap="lg" className="cc-honours">
      <PageBack parent="/history" />
      <Title order={2}>Records</Title>
      <Segmented
        label="Whose records"
        grow
        options={[
          { value: 'program' as Scope, label: r.team && r.scope === 'program' ? r.team.school : 'Your program' },
          { value: 'fbs' as Scope, label: 'FBS' },
        ]}
        value={scope}
        onChange={(s) => set({ scope: s === 'fbs' ? 'fbs' : undefined })}
      />
      <Segmented
        label="Kind of record"
        variant="chips"
        grow
        options={r.kinds.map((k) => ({ value: k.kind, label: k.label }))}
        value={shown.kind}
        onChange={(k) => set({ kind: k === 'game' ? undefined : k })}
      />
      <Text size="sm" c="dimmed">
        Kept since the career began in {r.since}.
      </Text>
      <div className="cc-record-grid">
        {shown.stats.map((s) => (
          <section key={s.stat} className="cc-stat-section cc-record" data-stat={s.stat} aria-labelledby={`record-${s.stat}`}>
            <h3 className="cc-record-title" id={`record-${s.stat}`}>
              {s.label}
            </h3>
            {s.entries.length === 0 ? (
              <p className="cc-stat-empty">No record yet.</p>
            ) : (
              <ol className="cc-honours-list" aria-label={`${s.label}: ${shown.label.toLowerCase()} record`}>
                {s.entries.map((e) => (
                  <li key={e.rank}>
                    <HonourRow
                      lead={e.rank}
                      player={e.player}
                      team={e.team}
                      line={shown.kind === 'game' && e.date ? `${shortDate(e.date)}, ${e.date.slice(0, 4)}` : String(e.season)}
                      figure={value(e.value)}
                      mine={r.scope === 'fbs' && e.team?.key === r.team?.key}
                    />
                  </li>
                ))}
              </ol>
            )}
          </section>
        ))}
      </div>
    </Stack>
  )
}
