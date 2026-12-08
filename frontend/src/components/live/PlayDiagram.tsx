import { useId } from 'react'

import type { DefensePicture, FormationSpots, PlayDiagramData } from '../../api/liveDiagrams'

// Chalkboard pictures for the play-call sheet: an offensive play (its formation, routes with the
// first read highlighted, a run's path and blocking, the QB's drop or fake), or a defensive call
// (its alignment, zones shaded, man lines, rushers' arrows). Yards from the ball; drawn with the
// offense going up.

const LEFT = -24
const RIGHT = 24
const TOP = 21 // yards downfield shown
const BOTTOM = -9 // yards behind the line shown
const W = RIGHT - LEFT
const H = TOP - BOTTOM

const sx = (x: number) => Math.max(0.6, Math.min(W - 0.6, x - LEFT))
const sy = (y: number) => TOP - Math.max(BOTTOM + 0.6, Math.min(TOP - 0.4, y))

function points(xy: number[]): string {
  const out: string[] = []
  for (let i = 0; i + 1 < xy.length; i += 2) out.push(`${sx(xy[i]).toFixed(1)},${sy(xy[i + 1]).toFixed(1)}`)
  return out.join(' ')
}

function Field({ children, label, size }: { children: React.ReactNode; label: string; size: 'card' | 'big' }) {
  return (
    <svg className="cc-diagram" data-size={size} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} preserveAspectRatio="xMidYMid meet">
      <rect x={0} y={0} width={W} height={H} className="cc-diagram-grass" />
      {[5, 10, 15, 20].map((y) => (
        <line key={y} x1={0} x2={W} y1={sy(y)} y2={sy(y)} className="cc-diagram-yard" />
      ))}
      <line x1={0} x2={W} y1={sy(0)} y2={sy(0)} className="cc-diagram-los" />
      {children}
    </svg>
  )
}

