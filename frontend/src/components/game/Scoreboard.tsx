import type { GameReport, Side } from '../../api/types'
import { useDevice } from '../../lib/device'
import { SIDES, finalLabel, periodLabel, periodName, teamColors } from '../../lib/gameReport'
import { rankPrefix } from '../../lib/games'
import { bannerColors } from '../../lib/teamColors'
import TeamCrest from '../TeamCrest'

/** The final score in both teams' colours: each one's crest, abbreviation, school (with "#12" when
 * it went into the game in the AP top 25) and score, the winner marked, and FINAL (FINAL/OT after
 * overtime). The visitors first: on a phone the two teams
 * are stacked, on a computer they face each other across the result. */
export function Scoreboard({ report }: { report: GameReport }) {
  const { phone } = useDevice()
  const status = finalLabel(report.overtimes)
  const tie = report.winner === null && report.home.score === report.away.score
  const site = report.neutral ? 'Neutral site' : `at ${report.home.school}`
  const said = `Final${report.overtimes ? ` after ${report.overtimes === 1 ? 'overtime' : `${report.overtimes} overtimes`}` : ''}: ${rankPrefix(report.away.rank)}${report.away.school} ${report.away.score}, ${rankPrefix(report.home.rank)}${report.home.school} ${report.home.score}${tie ? ', a tie' : ''}`
  return (
    <section className="cc-scoreboard" aria-label={said}>
      <ScoreSide report={report} side="away" crest={phone ? 44 : 64} />
      <div className="cc-sb-status" aria-hidden="true">
        <span className="cc-sb-final">{status}</span>
        {tie && <span className="cc-sb-final">TIE</span>}
        <span className="cc-sb-site">{site}</span>
      </div>
      <ScoreSide report={report} side="home" crest={phone ? 44 : 64} />
    </section>
  )
}

function ScoreSide({ report, side, crest }: { report: GameReport; side: Side; crest: number }) {
  const team = report[side]
  const colors = bannerColors(teamColors(team))
  const won = report.winner === side
  return (
    <div
      className="cc-sb-team"
      data-side={side}
      data-won={won || undefined}
      aria-hidden="true"
      style={{ background: colors.background, color: colors.ink, textShadow: colors.shadow, boxShadow: `inset 0 -4px 0 ${colors.stripe}` }}
    >
      <TeamCrest abbr={team.abbr} colors={teamColors(team)} size={crest} />
      <div className="cc-sb-name">
        <span className="cc-sb-abbr">{team.abbr}</span>
        <span className="cc-sb-school" style={{ color: colors.dim }}>
          {rankPrefix(team.rank)}
          {team.school} {team.nickname}
        </span>
      </div>
      <span className="cc-sb-score">{team.score}</span>
      <svg className="cc-sb-win" viewBox="0 0 8 12" width="8" height="12" style={{ visibility: won ? 'visible' : 'hidden' }}>
        <path d="M8 0v12L0 6z" fill="currentColor" />
      </svg>
    </div>
  )
}

/** Points by period, each overtime its own column, and the total. */
export function LineScore({ report }: { report: GameReport }) {
  const count = Math.max(4, report.home.periods.length, report.away.periods.length)
  const periods = Array.from({ length: count }, (_, i) => i + 1)
  return (
    <div className="cc-table-scroll cc-linescore-box">
      <table className="cc-linescore">
        <caption className="cc-sr">Points by period</caption>
        <thead>
          <tr>
            <th scope="col">
              <span className="cc-sr">Team</span>
            </th>
            {periods.map((p) => (
              <th key={p} scope="col">
                <abbr title={periodName(p)}>{periodLabel(p)}</abbr>
              </th>
            ))}
            <th scope="col" className="cc-ls-total">
              <abbr title="Total">T</abbr>
            </th>
          </tr>
        </thead>
        <tbody>
          {SIDES.map((side) => {
            const team = report[side]
            return (
              <tr key={side} data-won={report.winner === side || undefined}>
                <th scope="row">
                  <span className="cc-ls-team">
                    <TeamCrest abbr={team.abbr} colors={teamColors(team)} size={26} />
                    {team.abbr}
                  </span>
                </th>
                {periods.map((p) => (
                  <td key={p}>{team.periods[p - 1] ?? '–'}</td>
                ))}
                <td className="cc-ls-total">{team.score}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
