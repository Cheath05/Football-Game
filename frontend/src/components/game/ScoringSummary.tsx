import { useId } from 'react'

import type { GameReport, ScoringPlay } from '../../api/types'
import { SCORE_KINDS, periodName, teamColors } from '../../lib/gameReport'
import TeamCrest from '../TeamCrest'
import Tag from './Tag'

/** The Scoring tab: every score by period, who scored, how, and the score after it (the visitors'
 * then the home team's, the scorer's in bold). */
export default function ScoringSummary({ report }: { report: GameReport }) {
  const id = useId()
  if (report.scoring.length === 0) return <p className="cc-stat-empty">No points were scored.</p>
  const periods: [number, ScoringPlay[]][] = []
  for (const score of report.scoring) {
    const last = periods.at(-1)
    if (last && last[0] === score.period) last[1].push(score)
    else periods.push([score.period, [score]])
  }
  return (
    <div className="cc-scoring">
      <div className="cc-scoring-cols" aria-hidden="true">
        <span>{report.away.abbr}</span>
        <span>{report.home.abbr}</span>
      </div>
      {periods.map(([period, scores]) => (
        <section key={period} aria-labelledby={`${id}-${period}`}>
          <h3 className="cc-pbp-period-title" id={`${id}-${period}`}>
            {periodName(period)}
          </h3>
          <ol className="cc-scoring-list">
            {scores.map((score, i) => {
              const team = report[score.team]
              return (
                <li key={i} className="cc-score-row" data-score={score.kind}>
                  <TeamCrest abbr={team.abbr} colors={teamColors(team)} size={34} />
                  <div className="cc-score-main">
                    <div className="cc-score-head">
                      <Tag tone="score">{SCORE_KINDS[score.kind] ?? score.kind}</Tag>
                      <span className="cc-score-team">{team.abbr}</span>
                      {score.clock && <span className="cc-play-clock">{score.clock}</span>}
                    </div>
                    <p className="cc-score-text">{score.text}</p>
                  </div>
                  <span className="cc-score-num" data-scored={score.team === 'away' || undefined} aria-hidden="true">
                    {score.away}
                  </span>
                  <span className="cc-score-num" data-scored={score.team === 'home' || undefined} aria-hidden="true">
                    {score.home}
                  </span>
                  <span className="cc-sr">
                    {report.away.abbr} {score.away}, {report.home.abbr} {score.home}
                  </span>
                </li>
              )
            })}
          </ol>
        </section>
      ))}
    </div>
  )
}
