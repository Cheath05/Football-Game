import type { StandingsRow, StandingsTable as Table } from '../api/types'
import StatTable, { type Column } from './game/StatTable'
import TeamCell from './TeamCell'

const RECORDS: Column<StandingsRow>[] = [
  { label: 'CONF', title: 'Conference record', value: (r) => `${r.conf_w}-${r.conf_l}` },
  { label: 'OVR', title: 'Overall record', value: (r) => `${r.w}-${r.l}` },
]
const MORE: Column<StandingsRow>[] = [
  { label: 'PF', title: 'Points for', value: (r) => r.pf },
  { label: 'PA', title: 'Points against', value: (r) => r.pa },
  { label: 'STRK', title: 'Streak', value: (r) => r.streak || '–' },
]
const TEAM = { label: 'Team', value: (r: StandingsRow) => <TeamCell team={r.team} rank={r.team.rank} /> }

/** A conference's standings, the player's team marked: the records, and with ``full`` the points
 * and the streak too. */
export default function StandingsTable({ table, mine, full = false, title }: { table: Table; mine?: string | null; full?: boolean; title?: string }) {
  return (
    <StatTable
      title={title ?? table.name}
      rows={table.rows}
      rowKey={(r) => r.team.key}
      first={TEAM}
      columns={full ? [...RECORDS, ...MORE] : RECORDS}
      empty="No teams."
      highlight={(r) => r.team.key === mine}
    />
  )
}
