import { Button, Skeleton, Text, Title } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useDeferredValue, useState, type ReactNode } from 'react'

import { useCompare, useCompareCandidates, usePotentialTiers } from '../api/hooks'
import type { CompareCandidate, CompareOut, CompareSide } from '../api/types'
import PageBack from '../components/PageBack'
import QueryProblem from '../components/QueryProblem'
import { Stars } from '../components/RecruitBits'
import SearchBox from '../components/SearchBox'
import { better, eligibility, potentialRange, rangeText, statRows, type Side } from '../lib/compare'
import { usePageHeader } from '../lib/pageHeader'
import { height, ratingColor, weight } from '../lib/players'
import { traitWord } from '../lib/potential'

// Two people side by side (/compare?a=p12&b=r34): players (the roster, the portal, anyone's) and
// recruits, as the game shows them. A recruit's overall and potential are his scouted ranges and
// his ratings stay hidden; the better side of a line is marked only when scouting can tell. With one
// person picked, the picker lists whom to compare him with: his position first.
export default function ComparePage() {
  usePageHeader('Compare', '/roster')
  const search = useSearch({ from: '/compare' })
  const navigate = useNavigate({ from: '/compare' })
  const [picking, setPicking] = useState<Side | null>(null)
  const first = search.a ?? search.b
  const second = search.a ? search.b : undefined
  const out = useCompare(first, second)
  const pick = (side: Side, ref: string) => {
    setPicking(null)
    void navigate({ search: { a: side === 'a' ? ref : first, b: side === 'b' ? ref : second } })
  }

  if (!first) {
    return (
      <div className="cc-manage">
        <div>
          <PageBack parent="/roster" />
        </div>
        <Title order={2}>Compare</Title>
        <Text size="sm" c="dimmed">
          Pick someone to start: a player of yours, a transfer or a recruit on your board.
        </Text>
        <Picker other={null} exclude={undefined} onPick={(ref) => pick('a', ref)} />
      </div>
    )
  }
  if (out.error) return <QueryProblem error={out.error} onRetry={() => void out.refetch()} />
  const c = out.data
  if (!c) {
    return (
      <div className="cc-manage">
        <Skeleton h={120} radius="lg" />
        <Skeleton h={420} radius="lg" />
      </div>
    )
  }
  const choosing = picking ?? (c.b ? null : 'b')
  const keep = choosing === 'a' ? c.b : c.a
  return (
    <div className="cc-manage">
      <div>
        <PageBack parent="/roster" />
      </div>
      <div className="cc-compare-heads" aria-label="Compared">
        <Head side={c.a} label="First" onChange={() => setPicking(picking === 'a' ? null : 'a')} changing={choosing === 'a'} />
        {c.b ? (
          <Head side={c.b} label="Second" onChange={() => setPicking(picking === 'b' ? null : 'b')} changing={choosing === 'b'} />
        ) : (
          <div className="cc-compare-head cc-compare-empty">
            <span className="cc-label">Second</span>
            <span className="cc-dim">Pick him below</span>
          </div>
        )}
      </div>
      {c.b && (
        <div className="cc-compare-tools">
          <Button variant="default" onClick={() => void navigate({ search: { a: second, b: first }, replace: true })}>
            Swap sides
          </Button>
        </div>
      )}
      {choosing && (
        <section className="cc-stat-section" aria-labelledby="compare-pick">
          <div className="cc-section-head">
            <h3 className="cc-stat-title" id="compare-pick">
              {choosing === 'a' && c.b ? `Compare with ${c.b.name}` : `Compare ${c.a.name} with`}
            </h3>
            {picking && (
              <Button variant="subtle" color="gray" onClick={() => setPicking(null)}>
                Cancel
              </Button>
            )}
          </div>
          <Picker other={keep} exclude={keep?.ref} onPick={(ref) => pick(choosing, ref)} />
        </section>
      )}
      <Lines c={c} a={c.a} b={c.b} />
    </div>
  )
}