function Arrowheads({ id }: { id: string }) {
  return (
    <defs>
      {(['route', 'primary', 'run', 'block', 'rush'] as const).map((kind) => (
        <marker key={kind} id={`${id}-${kind}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4" markerHeight="4" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" className={`cc-diagram-head-${kind}`} />
        </marker>
      ))}
    </defs>
  )
}

/** An offensive play from its formation. */
export function OffenseDiagram({ formation, diagram, label, size = 'card' }: { formation: FormationSpots; diagram: PlayDiagramData; label: string; size?: 'card' | 'big' }) {
  const id = useId().replace(/:/g, '')
  const at = (i: number): [number, number] => [formation.spots[2 * i], formation.spots[2 * i + 1]]
  const run = diagram.run
  const blocks: React.ReactNode[] = []
  if (run) {
    for (let i = 1; i <= 5; i++) {
      const [x, y] = at(i)
      if (run.pull.includes(i)) {
        const [hx, hy] = [run.path[run.path.length - 4], run.path[run.path.length - 3]]
        blocks.push(<polyline key={`b${i}`} points={points([x, y, x, y - 1.6, hx - 0.8, y - 1.6, hx, hy + 2.2])} className="cc-diagram-block" markerEnd={`url(#${id}-block)`} />)
        continue
      }
      const dx = run.blocks === 'reach' ? 1.6 * run.dir : run.blocks === 'pull' ? -1.4 * run.dir : 0
      blocks.push(<polyline key={`b${i}`} points={points([x, y, x + dx, y + 2.0])} className="cc-diagram-block" markerEnd={`url(#${id}-block)`} />)
    }
    if (run.lead >= 0) {
      const [x, y] = at(run.lead)
      blocks.push(<polyline key="lead" points={points([x, y, run.path[run.path.length - 4], 1.8])} className="cc-diagram-block" markerEnd={`url(#${id}-block)`} />)
    }
  }
  return (
    <Field label={label} size={size}>
      <Arrowheads id={id} />
      {blocks}
      {diagram.drop && <polyline points={points([...at(0), ...diagram.drop])} className="cc-diagram-drop" markerEnd={`url(#${id}-route)`} />}
      {diagram.fake && <polyline points={points(diagram.fake)} className="cc-diagram-fake" />}
      {diagram.routes.map(([spot, primary, ...xy]) => (
        <polyline
          key={spot}
          points={points([...at(spot), ...xy])}
          className={primary ? 'cc-diagram-route cc-diagram-primary' : 'cc-diagram-route'}
          markerEnd={`url(#${id}-${primary ? 'primary' : 'route'})`}
        />
      ))}
      {run?.pitch && <polyline points={points(run.pitch.slice(1))} className="cc-diagram-fake" markerEnd={`url(#${id}-route)`} />}
      {run && <polyline points={points(run.path)} className="cc-diagram-run" markerEnd={`url(#${id}-run)`} />}
      {formation.labels.map((labelText, i) => {
        const [x, y] = at(i)
        const read = diagram.routes.find((r) => r[0] === i && r[1] === 1)
        return <circle key={i} cx={sx(x)} cy={sy(y)} r={i === 3 ? 0.95 : 0.85} className={read ? 'cc-diagram-man cc-diagram-read' : i === 0 ? 'cc-diagram-man cc-diagram-qb' : 'cc-diagram-man'} data-label={labelText} />
      })}
      <circle cx={sx(0)} cy={sy(-0.1)} r={0.45} className="cc-diagram-ball" />
    </Field>
  )
}

/** A defensive call lined up against the coming formation. */
export function DefenseDiagram({ picture, label, size = 'card' }: { picture: DefensePicture; label: string; size?: 'card' | 'big' }) {
  const id = useId().replace(/:/g, '')
  const at = (xy: number[], i: number): [number, number] => [xy[2 * i], xy[2 * i + 1]]
  const rushers = new Set(picture.rush.map((r) => r[0]))
  return (
    <Field label={label} size={size}>
      <Arrowheads id={id} />
      {picture.zones.map(([slot, x, y, deep]) => (
        <ellipse key={`z${slot}`} cx={sx(x)} cy={sy(y)} rx={deep ? 7.5 : 5} ry={deep ? 3.6 : 2.6} className={deep ? 'cc-diagram-zone cc-diagram-zone-deep' : 'cc-diagram-zone'} />
      ))}
      {picture.zones.map(([slot, x, y]) => {
        const [dx, dy] = at(picture.spots, slot)
        return <line key={`zl${slot}`} x1={sx(dx)} y1={sy(dy)} x2={sx(x)} y2={sy(y)} className="cc-diagram-drop" />
      })}
      {picture.man.map(([slot, spot]) => {
        const [dx, dy] = at(picture.spots, slot)
        const [ox, oy] = at(picture.off, spot)
        return <line key={`m${slot}`} x1={sx(dx)} y1={sy(dy)} x2={sx(ox)} y2={sy(oy)} className="cc-diagram-manline" />
      })}
      {picture.rush.map(([slot, tx, ty]) => {
        const [dx, dy] = at(picture.spots, slot)
        return <polyline key={`r${slot}`} points={points([dx, dy, tx, ty])} className="cc-diagram-rush" markerEnd={`url(#${id}-rush)`} />
      })}
      {Array.from({ length: 11 }, (_, i) => {
        const [x, y] = at(picture.off, i)
        return <circle key={`o${i}`} cx={sx(x)} cy={sy(y)} r={0.8} className="cc-diagram-offense" />
      })}
      {picture.labels.map((labelText, i) => {
        const [x, y] = at(picture.spots, i)
        const s = 0.95
        return (
          <g key={`d${i}`} className={rushers.has(i) ? 'cc-diagram-defender cc-diagram-rusher' : 'cc-diagram-defender'} data-label={labelText}>
            <line x1={sx(x) - s} y1={sy(y) - s} x2={sx(x) + s} y2={sy(y) + s} />
            <line x1={sx(x) - s} y1={sy(y) + s} x2={sx(x) + s} y2={sy(y) - s} />
          </g>
        )
      })}
    </Field>
  )
}
