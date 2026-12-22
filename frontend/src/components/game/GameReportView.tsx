import type { ReactNode } from 'react'

import type { GameReport, Side } from '../../api/types'
import type { ResultTab } from '../../lib/exhibition'
import Segmented from '../Segmented'
import DriveChart from './DriveChart'
import PlayByPlay from './PlayByPlay'
import PlayerStats from './PlayerStats'
import { LineScore, Scoreboard } from './Scoreboard'
import ScoringSummary from './ScoringSummary'
import TeamStats from './TeamStats'

const TABS: { value: ResultTab; label: string }[] = [
  { value: 'box', label: 'Box' },
  { value: 'players', label: 'Players' },
  { value: 'plays', label: 'Plays' },
  { value: 'drives', label: 'Drives' },
  { value: 'scoring', label: 'Scoring' },
]

/** A played game: the scoreboard and line score, then its report a tab at a time (box score,
 * players, play-by-play, drive chart, scoring; the last three only when the report has them).
 * ``actions`` go between the two (the exhibition's play again, replay and change teams). */
/** Whether the report has anything for a tab: a report rebuilt from a box score has no plays, drives
 * or scoring. */
function hasTab(report: GameReport, tab: ResultTab): boolean {
  if (tab === 'plays') return report.plays.length > 0
  if (tab === 'drives') return report.drives.length > 0
  if (tab === 'scoring') return report.scoring.length > 0
  return true
}

export default function GameReportView({ report, tab: asked, onTab, side, onSide, playbookName, actions, boxNote, busy = false }: {
  report: GameReport
  tab: ResultTab
  onTab: (tab: ResultTab) => void
  side: Side // whose players the Players tab shows
  onSide: (side: Side) => void
  playbookName: (kind: 'offense' | 'defense', key: string) => string
  actions?: ReactNode
  boxNote?: string // said when there's only a box score
  busy?: boolean // a new game is on its way: this one is dimmed
}) {
  const tabs = TABS.filter((t) => hasTab(report, t.value))
  const tab = tabs.some((t) => t.value === asked) ? asked : 'box'
  const boxOnly = tabs.length < TABS.length
  return (
    <div className="cc-game" data-busy={busy || undefined} aria-busy={busy || undefined}>
      <Scoreboard report={report} />
      <LineScore report={report} />
      {actions}
      <div className="cc-game-tabs">
        <Segmented label="Game report" options={tabs} value={tab} onChange={onTab} grow />
      </div>
      {boxOnly && <p className="cc-stat-empty">{boxNote ?? 'The box score only: the play-by-play is kept for your own games.'}</p>}
      <div className="cc-game-tab" data-tab={tab}>
        {tab === 'box' && <TeamStats report={report} playbookName={playbookName} />}
        {tab === 'players' && <PlayerStats report={report} side={side} onSide={onSide} />}
        {tab === 'plays' && <PlayByPlay report={report} />}
        {tab === 'drives' && <DriveChart report={report} />}
        {tab === 'scoring' && <ScoringSummary report={report} />}
      </div>
    </div>
  )
}