/** A side's name (to his page), where he is, his position and class, and a Change button. */
function Head({ side: s, label, onChange, changing }: { side: CompareSide; label: string; onChange: () => void; changing: boolean }) {
  return (
    <div className="cc-compare-head" data-changing={changing || undefined}>
      <span className="cc-label">{label}</span>
      {s.kind === 'player' ? (
        <Link to="/players/$id" params={{ id: String(s.id) }} className="cc-compare-name">
          {s.name}
        </Link>
      ) : (
        <Link to="/recruiting/$id" params={{ id: String(s.id) }} className="cc-compare-name">
          {s.name}
        </Link>
      )}
      <span className="cc-staff-sub">
        {s.position} · {s.class_label}
        {s.stars !== null && (
          <>
            {' · '}
            <Stars stars={s.stars} />
          </>
        )}
      </span>
      <span className="cc-staff-sub cc-compare-where">{s.where}</span>
      <Button variant="light" size="sm" className="cc-compare-change" onClick={onChange} aria-pressed={changing} aria-label={`Change ${s.name}`}>
        Change
      </Button>
    </div>
  )
}

/** The lines side by side: the better value marked, the line's name between. */
function Lines({ c, a, b }: { c: CompareOut; a: CompareSide; b: CompareSide | null }) {
  const tiers = usePotentialTiers().data?.tiers
  const tierName = (key: string | undefined) => tiers?.find((t) => t.key === key)?.label ?? key ?? ''
  const pa = potentialRange(a.potential)
  const pb = potentialRange(b?.potential ?? null)
  const recruit = a.kind === 'recruit' || b?.kind === 'recruit'
  const rows: ReactNode[] = [
    <Line key="ovr" label="Overall" a={<Rating range={a.overall} />} b={b && <Rating range={b.overall} />} best={b && better(a.overall, b.overall)} />,
    <Line
      key="pot"
      label="Potential"
      a={pa ? <Rating range={pa} sub={tierName(a.potential?.tier)} /> : '–'}
      b={b && (pb ? <Rating range={pb} sub={tierName(b.potential?.tier)} /> : '–')}
      best={b && better(pa, pb)}
    />,
    <Line key="dev" label="Development" a={traitWord(a.potential) ?? '?'} b={b && (traitWord(b.potential) ?? '?')} />,
    <Line key="fit" label="Scheme fit" title="How he fits your playbooks (0-100)" a={a.fit ?? '–'} b={b && (b.fit ?? '–')} best={b && better(a.fit, b.fit)} />,
    <Line key="elig" label="Eligibility" a={eligibility(a)} b={b && eligibility(b)} best={b && a.kind === 'player' && b.kind === 'player' ? better(a.seasons_left, b.seasons_left) : null} />,
    <Line key="size" label="Size" a={`${height(a.height_in)} ${weight(a.weight_lb)}`} b={b && `${height(b.height_in)} ${weight(b.weight_lb)}`} />,
  ]
  if (recruit) {
    rows.push(<Line key="rank" label="Recruit rank" a={a.national_rank ? `#${a.national_rank}` : '–'} b={b && (b.national_rank ? `#${b.national_rank}` : '–')} best={b && better(a.national_rank, b.national_rank, false)} />)
    rows.push(<Line key="known" label="Scouted" a={a.knowledge === null ? '–' : `${Math.round(a.knowledge * 100)}%`} b={b && (b.knowledge === null ? '–' : `${Math.round(b.knowledge * 100)}%`)} />)
  }
  const stats = statRows(a.position, ...(b ? [b.position] : []))
  const season = Math.max(a.stats?.season ?? 0, b?.stats?.season ?? 0)
  const hidden = a.attributes === null || (b !== null && b.attributes === null)
  return (
    <>
      <section className="cc-stat-section" aria-labelledby="compare-main">
        <h3 className="cc-stat-title" id="compare-main">
          Side by side
        </h3>
        <div className="cc-compare" role="table" aria-label="Side by side">
          {rows}
        </div>
      </section>
      <section className="cc-stat-section" aria-labelledby="compare-ratings">
        <h3 className="cc-stat-title" id="compare-ratings">
          Key ratings
        </h3>
        <div className="cc-compare" role="table" aria-label="Key ratings">
          {c.attributes.map((x) => {
            const va = a.attributes?.[x.key]
            const vb = b?.attributes?.[x.key]
            return <Line key={x.key} label={x.label} title={x.abbr} a={va === undefined ? '?' : <Num n={va} />} b={b && (vb === undefined ? '?' : <Num n={vb} />)} best={b && better(va, vb)} />
          })}
        </div>
        {hidden && (
          <Text size="xs" c="dimmed">
            A recruit’s ratings stay hidden until he enrolls: scouting narrows his overall and potential.
          </Text>
        )}
      </section>
      {(a.stats || b?.stats) && stats.length > 0 && (
        <section className="cc-stat-section" aria-labelledby="compare-stats">
          <h3 className="cc-stat-title" id="compare-stats">
            Stats{season ? `: ${season}` : ''}
          </h3>
          <div className="cc-compare" role="table" aria-label="Season stats">
            <Line label="Games" a={a.stats ? `${a.stats.games}${a.stats.season !== season ? ` (${a.stats.season})` : ''}` : '–'} b={b && (b.stats ? `${b.stats.games}${b.stats.season !== season ? ` (${b.stats.season})` : ''}` : '–')} />
            {stats.map((r) => {
              const va = a.stats ? r.value(a.stats.stats, a.stats.games) : null
              const vb = b?.stats ? r.value(b.stats.stats, b.stats.games) : null
              const show = (n: number | null) => (n === null ? '–' : r.text ? r.text(n) : String(Math.round(n * 10) / 10))
              return <Line key={r.key} label={r.label} a={show(va)} b={b && show(vb)} best={b && better(va, vb, !r.lower)} />
            })}
          </div>
          <Text size="xs" c="dimmed">
            Each player’s latest season with a stat line.
          </Text>
        </section>
      )}
    </>
  )
}

