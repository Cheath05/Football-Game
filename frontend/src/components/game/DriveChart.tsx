import type { Drive, GameReport } from '../../api/types'
import { driveTime, periodLabel, periodName, teamColors } from '../../lib/gameReport'
import TeamCrest from '../TeamCrest'
import StatTable, { type Column } from './StatTable'
import { DriveResultTag } from './Tag'

/** The Drives tab: the drive chart, a row per possession in order, the team pinned on the left. */
export default function DriveChart({ report }: { report: GameReport }) {
  const columns: Column<Drive>[] = [
    { label: 'QTR', title: 'Period', value: (d) => <abbr title={periodName(d.period)}>{periodLabel(d.period)}</abbr> },
    { label: 'CLOCK', title: 'Clock when it began', value: (d) => d.start_clock ?? '–' },
    { label: 'START', title: 'Where it began', value: (d) => d.start, align: 'left' },
    { label: 'PLAYS', title: 'Plays', value: (d) => d.plays },
    { label: 'YDS', title: 'Yards', value: (d) => d.yards },
    { label: 'TIME', title: 'Time of possession', value: driveTime },
    { label: 'RESULT', title: 'How it ended', value: (d) => <DriveResultTag drive={d} />, align: 'left' },
    { label: 'PTS', title: 'Points', value: (d) => (d.points > 0 ? d.points : '') },
  ]
  const first = {
    label: 'Team',
    value: (d: Drive) => {
      const team = report[d.team]
      return (
        <span className="cc-drive-cell">
          <span className="cc-drive-n">{d.n}</span>
          <TeamCrest abbr={team.abbr} colors={teamColors(team)} size={26} />
          {team.abbr}
        </span>
      )
    },
  }
  return <StatTable title="Drive chart" rows={report.drives} rowKey={(d) => d.n} first={first} columns={columns} empty="No drives." />
}
