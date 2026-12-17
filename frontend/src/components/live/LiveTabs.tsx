import { useMemo, useState } from 'react'

import type { Drive, LiveTeam, PlanKey, Play, Side } from '../../api/types'
import type { LogEntry } from '../../lib/live/director'
import { callText, driveSummary, periodName, situation, sortedTags, tagLabel, tagTone } from '../../lib/gameReport'
import Segmented from '../Segmented'
import { LiveDepth, LivePlan } from './LiveManage'
import Tag, { DriveResultTag } from '../game/Tag'
import TeamCrest from '../TeamCrest'

type Tab = 'box' | 'plays' | 'drives' | 'depth' | 'plan'
const SCRIMMAGE = new Set<Play['kind']>(['run', 'pass', 'sack', 'scramble', 'kneel', 'spike'])
const RUSHES = new Set<Play['kind']>(['run', 'sack', 'scramble', 'kneel'])

interface Live {
  plays: number
  yards: number
  rush: [number, number]
  pass: [number, number]
  first: number
  third: [number, number]
  turnovers: number
  sacks: number
}

/** The game so far from the plays shown: what each team has done with the ball. */
function liveStats(log: LogEntry[]): Record<Side, Live> {
  const blank = (): Live => ({ plays: 0, yards: 0, rush: [0, 0], pass: [0, 0], first: 0, third: [0, 0], turnovers: 0, sacks: 0 })
  const stats = { home: blank(), away: blank() }
  for (const { play } of log) {
    const s = stats[play.offense]
    if (play.tags.includes('turnover')) s.turnovers++
    if (!SCRIMMAGE.has(play.kind)) continue
    s.plays++
    s.yards += play.yards
    if (RUSHES.has(play.kind)) s.rush = [s.rush[0] + 1, s.rush[1] + play.yards]
    else s.pass = [s.pass[0] + 1, s.pass[1] + play.yards]
    if (play.kind === 'sack') s.sacks++
    if (play.tags.includes('first_down')) s.first++
    if (play.down === 3) s.third = [s.third[0] + (play.tags.includes('first_down') || play.tags.includes('td') ? 1 : 0), s.third[1] + 1]
  }
  return stats
}

const ROWS: [string, (s: Live) => string][] = [
  ['First downs', (s) => String(s.first)],
  ['Total yards', (s) => String(s.yards)],
  ['Plays', (s) => String(s.plays)],
  ['Rushing (att-yds)', (s) => `${s.rush[0]}-${s.rush[1]}`],
  ['Passing (att-yds)', (s) => `${s.pass[0]}-${s.pass[1]}`],
  ['3rd down', (s) => `${s.third[0]}-${s.third[1]}`],
  ['Sacks taken', (s) => String(s.sacks)],
  ['Turnovers', (s) => String(s.turnovers)],
]

/** Under the field: the box score so far, the play log (newest first, highlights marked) and the
 * drives; in the user's career game, the depth chart and game plan too (read-only). */
export default function LiveTabs({ home, away, log, drives, manage = false, plan = null, onPlan, replays = [], onReplay }: {
  home: LiveTeam
  away: LiveTeam
  log: LogEntry[]
  drives: Drive[]
  manage?: boolean // the user's own career game: its depth chart too (M6)
  plan?: Partial<Record<PlanKey, number>> | null // the user's game plan, when he coaches a side
  onPlan?: (key: PlanKey, value: number) => void
  replays?: number[] // the snaps that can be replayed (the last few shown)
  onReplay?: (n: number) => void
}) {
  const [tab, setTab] = useState<Tab>('plays')
  const stats = useMemo(() => liveStats(log), [log])
  const kept = useMemo(() => new Set(replays), [replays])
  const teams = { home, away }
  return (
    <div className="cc-live-tabs">
      <div className="cc-game-tabs">
        <Segmented
          label="Live report"
          grow
          options={[
            { value: 'box', label: 'Box' },
            { value: 'plays', label: 'Plays' },
            { value: 'drives', label: 'Drives' },
            ...(manage ? [{ value: 'depth' as Tab, label: 'Depth' }] : []),
            ...(plan && onPlan ? [{ value: 'plan' as Tab, label: 'Plan' }] : []),
          ]}
          value={tab}
          onChange={setTab}
        />
      </div>
      {manage && tab === 'depth' && <LiveDepth />}
      {plan && onPlan && tab === 'plan' && <LivePlan plan={plan} onChange={onPlan} />}
      {tab === 'box' && (
        <div className="cc-box">
          <table className="cc-box-table">
            <caption className="cc-sr">The game so far</caption>
            <thead>
              <tr>
                <th scope="col" className="cc-box-team" data-side="away">
                  <span>{away.abbr}</span>
                </th>
                <th scope="col" className="cc-box-mid">
                  <span className="cc-sr">Stat</span>
                </th>
                <th scope="col" className="cc-box-team" data-side="home">
                  <span>{home.abbr}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {ROWS.map(([label, value]) => (
                <tr key={label}>
                  <td className="cc-box-val">{value(stats.away)}</td>
                  <th scope="row" className="cc-box-label">
                    {label}
                  </th>
                  <td className="cc-box-val">{value(stats.home)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {tab === 'plays' &&
        (log.length === 0 ? (
          <p className="cc-stat-empty">No plays yet.</p>
        ) : (
          <ol className="cc-plays cc-live-log" aria-label="Play log">
            {[...log].reverse().map(({ play, highlight }) => (
              <li key={play.n} className="cc-play" data-play={play.n} data-highlight={highlight || undefined} data-scoring={play.tags.includes('td') || play.tags.includes('fg') ? true : undefined}>
                <div className="cc-play-head">
                  <span className="cc-play-sit">
                    <TeamCrest abbr={teams[play.offense].abbr} colors={[teams[play.offense].color_primary, teams[play.offense].color_secondary]} size={18} /> {situation(play)}
                  </span>
                  <span className="cc-play-clock">{play.clock ?? periodName(play.period)}</span>
                </div>
                <p className="cc-play-text">{play.text}</p>
                {(play.tags.length > 0 || highlight) && (
                  <div className="cc-play-foot">
                    {highlight && <Tag tone="score">Highlight</Tag>}
                    {sortedTags(play.tags).map((t) => (
                      <Tag key={t} tone={tagTone(t)}>
                        {tagLabel(t)}
                      </Tag>
                    ))}
                  </div>
                )}
                {play.call && <div className="cc-play-call">{callText(play.call)}</div>}
                {onReplay && kept.has(play.n) && (
                  <button type="button" className="cc-live-log-replay" onClick={() => onReplay(play.n)}>
                    <span aria-hidden="true">↺</span> Replay
                  </button>
                )}
              </li>
            ))}
          </ol>
        ))}
      {tab === 'drives' &&
        (drives.length === 0 ? (
          <p className="cc-stat-empty">No drives finished yet.</p>
        ) : (
          <div className="cc-live-drives">
            {[...drives].reverse().map((drive) => (
              <div key={drive.n} className="cc-drive-head cc-live-drive">
                <TeamCrest abbr={teams[drive.team].abbr} colors={[teams[drive.team].color_primary, teams[drive.team].color_secondary]} size={30} />
                <div className="cc-drive-title">
                  <span className="cc-drive-team">
                    {teams[drive.team].abbr} drive {drive.n}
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
            ))}
          </div>
        ))}
    </div>
  )
}
