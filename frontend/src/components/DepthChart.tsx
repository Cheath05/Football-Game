import { Alert, Button, Modal, Skeleton, Text } from '@mantine/core'
import { useNavigate } from '@tanstack/react-router'
import { useMemo, useState, type DragEvent } from 'react'

import { errorText } from '../api/client'
import { useDepthChart, useSetDepthChart, useTeam } from '../api/hooks'
import type { DepthPlayer, DepthPosition, RosterPlayer } from '../api/types'
import { useDevice } from '../lib/device'
import { injuryTag, injuryText } from '../lib/management'
import { experienceWords } from '../lib/nfl'
import { ratingColor } from '../lib/players'
import { classLine, potentialFigure, potentialText, traitWord } from '../lib/potential'
import { playerList, rememberPlayerList } from '../lib/playerList'
import { positionInfo, type Unit } from '../lib/positions'
import { OverallChange } from './PlayerBits'
import QueryProblem from './QueryProblem'

const RETURNERS: Record<string, string> = { KR: 'Kick returner', PR: 'Punt returner' }
const unitOf = (position: string): Unit => (RETURNERS[position] ? 'special' : positionInfo(position).unit)
const title = (position: string) => RETURNERS[position] ?? positionInfo(position).plural
const single = (position: string) => (RETURNERS[position] ?? positionInfo(position).label).toLowerCase()

/** "Jr · 2 left", or a pro's "5th season". */
const stage = (p: { class_label?: string; seasons_left?: number; years_pro?: number | null }) =>
  p.years_pro === null || p.years_pro === undefined ? classLine(p.class_label, p.seasons_left) : experienceWords(p.years_pro)

/** Where a player is picked: his position on the chart and his id. */
interface Pick {
  position: string
  id: number
}

// The depth chart (M6): each position's players as they will play, the starters by the slot they
// play (X, Z, SLOT; LT, RT; MIKE, WILL, SAM…), then the backups, then the injured. Tap a player and
// then another at the same position to swap them (on a computer, drag one onto the other), or
// bring in someone who isn't on the chart there, from any position. Out-of-position players are
// flagged. Auto-fill puts the chart back to the coaches' own order.
export default function DepthChart({ teamKey, filter }: { teamKey: string; filter: Unit | 'all' }) {
  const chart = useDepthChart()
  const set = useSetDepthChart()
  const { phone } = useDevice()
  const [picked, setPicked] = useState<Pick | null>(null)
  const [bringIn, setBringIn] = useState<Pick | 'add' | null>(null)
  const [addTo, setAddTo] = useState<string | null>(null)
  const [dragging, setDragging] = useState<Pick | null>(null)
  const navigate = useNavigate()

  if (chart.error) return <QueryProblem error={chart.error} onRetry={() => void chart.refetch()} />
  const c = chart.data
  if (!c) return <Skeleton h={480} radius="lg" />

  const positions = c.positions.filter((p) => filter === 'all' || unitOf(p.position) === filter)
  const byPosition = new Map(c.positions.map((p) => [p.position, p]))

  /** The position's ids in the user's order, with a change made. */
  const order = (position: string) => [...(byPosition.get(position)?.players ?? [])].sort((a, b) => a.depth - b.depth).map((p) => p.id)
  const save = (position: string, ids: number[]) => {
    setPicked(null)
    set.mutate({ chart: { [position]: ids } })
  }
  const swap = (a: Pick, b: Pick) => {
    const ids = order(a.position)
    const i = ids.indexOf(a.id)
    const j = ids.indexOf(b.id)
    if (i < 0 || j < 0 || i === j) return setPicked(null)
    ;[ids[i], ids[j]] = [ids[j], ids[i]]
    save(a.position, ids)
  }
  const tap = (pick: Pick) => {
    if (picked && picked.position === pick.position && picked.id !== pick.id) swap(picked, pick)
    else setPicked(picked?.id === pick.id && picked.position === pick.position ? null : pick)
  }
  const replace = (target: Pick | 'add', position: string, id: number) => {
    const ids = order(position).filter((x) => x !== id)
    if (target === 'add') ids.push(id)
    else ids.splice(order(position).indexOf(target.id), 1, id)
    save(position, ids)
    setBringIn(null)
  }
  const drag = (pick: Pick) =>
    phone
      ? {}
      : {
          draggable: true,
          onDragStart: (e: DragEvent) => {
            e.dataTransfer.effectAllowed = 'move'
            e.dataTransfer.setData('text/plain', String(pick.id))
            setDragging(pick)
          },
          onDragEnd: () => setDragging(null),
          onDragOver: (e: DragEvent) => dragging?.position === pick.position && e.preventDefault(),
          onDrop: (e: DragEvent) => {
            e.preventDefault()
            if (dragging) swap(dragging, pick)
            setDragging(null)
          },
        }
  const pickedPlayer = picked ? byPosition.get(picked.position)?.players.find((p) => p.id === picked.id) : undefined
  const flags = set.data?.flags ?? []

  return (
    <div className="cc-depth" aria-busy={set.isPending || undefined}>
      <div className="cc-depth-bar">
        <Text size="sm" c="dimmed" className="cc-depth-help">
          {picked && pickedPlayer
            ? `${pickedPlayer.first_name} ${pickedPlayer.last_name} picked: tap another ${single(picked.position)} to swap them.`
            : phone
              ? 'Tap a player, then another at his position, to swap them.'
              : 'Click a player, then another at his position, to swap them, or drag one onto the other.'}
        </Text>
        <div className="cc-depth-actions">
          {picked && (
            <Button variant="light" onClick={() => setBringIn(picked)}>
              Bring someone in
            </Button>
          )}
          {picked && (
            <Button
              variant="default"
              data-testid="depth-open-player"
              onClick={() => {
                // Previous and Next on his page step through the chart as shown.
                rememberPlayerList(playerList(positions.flatMap((pos) => pos.players), 'Depth chart'))
                void navigate({ to: '/players/$id', params: { id: String(picked.id) } })
              }}
            >
              Player page
            </Button>
          )}
          <Button variant="default" loading={set.isPending && set.variables === 'auto'} onClick={() => set.mutate('auto', { onSuccess: () => setPicked(null) })}>
            Auto-fill
          </Button>
        </div>
      </div>
      {set.error && (
        <Alert color="red" variant="light" role="alert">
          {errorText(set.error)}
        </Alert>
      )}
      {flags.length > 0 && (
        <Alert color="yellow" variant="light" role="status" title="Out of position">
          {flags.map((f) => {
            const p = byPosition.get(f.position)?.players.find((x) => x.id === f.player)
            // `plays` is his own position: he is listed at another.
            return (
              <div key={`${f.position}-${f.player}`}>
                {p ? `${p.first_name} ${p.last_name}` : `Player ${f.player}`}, a {positionInfo(f.plays).label.toLowerCase()}, is listed at {single(f.position)}.
              </div>
            )
          })}
        </Alert>
      )}
      <div className="cc-depth-grid">
        {positions.map((pos) => (
          <PositionCard
            key={pos.position}
            pos={pos}
            picked={picked?.position === pos.position ? picked.id : null}
            dragging={dragging?.position === pos.position}
            onTap={(id) => tap({ position: pos.position, id })}
            drag={(id) => drag({ position: pos.position, id })}
            onAdd={() => {
              setAddTo(pos.position)
              setBringIn('add')
            }}
          />
        ))}
      </div>
      <BringIn
        teamKey={teamKey}
        target={bringIn}
        position={bringIn === 'add' ? addTo : picked?.position ?? null}
        chart={byPosition}
        onClose={() => setBringIn(null)}
        onChoose={(position, id) => bringIn && replace(bringIn, position, id)}
      />
    </div>
  )
}

