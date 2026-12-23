import type { CoachOut, CoachSeason } from '../api/coach'
import { recordText } from '../lib/league'

const postseason = (s: CoachSeason): string => {
  const parts: string[] = []
  if (s.league === 'nfl') {
    if (s.division_champion) parts.push('Division champions')
    if (s.champion) parts.push('Super Bowl champions')
    else if (s.playoff_result) parts.push(s.playoff_result)
    return parts.join(' · ') || '-'
  }
  if (s.cfp_seed !== null) parts.push(`CFP #${s.cfp_seed}${s.cfp_result ? `, ${s.cfp_result}` : ''}`)
  else if (s.bowl) parts.push(`${s.bowl}${s.bowl_result ? `, ${s.bowl_result}` : ''}`)
  if (s.conference_champion) parts.unshift('Conference champions')
  return parts.join(' · ') || '-'
}

const plural = (n: number, what: string) => `${n} ${what}${n === 1 ? '' : 's'}`

const outcome = { coached: '', fired: 'Fired', left: 'Left' } as const

/** Every season he has coached, newest first, and the career's totals. */
export default function CoachHistory({ coach: c }: { coach: CoachOut }) {
  const s = c.summary
  const pro = c.league === 'nfl' || c.history.some((h) => h.league === 'nfl')
  const college = c.league !== 'nfl' || c.history.some((h) => h.league !== 'nfl')
  return (
    <section className="cc-stat-section" aria-labelledby="coach-history">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="coach-history">
          Career
        </h3>
        <span className="cc-staff-sub" data-testid="coach-summary">
          {s.seasons} {s.seasons === 1 ? 'season' : 'seasons'} · {recordText(s)}
          {college && (
            <>
              {' '}
              · {s.conference_titles} conference {s.conference_titles === 1 ? 'title' : 'titles'} · bowls{' '}
              {s.bowl_wins}-{s.bowls - s.bowl_wins} · {s.playoffs} playoffs · {s.national_titles} national {s.national_titles === 1 ? 'title' : 'titles'}
            </>
          )}
          {pro && ` · ${plural(s.super_bowls ?? 0, 'Super Bowl')} · ${plural(s.division_titles ?? 0, 'division title')} · NFL playoffs ${s.nfl_playoffs ?? 0}x (${plural(s.nfl_playoff_wins ?? 0, 'win')})`}
          {s.fired > 0 ? ` · fired ${s.fired}x` : ''}
        </span>
      </div>
      {s.leagues && s.leagues.length > 1 && (
        <dl className="cc-kv" aria-label="Record by league">
          {s.leagues.map((l) => (
            <div key={l.league}>
              <dt>
                {l.name}: {l.teams.join(', ')}
              </dt>
              <dd>
                {recordText(l)} in {plural(l.seasons, 'season')}, {plural(l.titles, l.league === 'nfl' ? 'Super Bowl' : 'national title')}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {c.history.length === 0 ? (
        <p className="cc-stat-empty">No seasons finished yet.</p>
      ) : (
        <div className="cc-table-scroll" tabIndex={0} role="region" aria-label="Seasons coached">
          <table className="cc-stat-table">
            <thead>
              <tr>
                <th>Season</th>
                <th>{pro ? 'Team' : 'School'}</th>
                <th>Record</th>
                <th title={pro ? 'Conference record; in the NFL, the division’s' : undefined}>{college ? 'Conf' : 'Div'}</th>
                <th title="The wins expected of him">Exp</th>
                <th>AP</th>
                <th>Postseason</th>
                <th title="Goals met">Goals</th>
                <th title="Reputation after the season">Rep</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {c.history.map((row) => (
                <tr key={`${row.season}-${row.team}`}>
                  <td>{row.season}</td>
                  <td>{row.school}</td>
                  <td>
                    {recordText(row)}
                  </td>
                  <td>
                    {row.conf_wins}-{row.conf_losses}
                  </td>
                  <td>{row.expected_wins === null ? '-' : row.expected_wins.toFixed(1)}</td>
                  <td>{row.ap_rank ?? '-'}</td>
                  <td>{postseason(row)}</td>
                  <td title={row.goals?.map((g) => `${g.met ? '✓' : '✗'} ${g.text}`).join('\n') || undefined}>
                    {row.goals?.length ? `${row.goals.filter((g) => g.met).length}/${row.goals.length}` : '-'}
                  </td>
                  <td>{Math.round(row.reputation)}</td>
                  <td title={row.note ?? undefined}>{outcome[row.outcome]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
