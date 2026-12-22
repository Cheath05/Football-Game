import type { GameReport, TeamStats as Stats } from '../../api/types'
import { average, clockTime, periodName, rate, teamColors } from '../../lib/gameReport'
import { markColors } from '../../lib/teamColors'
import TeamCrest from '../TeamCrest'
import PlayerName from './PlayerName'

interface Row {
  label: string
  value: (s: Stats) => string
  note?: (s: Stats) => string | null // small, after the value: a conversion rate
  bar?: (s: Stats) => number // a bar under the label splits this between the teams
  when?: (s: Stats) => boolean // shown only when either team has it (two-point tries)
}

// The team stats, in the order a box score reads: the offense, how it converted, what it gave away,
// the kicking game, then the clock.
const SECTIONS: { title: string; rows: Row[] }[] = [
  {
    title: 'Offense',
    rows: [
      { label: 'First downs', value: (s) => String(s.first_downs), bar: (s) => s.first_downs },
      { label: 'Rush-pass-penalty', value: (s) => `${s.first_downs_rush}-${s.first_downs_pass}-${s.first_downs_penalty}` },
      { label: 'Total yards', value: (s) => String(s.total_yards), bar: (s) => Math.max(0, s.total_yards) },
      { label: 'Plays', value: (s) => String(s.plays) },
      { label: 'Yards per play', value: (s) => s.yards_per_play.toFixed(1), bar: (s) => Math.max(0, s.yards_per_play) },
      { label: 'Rushing (att-yds)', value: (s) => `${s.rush_att}-${s.rush_yds}`, bar: (s) => Math.max(0, s.rush_yds) },
      { label: 'Rushing TDs', value: (s) => String(s.rush_td) },
      { label: 'Passing (comp-att-yds)', value: (s) => `${s.pass_comp}-${s.pass_att}-${s.pass_yds}`, bar: (s) => Math.max(0, s.pass_yds) },
      { label: 'Passing TD-INT', value: (s) => `${s.pass_td}-${s.pass_int}` },
      { label: 'Sacks taken (no.-yds)', value: (s) => `${s.sacked}-${s.sacked_yds}` },
    ],
  },
  {
    title: 'Conversions',
    rows: [
      { label: '3rd down', value: (s) => `${s.third_conv}-${s.third_att}`, note: (s) => (s.third_att ? rate(s.third_conv, s.third_att) : null) },
      { label: '4th down', value: (s) => `${s.fourth_conv}-${s.fourth_att}`, note: (s) => (s.fourth_att ? rate(s.fourth_conv, s.fourth_att) : null) },
      { label: 'Red zone (TD-trips)', value: (s) => `${s.red_zone_td}-${s.red_zone_att}` },
    ],
  },
  {
    title: 'Penalties and turnovers',
    rows: [
      { label: 'Penalties (no.-yds)', value: (s) => `${s.penalties}-${s.penalty_yds}` },
      { label: 'Turnovers', value: (s) => String(s.turnovers) },
      { label: 'Fumbles (no.-lost)', value: (s) => `${s.fumbles}-${s.fumbles_lost}` },
    ],
  },
  {
    title: 'Kicking',
    rows: [
      { label: 'Field goals', value: (s) => `${s.fg_made}-${s.fg_att}` },
      { label: 'Extra points', value: (s) => `${s.xp_made}-${s.xp_att}` },
      { label: '2-point tries', value: (s) => `${s.two_made}-${s.two_att}`, when: (s) => s.two_att > 0 },
      { label: 'Punts (no.-avg)', value: (s) => `${s.punts}-${average(s.punt_yds, s.punts)}` },
      { label: 'Kick returns (no.-yds)', value: (s) => `${s.kick_returns}-${s.kick_return_yds}` },
      { label: 'Punt returns (no.-yds)', value: (s) => `${s.punt_returns}-${s.punt_return_yds}` },
    ],
  },
  {
    title: 'Clock',
    rows: [{ label: 'Possession', value: (s) => clockTime(s.possession_seconds), bar: (s) => s.possession_seconds }],
  },
]

/** The Box tab: both teams' stats side by side (the visitors on the left), the playbooks each one
 * ran, and who was hurt. */
