import { useId, useMemo, type CSSProperties } from 'react'

import type { GameReport, Play } from '../../api/types'
import {
  callText,
  driveSummary,
  leader,
  periodName,
  playsByPeriod,
  scoringPlays,
  situation,
  sortedTags,
  tagLabel,
  tagTone,
  teamColors,
  type PlayGroup,
} from '../../lib/gameReport'
import { markColors } from '../../lib/teamColors'
import TeamCrest from '../TeamCrest'
import Tag, { DriveResultTag } from './Tag'

/** The Plays tab: every play by period, and within a period by drive, each drive headed by its team,
 * how far it went and how it ended. A play shows its down and distance, where the ball was, the
 * clock and what happened; scores and turnovers stand out, and its tags are small badges. */
export default function PlayByPlay({ report }: { report: GameReport }) {
  const periods = useMemo(() => playsByPeriod(report), [report])
  const scored = useMemo(() => scoringPlays(report.plays), [report])
  const [awayColor, homeColor] = markColors(teamColors(report.away), teamColors(report.home))
  const id = useId()
  if (report.plays.length === 0) return <p className="cc-stat-empty">No plays.</p>
  return (
    <div className="cc-pbp">
      {periods.map((period) => (
        <section key={period.period} className="cc-pbp-period" aria-labelledby={`${id}-${period.period}`}>
          <h3 className="cc-pbp-period-title" id={`${id}-${period.period}`}>
            {periodName(period.period)}
          </h3>
          {period.groups.map((group, i) => (
            <DriveBlock
              key={i}
              report={report}
              group={group}
              scored={scored}
              color={group.drive ? (group.drive.team === 'home' ? homeColor : awayColor) : null}
            />
          ))}
        </section>
      ))}
    </div>
  )
}

function DriveBlock({ report, group, scored, color }: { report: GameReport; group: PlayGroup; scored: Set<number>; color: string | null }) {
  const drive = group.drive
  const team = drive ? report[drive.team] : null
  return (
    <div className="cc-drive" data-drive={drive?.n} style={color ? ({ '--cc-team': color } as CSSProperties) : undefined}>
      {drive && team && (
        <div className="cc-drive-head">
          <TeamCrest abbr={team.abbr} colors={teamColors(team)} size={30} />
          <div className="cc-drive-title">
            <span className="cc-drive-team">
              {team.abbr} drive {drive.n}
              {group.continued && <span className="cc-dim"> (continued)</span>}
            </span>
            <span className="cc-drive-sum">
              {driveSummary(drive)} · from {drive.start}
            </span>
          </div>
          <span className="cc-drive-result">
            <DriveResultTag drive={drive} />
            {drive.points > 0 && <span className="cc-drive-points">+{drive.points}</span>}
          </span>
        </div>
      )}
      <ol className="cc-plays">
        {group.plays.map((play) => (
          <PlayRow key={play.n} report={report} play={play} scored={scored.has(play.n)} />
        ))}
      </ol>
    </div>
  )
}

function PlayRow({ report, play, scored }: { report: GameReport; play: Play; scored: boolean }) {
  if (play.kind === 'period_end') {
    return (
      <li className="cc-play-divider" data-play={play.n}>
        {play.text}
      </li>
    )
  }
  const tags = sortedTags(play.tags)
  const turnover = play.tags.includes('turnover')
  return (
    <li className="cc-play" data-play={play.n} data-kind={play.kind} data-scoring={scored || undefined} data-turnover={turnover || undefined}>
      <div className="cc-play-head">
        <span className="cc-play-sit">{situation(play)}</span>
        {play.clock && <span className="cc-play-clock">{play.clock}</span>}
      </div>
      <p className="cc-play-text">{play.text}</p>
      {(tags.length > 0 || scored) && (
        <div className="cc-play-foot">
          {tags.map((tag) => (
            <Tag key={tag} tone={tagTone(tag)}>
              {tagLabel(tag)}
            </Tag>
          ))}
          {scored && <span className="cc-play-score">{leader(report, play.home, play.away)}</span>}
        </div>
      )}
      {play.call && <div className="cc-play-call">{callText(play.call)}</div>}
    </li>
  )
}
