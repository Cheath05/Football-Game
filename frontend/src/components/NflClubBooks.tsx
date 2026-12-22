import { Link } from '@tanstack/react-router'

import { useClubBooks, type ClubBooks } from '../api/nflFront'
import { dollars } from '../lib/nfl'
import StatTable from './game/StatTable'

/** An NFL club's salary cap on its page: the cap, what it has used and has left, and, folded away,
 * the seasons ahead, its dead money and its draft picks. */
export default function NflClubBooks({ teamKey }: { teamKey: string }) {
  const books = useClubBooks(teamKey)
  const b = books.data
  if (!b || b.team.key !== teamKey) return null
  const c = b.cap
  const used = Math.min(100, Math.max(0, (c.used / c.limit) * 100))
  return (
    <section className="cc-stat-section" aria-label="Salary cap" data-testid="nfl-cap">
      <h3 className="cc-stat-title">Salary cap, {b.season}</h3>
      <div className="cc-nfl-cap" role="list">
        <Figure label="Room" value={dollars(c.room)} tone={c.room < 0 ? 'over' : undefined} />
        <Figure label="Used" value={dollars(c.used)} />
        <Figure label="Cap" value={dollars(c.limit)} />
      </div>
      <div className="cc-bar cc-nfl-cap-bar" role="img" aria-label={`${Math.round(used)}% of the cap used`}>
        <span className="cc-bar-fill" style={{ width: `${used}%`, background: c.room < 0 ? '#e5484d' : 'var(--cc-accent)' }} />
      </div>
      <p className="cc-stat-note">
        {`${b.roster.active} players (limit ${b.roster.limit})`}
        {b.roster.practice > 0 && `, ${b.roster.practice} on the practice squad`}
        {b.roster.reserve > 0 && `, ${b.roster.reserve} on injured reserve`}.{c.rollover > 0 && ` The cap is ${dollars(c.cap)}, and ${dollars(c.rollover)} carried over.`}
        {c.dead > 0 && ` ${dollars(c.dead)} is dead money.`}
        {c.top !== null && ` Until the season only the ${c.top} biggest cap hits count.`}
      </p>
      <Contracts b={b} />
      <details className="cc-fold">
        <summary>The seasons ahead, dead money and draft picks</summary>
        <div className="cc-nfl-fold">
          <StatTable
            title="The seasons ahead"
            rows={b.ahead}
            rowKey={(a) => a.season}
            first={{ label: 'Season', value: (a) => a.season }}
            columns={[
              { label: 'SPENT', title: 'Already committed', value: (a) => dollars(a.committed) },
              { label: 'CAP', title: 'The league’s cap', value: (a) => dollars(a.cap) },
              { label: 'SHARE', title: 'Share of the cap committed', value: (a) => `${Math.round((a.committed / a.cap) * 100)}%` },
            ]}
            empty="Nothing yet."
          />
          <StatTable
            title="Dead money"
            rows={b.dead}
            rowKey={(_, i) => i}
            first={{ label: 'Player', value: (d) => (d.player ? <Name player={d.player} /> : 'Before the career') }}
            columns={[{ label: 'CAP', title: `On the ${b.season} cap`, value: (d) => dollars(d.amount) }]}
            empty="None."
          />
          <h4 className="cc-stat-title">Draft picks</h4>
          <Picks picks={b.picks} />
        </div>
      </details>
      <Link className="cc-nfl-link" to="/nfl/transactions" search={{ team: teamKey }}>
        Its transactions
      </Link>
    </section>
  )
}

function Contracts({ b }: { b: ClubBooks }) {
  return (
    <details className="cc-fold">
      <summary>Every contract ({b.players.length})</summary>
      <div className="cc-nfl-fold">
        <StatTable
          title="Contracts"
          note="The biggest cap hits first."
          rows={b.players}
          rowKey={(p) => p.player.id}
          first={{ label: 'Player', value: (p) => <Name player={p.player} /> }}
          columns={[
            { label: 'CAP', title: 'This season’s cap hit', value: (p) => dollars(p.contract.hit) },
            { label: 'THRU', title: 'Under contract through', value: (p) => p.contract.end },
            { label: 'IF CUT', title: 'Dead money if he were cut today', value: (p) => dollars(p.contract.dead) },
            { label: 'AVG', title: 'Average a year', value: (p) => dollars(p.contract.average) },
            { label: 'OVR', title: 'Overall', value: (p) => p.overall },
            { label: 'AGE', title: 'Age', value: (p) => p.age },
          ]}
          empty="None."
        />
      </div>
    </details>
  )
}

function Name({ player }: { player: { id: number; name: string; position: string } }) {
  return (
    <Link className="cc-nfl-link" to="/players/$id" params={{ id: String(player.id) }}>
      <span>
        {player.name} <span className="cc-dim">{player.position}</span>
      </span>
    </Link>
  )
}

function Picks({ picks }: { picks: ClubBooks['picks'] }) {
  const years = [...new Set(picks.map((p) => p.year))]
  return (
    <ul className="cc-nfl-plain">
      {years.map((year) => (
        <li key={year}>
          <b>{year}:</b>{' '}
          {picks
            .filter((p) => p.year === year)
            .map((p) => `Rd ${p.round}${p.overall ? ` (${p.overall})` : ''}${p.compensatory ? ' comp' : p.from ? ` from ${p.from}` : ''}`)
            .join(', ')}
        </li>
      ))}
    </ul>
  )
}

function Figure({ label, value, tone }: { label: string; value: string; tone?: 'over' }) {
  return (
    <div className="cc-tile" role="listitem" data-tone={tone}>
      <div className="cc-label">{label}</div>
      <div className="cc-nfl-money">{value}</div>
    </div>
  )
}