export default function TeamStats({ report, playbookName }: {
  report: GameReport
  playbookName: (kind: 'offense' | 'defense', key: string) => string
}) {
  const away = report.team_stats.away
  const home = report.team_stats.home
  const colors = markColors(teamColors(report.away), teamColors(report.home))
  return (
    <div className="cc-box-stack">
      <div className="cc-box">
        <table className="cc-box-table">
          <caption className="cc-sr">Team stats</caption>
          <thead>
            <tr>
              <th scope="col" className="cc-box-team" data-side="away">
                <span>
                  <TeamCrest abbr={report.away.abbr} colors={teamColors(report.away)} size={32} />
                  {report.away.abbr}
                </span>
              </th>
              <th scope="col" className="cc-box-mid">
                <span className="cc-sr">Stat</span>
              </th>
              <th scope="col" className="cc-box-team" data-side="home">
                <span>
                  {report.home.abbr}
                  <TeamCrest abbr={report.home.abbr} colors={teamColors(report.home)} size={32} />
                </span>
              </th>
            </tr>
          </thead>
          <tbody>
            {(report.home.offense || report.away.offense) && (
              <>
                <SectionRow title="Playbooks" />
                <tr>
                  <td className="cc-box-val cc-box-text">{playbookName('offense', report.away.offense)}</td>
                  <th scope="row" className="cc-box-label">
                    Offense
                  </th>
                  <td className="cc-box-val cc-box-text">{playbookName('offense', report.home.offense)}</td>
                </tr>
                <tr>
                  <td className="cc-box-val cc-box-text">{playbookName('defense', report.away.defense)}</td>
                  <th scope="row" className="cc-box-label">
                    Defense
                  </th>
                  <td className="cc-box-val cc-box-text">{playbookName('defense', report.home.defense)}</td>
                </tr>
              </>
            )}
          </tbody>
          {SECTIONS.map((section) => (
            <tbody key={section.title}>
              <SectionRow title={section.title} />
              {section.rows
                .filter((row) => !row.when || row.when(away) || row.when(home))
                .map((row) => (
                  <tr key={row.label}>
                    <Value row={row} stats={away} />
                    <th scope="row" className="cc-box-label">
                      {row.label}
                      {row.bar && <Bar away={row.bar(away)} home={row.bar(home)} colors={colors} />}
                    </th>
                    <Value row={row} stats={home} />
                  </tr>
                ))}
            </tbody>
          ))}
        </table>
      </div>
      <Injuries report={report} />
    </div>
  )
}

function SectionRow({ title }: { title: string }) {
  return (
    <tr className="cc-box-section">
      <th scope="colgroup" colSpan={3}>
        {title}
      </th>
    </tr>
  )
}

function Value({ row, stats }: { row: Row; stats: Stats }) {
  const note = row.note?.(stats)
  return (
    <td className="cc-box-val">
      {row.value(stats)}
      {note && <span className="cc-box-note"> {note}</span>}
    </td>
  )
}

/** The two teams' share of a stat, as one bar: the visitors' part from the left, the home team's
 * from the right, in their colours. */
function Bar({ away, home, colors }: { away: number; home: number; colors: [string, string] }) {
  if (away + home <= 0) return null
  return (
    <span className="cc-box-bar" aria-hidden="true">
      <span style={{ flexGrow: away, background: colors[0] }} />
      <span style={{ flexGrow: home, background: colors[1] }} />
    </span>
  )
}

function Injuries({ report }: { report: GameReport }) {
  return (
    <section className="cc-stat-section" aria-labelledby="game-injuries">
      <h3 className="cc-stat-title" id="game-injuries">
        Injuries
      </h3>
      {report.injuries.length === 0 ? (
        <p className="cc-stat-empty">Nobody was hurt.</p>
      ) : (
        <ul className="cc-injuries">
          {report.injuries.map((injury, i) => {
            const team = report[injury.team]
            const out = injury.weeks === 0 ? 'back for the next game' : `out ${injury.weeks} ${injury.weeks === 1 ? 'week' : 'weeks'}`
            return (
              <li key={i} className="cc-injury">
                <TeamCrest abbr={team.abbr} colors={teamColors(team)} size={30} />
                <div className="cc-injury-text">
                  <PlayerName player={injury.player} />
                  <span className="cc-injury-what">
                    {injury.kind}, {out} · {periodName(injury.period)}
                    {injury.clock && `, ${injury.clock}`}
                  </span>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
