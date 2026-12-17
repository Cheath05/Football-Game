import { Link } from '@tanstack/react-router'

import { useThinPositions } from '../api/hooks'
import type { ThinPosition } from '../api/types'
import { positionInfo, type Unit } from '../lib/positions'

// The depth chart's warnings (career/thin.py): positions short of their starters and backups next
// season, counting the returners the roster plan counts on, the transfers coming and the class's
// commitments. Each links to the recruiting prospects at the position, and to the portal's entrants
// while its window is open.

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** "1 back, 1 commit, 2 may leave" */
function counts(t: ThinPosition): string {
  const parts = [`${t.returning} back`]
  if (t.transfers) parts.push(plural(t.transfers, 'transfer'))
  parts.push(plural(t.commits, 'commit'))
  if (t.leaving) parts.push(`${t.leaving} may leave`)
  return parts.join(', ')
}

export default function ThinWarnings({ filter }: { filter: Unit | 'all' }) {
  const thin = useThinPositions()
  const t = thin.data
  if (!t) return null // a warning, not the page: nothing while it loads or if it can't
  const shown = t.positions.filter((p) => filter === 'all' || positionInfo(p.position).unit === filter)
  if (shown.length === 0) return null
  return (
    <section className="cc-thin" aria-labelledby="thin-title">
      <div className="cc-thin-head" id="thin-title">
        Thin for {t.next_season}: {shown.map((p) => p.position).join(', ')}
      </div>
      {shown.map((p) => (
        <div key={p.position} className="cc-thin-row" data-position={p.position}>
          <div>
            <div className="cc-thin-what">
              {positionInfo(p.position).plural}: {p.projected} of {p.needed} next season
            </div>
            <div className="cc-staff-sub">
              Needs {plural(p.starters, 'starter')} and {plural(p.backups, 'backup')}; {counts(p)}.{p.no_starter && ' Nobody coming is good enough to start.'}
            </div>
          </div>
          <div className="cc-thin-links">
            <Link to="/recruiting" search={{ tab: 'prospects', position: p.position }} aria-label={`Recruit ${positionInfo(p.position).plural.toLowerCase()}`}>
              Recruit {p.position}
            </Link>
            {t.portal_open && (
              <Link to="/portal" search={{ view: 'entrants', position: p.position }} aria-label={`${positionInfo(p.position).plural} in the transfer portal`}>
                Portal {p.position}
              </Link>
            )}
          </div>
        </div>
      ))}
    </section>
  )
}