function Line({ label, title, a, b, best = null }: { label: string; title?: string; a: ReactNode; b: ReactNode | null; best?: Side | null }) {
  return (
    <div className="cc-compare-row" role="row">
      <span className="cc-compare-val" role="cell" data-best={best === 'a' || undefined}>
        {a}
        {best === 'a' && <span className="cc-sr"> (better)</span>}
      </span>
      <span className="cc-compare-label" role="rowheader" title={title}>
        {label}
      </span>
      <span className="cc-compare-val" role="cell" data-best={best === 'b' || undefined}>
        {b ?? <span className="cc-dim">·</span>}
        {best === 'b' && <span className="cc-sr"> (better)</span>}
      </span>
    </div>
  )
}

function Num({ n }: { n: number }) {
  return <span style={{ color: ratingColor(n) }}>{n}</span>
}

function Rating({ range, sub }: { range: [number, number]; sub?: string }) {
  const mid = Math.round((range[0] + range[1]) / 2)
  return (
    <span className="cc-compare-rating">
      <span className="cc-num" style={{ color: ratingColor(mid) }}>
        {rangeText(range)}
      </span>
      {range[0] !== range[1] && <span className="cc-compare-sub">scouted</span>}
      {sub && <span className="cc-compare-sub">{sub}</span>}
    </span>
  )
}

/** Whom to compare with: a search, and the roster, the portal and the board, the other side's
 * position first. */
function Picker({ other, exclude, onPick }: { other: CompareSide | null; exclude: string | undefined; onPick: (ref: string) => void }) {
  const [q, setQ] = useState('')
  const deferred = useDeferredValue(q)
  const list = useCompareCandidates(deferred, other?.position, exclude)
  const rows = list.data?.rows
  return (
    <div className="cc-compare-picker">
      <SearchBox value={q} onChange={setQ} label="Search players and recruits" placeholder="Search by name" />
      {list.error ? (
        <QueryProblem error={list.error} onRetry={() => void list.refetch()} />
      ) : !rows ? (
        <Skeleton h={200} radius="lg" />
      ) : rows.length === 0 ? (
        <p className="cc-stat-empty">Nobody matches.</p>
      ) : (
        <ul className="cc-compare-pick" aria-label="People to compare">
          {rows.map((r) => (
            <li key={r.ref}>
              <Candidate row={r} same={!!other && r.position === other.position} onPick={() => onPick(r.ref)} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Candidate({ row: r, same, onPick }: { row: CompareCandidate; same: boolean; onPick: () => void }) {
  return (
    <button type="button" className="cc-compare-cand" data-same={same || undefined} onClick={onPick}>
      <span className="cc-compare-cand-who">
        <span className="cc-staff-name">{r.name}</span>
        <span className="cc-staff-sub">
          {r.position} · {r.class_label} · {r.where}
          {r.stars !== null && (
            <>
              {' · '}
              <Stars stars={r.stars} />
            </>
          )}
        </span>
      </span>
      <span className="cc-num cc-compare-cand-ovr" style={{ color: ratingColor(Math.round((r.overall[0] + r.overall[1]) / 2)) }}>
        {rangeText(r.overall)}
      </span>
    </button>
  )
}
