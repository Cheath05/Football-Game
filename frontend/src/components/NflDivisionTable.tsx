import type { NflStandingsRow } from '../api/nfl'
import { clinchMark, pctText } from '../lib/nfl'
import StatTable, { type Column } from './game/StatTable'
import TeamCell from './TeamCell'

const RECORD: Column<NflStandingsRow>[] = [
  {
    label: 'W-L-T',
    title: 'Record (a tie counts half a win)',
    value: (r) => r.record,
    sorted: true,
  },
  { label: 'PCT', title: 'Winning percentage', value: (r) => pctText(r.pct) },
  { label: 'DIV', title: 'Division record', value: (r) => r.division },
]
const MORE: Column<NflStandingsRow>[] = [
  { label: 'CONF', title: 'Conference record', value: (r) => r.conference },
  { label: 'HOME', title: 'Home record', value: (r) => r.home },
  { label: 'AWAY', title: 'Away record', value: (r) => r.away },
  { label: 'PF', title: 'Points for', value: (r) => r.pf },
  { label: 'PA', title: 'Points against', value: (r) => r.pa },
  {
    label: 'DIFF',
    title: 'Point difference',
    value: (r) => (r.diff > 0 ? `+${r.diff}` : r.diff),
  },
  { label: 'STRK', title: 'Streak', value: (r) => r.streak || '–' },
]
const TEAM = {
  label: 'Team',
  value: (r: NflStandingsRow) => (
    <>
      <TeamCell team={r.team} rank={null} />
      {clinchMark(r.clinched) && (
        <span className="cc-nfl-mark" title={r.clinched === 'division' ? 'Clinched the division' : 'Clinched a playoff spot'}>
          {clinchMark(r.clinched)}
        </span>
      )}
    </>
  ),
}

/** A division's standings in order (the NFL's tiebreakers), z a division title, x a playoff spot. */
export default function NflDivisionTable({ name, rows, mine, full = true }: { name: string; rows: NflStandingsRow[]; mine?: string | null; full?: boolean }) {
  return <StatTable title={name} rows={rows} rowKey={(r) => r.team.key} first={TEAM} columns={full ? [...RECORD, ...MORE] : RECORD} empty="No teams." highlight={(r) => r.team.key === mine} />
}
