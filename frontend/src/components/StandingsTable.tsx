import type { StandingsRow, StandingsTable as Table } from '../api/types'
import StatTable, { type Column } from './game/StatTable'
import TeamCell from './TeamCell'

const MORE: Column<StandingsRow>[] = [
  { label: 'PF', title: 'Points for', value: (r) => r.pf },
  { label: 'PA', title: 'Points against', value: (r) => r.pa },
  { label: 'STRK', title: 'Streak', value: (r) => r.streak || '–' },
]
const TEAM = { label: 'Team', value: (r: StandingsRow) => <TeamCell team={r.team} rank={r.team.rank} /> }

/** A conference's standings, best first, the player's team marked: the records (the one the table
 * is ordered by marked), and with ``full`` the points and the streak too. The server orders the rows:
 * conference record, then the conference's tiebreakers, then the overall record; before the first
 * conference game, the overall record. */
export default function StandingsTable({ table, mine, full = false, title }: { table: Table; mine?: string | null; full?: boolean; title?: string }) {
  const overall = table.ordered_by === 'overall'
  const records: Column<StandingsRow>[] = [
    { label: 'CONF', title: 'Conference record', value: (r) => `${r.conf_w}-${r.conf_l}`, sorted: !overall },
    { label: 'OVR', title: 'Overall record', value: (r) => `${r.w}-${r.l}`, sorted: overall },
  ]
  return (
    <StatTable
      title={title ?? table.name}
      note={overall ? 'By overall record until conference play starts' : 'By conference record, then tiebreakers'}
      rows={table.rows}
      rowKey={(r) => r.team.key}
      first={TEAM}
      columns={full ? [...records, ...MORE] : records}
      empty="No teams."
      highlight={(r) => r.team.key === mine}
    />
  )
}
