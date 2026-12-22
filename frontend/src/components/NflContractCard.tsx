import { usePlayerContract } from '../api/nflFront'
import { dollars } from '../lib/nfl'
import StatTable from './game/StatTable'
import NflMoves from './NflMoves'

const SLOT = { active: null, practice: 'On the practice squad', reserve: 'On injured reserve' }

/** A pro's contract on his page: the deal in a line, its years (salary, bonus, cap hit, and what a
 * cut would leave on the cap), what the market would pay him, and his moves in the career. */
export default function NflContractCard({ id }: { id: number }) {
  const contract = usePlayerContract(id, true)
  const c = contract.data
  if (!c) return null
  const d = c.contract
  const where = SLOT[c.slot]
  return (
    <section className="cc-stat-section" aria-label="Contract" data-testid="nfl-contract">
      <h3 className="cc-stat-title">Contract</h3>
      {where && <p className="cc-stat-note">{where}</p>}
      {c.injury && (
        <p className="cc-stat-note">
          Injured: {c.injury} ({c.injury_weeks} {c.injury_weeks === 1 ? 'game' : 'games'} to miss)
        </p>
      )}
      {d === null ? (
        <p className="cc-stat-empty">
          {c.status === 'retired' ? 'Retired.' : c.status === 'free_agent' ? 'A free agent: no contract.' : 'No contract.'}
          {c.status === 'free_agent' && c.market !== null && ` His market is about ${dollars(c.market)} a year.`}
        </p>
      ) : (
        <>
          <dl className="cc-kv cc-nfl-deal">
            <Line label={d.label} value={`${d.years} ${d.years === 1 ? 'year' : 'years'}, ${dollars(d.total)}`} />
            <Line label="Average" value={`${dollars(d.average)} a year`} />
            {d.guaranteed > 0 && <Line label="Guaranteed" value={dollars(d.guaranteed)} />}
            <Line label="Under contract" value={`Through ${d.end}`} />
            <Line label={`${c.season} cap hit`} value={dollars(d.hit)} />
            {c.market !== null && <Line label="Market today" value={`${dollars(c.market)} a year`} />}
          </dl>
          <StatTable
            title="By season"
            rows={c.years}
            rowKey={(y) => y.season}
            first={{ label: 'Season', value: (y) => y.season }}
            columns={[
              { label: 'SALARY', title: 'Base salary', value: (y) => dollars(y.base) },
              { label: 'BONUS', title: 'The signing bonus’s share of the season', value: (y) => dollars(y.bonus) },
              { label: 'CAP', title: 'Cap hit', value: (y) => dollars(y.hit) },
              { label: 'IF CUT', title: 'Dead money: what cutting him that season leaves on the cap', value: (y) => (y.past ? '–' : dollars(y.dead)) },
            ]}
            empty="No seasons."
            highlight={(y) => y.season === c.season}
          />
        </>
      )}
      {c.moves.length > 0 && (
        <details className="cc-fold">
          <summary>His moves ({c.moves.length})</summary>
          <NflMoves moves={c.moves} label="His moves" person />
        </details>
      )}
    </section>
  )
}

function Line({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  )
}