function PositionCard({ pos, picked, dragging, onTap, drag, onAdd }: {
  pos: DepthPosition
  picked: number | null
  dragging: boolean
  onTap: (id: number) => void
  drag: (id: number) => object
  onAdd: () => void
}) {
  const healthy = pos.players.filter((p) => !p.injury)
  const hurt = pos.players.filter((p) => p.injury)
  const id = `depth-${pos.position.replace(/\W/g, '')}`
  return (
    <section className="cc-depth-pos" aria-labelledby={id} data-dragging={dragging || undefined}>
      <div className="cc-depth-head">
        <h4 id={id}>{title(pos.position)}</h4>
        <span className="cc-dim">{pos.slots.join(' · ')}</span>
      </div>
      <ol className="cc-depth-list">
        {healthy.map((p, i) => (
          <li key={p.id}>
            <Row player={p} label={p.slot ?? String(i + 1)} starter={!!p.slot} picked={picked === p.id} onTap={() => onTap(p.id)} drag={drag(p.id)} />
          </li>
        ))}
      </ol>
      {pos.players.length < pos.size && (
        <Button variant="subtle" color="gray" onClick={onAdd} className="cc-depth-add">
          Add a player ({pos.players.length} of {pos.size})
        </Button>
      )}
      {hurt.length > 0 && (
        <>
          <div className="cc-depth-hurt-head">Injured</div>
          <ol className="cc-depth-list" aria-label={`${title(pos.position)}: injured`}>
            {hurt.map((p) => (
              <li key={p.id}>
                <Row player={p} label="–" starter={false} picked={picked === p.id} onTap={() => onTap(p.id)} drag={drag(p.id)} />
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  )
}

function Row({ player: p, label, starter, picked, onTap, drag }: { player: DepthPlayer; label: string; starter: boolean; picked: boolean; onTap: () => void; drag: object }) {
  const name = `${p.first_name} ${p.last_name}`
  const hurt = injuryText(p.injury, p.injury_weeks, p.season_ending)
  return (
    <button
      type="button"
      className="cc-depth-row"
      data-starter={starter || undefined}
      data-picked={picked || undefined}
      data-hurt={p.injury ? true : undefined}
      data-player={p.id}
      aria-pressed={picked}
      aria-label={`${label}: ${name}, ${p.position}${p.class_label ? `, ${p.class_label}` : ''}, overall ${p.overall}${p.potential ? `, ${potentialText(p.potential)}` : ''}${p.out_of_position ? ', out of position' : ''}${hurt ? `, ${hurt}` : ''}`}
      onClick={onTap}
      {...drag}
    >
      <span className="cc-depth-slot">{label}</span>
      <span className="cc-depth-name">
        <span className="cc-roster-player">{name}</span>
        <span className="cc-roster-sub">
          {p.jersey !== null && `#${p.jersey} · `}
          {p.position}
          {p.class_label && <span className="cc-depth-class"> · {stage(p)}</span>}
          {traitWord(p.potential) && p.potential?.trait !== 'normal' && (
            <>
              {' · '}
              <span className="cc-trait" data-trait={p.potential?.trait}>
                {traitWord(p.potential)}
              </span>
            </>
          )}
          {p.out_of_position && <span className="cc-flag"> Out of position</span>}
          {p.injury && <span className="cc-injury"> {injuryTag(p.injury_weeks, p.season_ending)}</span>}
        </span>
      </span>
      <span className="cc-depth-nums">
        <span className="cc-num cc-depth-ovr" style={{ color: ratingColor(p.overall) }}>
          {p.overall}
          <OverallChange now={p.overall} start={p.overall_start} />
        </span>
        {p.potential && (
          <span className="cc-depth-pot" title={potentialText(p.potential)}>
            <span className="cc-depth-pot-label">POT</span> <span style={{ color: ratingColor(p.potential.value) }}>{potentialFigure(p.potential)}</span>
          </span>
        )}
      </span>
    </button>
  )
}

/** Someone not on the chart at this position: the position's own players first, then everyone
 * else (who would play out of position), best first. */
function BringIn({ teamKey, target, position, chart, onClose, onChoose }: {
  teamKey: string
  target: Pick | 'add' | null
  position: string | null
  chart: Map<string, DepthPosition>
  onClose: () => void
  onChoose: (position: string, id: number) => void
}) {
  const team = useTeam(teamKey)
  const [others, setOthers] = useState(false)
  const pos = position ? chart.get(position) : undefined
  const natural = position && RETURNERS[position] ? null : position
  const choices = useMemo(() => {
    if (!pos || !team.data) return { own: [] as RosterPlayer[], rest: [] as RosterPlayer[] }
    const on = new Set(pos.players.map((p) => p.id))
    const off = team.data.roster.filter((p) => !on.has(p.id) && p.slot !== 'practice' && p.slot !== 'reserve').sort((a, b) => b.overall - a.overall)
    return natural ? { own: off.filter((p) => p.position === natural), rest: off.filter((p) => p.position !== natural) } : { own: off, rest: [] }
  }, [pos, team.data, natural])
  const list = others ? [...choices.own, ...choices.rest] : choices.own
  return (
    <Modal opened={!!target && !!pos} onClose={onClose} title={pos ? `${target === 'add' ? 'Add to' : 'Bring in at'} ${title(pos.position).toLowerCase()}` : ''} centered>
      {!team.data ? (
        <Skeleton h={200} />
      ) : (
        <div className="cc-confirm">
          {list.length === 0 && <Text size="sm" c="dimmed">Every {natural ?? ''} player is already on the chart here.</Text>}
          <ul className="cc-depth-list cc-bring-list">
            {list.map((p) => (
              <li key={p.id}>
                <button type="button" className="cc-depth-row" onClick={() => position && onChoose(position, p.id)} aria-label={`${p.first_name} ${p.last_name}, ${p.position}, overall ${p.overall}`}>
                  <span className="cc-depth-slot">{p.position}</span>
                  <span className="cc-depth-name">
                    <span className="cc-roster-player">
                      {p.first_name} {p.last_name}
                    </span>
                    <span className="cc-roster-sub">
                      {stage(p)}
                      {p.potential && ` · POT ${potentialFigure(p.potential)}`}
                      {natural && p.position !== natural && <span className="cc-flag"> Out of position</span>}
                      {p.injury && <span className="cc-injury"> {injuryTag(p.injury_weeks, p.season_ending)}</span>}
                    </span>
                  </span>
                  <span className="cc-num cc-depth-ovr" style={{ color: ratingColor(p.overall) }}>
                    {p.overall}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {natural && choices.rest.length > 0 && (
            <Button variant="subtle" color="gray" onClick={() => setOthers((o) => !o)}>
              {others ? `Only ${positionInfo(natural).plural.toLowerCase()}` : 'Show other positions'}
            </Button>
          )}
        </div>
      )}
    </Modal>
  )
}
