import { Button, Modal, NativeSelect, Text } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import { useGmDraft, useGmMove, type GmDraft, type GmMover, type Prospect, type RoomPick } from '../api/nflGm'
import { GmFrame, GmSaid, GmWaiting } from '../components/GmBits'
import Segmented from '../components/Segmented'
import TeamCrest from '../components/TeamCrest'
import { briefColors, shortDate } from '../lib/games'
import { clubName } from '../lib/nfl'
import { rangeText } from '../lib/nflGm'
import { usePageHeader } from '../lib/pageHeader'
import { POSITIONS } from '../lib/positions'
import { Needs } from './NflOfficePage'

export type RoomView = 'picks' | 'needs' | 'undrafted'

// The draft room of the user's NFL club (docs/NFL.md, N4b): the clock, the board as his scouts see it,
// what clubs offer for his pick, the picks made (?view=picks), his needs (?view=needs), and after the
// last round the undrafted players he wants (?view=undrafted).
export default function NflDraftRoomPage() {
  usePageHeader('Draft room')
  const search = useSearch({ from: '/nfl/draft-room' })
  const navigate = useNavigate({ from: '/nfl/draft-room' })
  const undrafted = search.view === 'undrafted'
  const draft = useGmDraft(undrafted ? 'undrafted' : 'board', search.position)
  const move = useGmMove()
  const [open, setOpen] = useState<Prospect | null>(null)
  const d = draft.data
  if (!d) return <GmWaiting title="Draft room" error={draft.error} onRetry={() => void draft.refetch()} />
  const over = d.status === 'over'
  const view = search.view === 'undrafted' || (over && search.view === undefined) ? 'undrafted' : (search.view ?? 'board')
  const show = (p: Prospect) => {
    move.reset()
    setOpen(p)
  }
  return (
    <GmFrame title="Draft room" about={about(d)} move={move}>
      {d.status === 'early' ? (
        <Text>
          The board opens in March, once the order of the {d.year} draft is set. Until then{' '}
          <Link to="/nfl/draft" search={{}} className="cc-nfl-link">
            past drafts
          </Link>{' '}
          show who went where.
        </Text>
      ) : (
        <>
          {!over && <Clock d={d} move={move} />}
          {d.offers.length > 0 && <ClockOffers d={d} move={move} />}
          <Segmented
            label="Draft room"
            options={[over ? { value: 'undrafted' as const, label: 'Undrafted' } : { value: 'board' as const, label: 'Board' }, { value: 'picks' as const, label: 'Picks' }, { value: 'needs' as const, label: 'Needs' }]}
            value={view}
            onChange={(v) => void navigate({ search: (s) => ({ ...s, view: v === 'board' || (over && v === 'undrafted') ? undefined : v }), replace: true })}
            grow
          />
          {(view === 'board' || view === 'undrafted') && (
            <Board
              d={d}
              undrafted={view === 'undrafted'}
              position={search.position}
              onPosition={(position) => void navigate({ search: (s) => ({ ...s, position }), replace: true })}
              onOpen={show}
              move={move}
            />
          )}
          {view === 'picks' && <Picks d={d} />}
          {view === 'needs' && <Needs needs={d.needs} season={d.year} />}
        </>
      )}
      {open && <ProspectSheet p={open} d={d} move={move} onClose={() => setOpen(null)} />}
    </GmFrame>
  )
}

function about(d: GmDraft): string {
  if (d.status === 'over') return `The ${d.year} draft is over. Undrafted players sign when the rookies report on Jul 1.`
  if (d.status === 'live') return `The ${d.year} NFL Draft, live: ${d.clock && d.clock.round !== d.today ? `rounds ${d.clock.round} to ${d.today}` : `round ${d.today}`} today.`
  if (d.status === 'day_over') return 'Today’s rounds are over. Continue for the next day.'
  return `The ${d.year} NFL Draft is ${shortDate(d.opens)} to ${shortDate(d.closes)}.`
}

function Clock({ d, move }: { d: GmDraft; move: GmMover }) {
  const c = d.clock
  if (!c) return null
  const live = d.status === 'live'
  const busy = move.isPending
  return (
    <section className="cc-gm-clock" aria-label="On the clock" data-yours={(live && c.yours) || undefined}>
      <div className="cc-gm-offer-head">
        <TeamCrest abbr={c.team.abbr} colors={briefColors(c.team)} size={40} />
        <span className="cc-honour-who">
          <span className="cc-label">
            {live ? 'On the clock' : 'Next'} · round {c.round}, pick {c.round_pick}
          </span>
          <span className="cc-gm-clock-team">
            {c.overall}. {c.yours ? 'You' : clubName(c.team)}
          </span>
          <span className="cc-honour-sub">{c.yours ? (live ? (d.advice?.text ?? 'Your pick.') : 'Your pick opens the day.') : c.until_you === null ? 'You have no picks left.' : `You pick in ${c.until_you}.`}</span>
        </span>
      </div>
      {live &&
        (d.assistant ? (
          <Text size="sm">Your assistant runs the draft. Take it back on the Front office page to pick yourself.</Text>
        ) : (
          <div className="cc-gm-clock-buttons">
            {!c.yours && (
              <>
                <Button disabled={busy} onClick={() => move.mutate({ do: 'go', to: 'mine' })}>
                  Sim to my next pick
                </Button>
                <Button variant="default" disabled={busy} onClick={() => move.mutate({ do: 'go', to: 'next' })}>
                  Next pick
                </Button>
                <Link to="/nfl/trades" search={{ club: c.team.key, pick: c.id }} className="cc-gm-button">
                  Trade for this pick
                </Link>
              </>
            )}
            {c.yours && d.advice && (
              <Button disabled={busy} onClick={() => d.advice && move.mutate({ do: 'pick', player: d.advice.player.id })}>
                Take {d.advice.player.name}
              </Button>
            )}
            <Button variant="default" disabled={busy} onClick={() => move.mutate({ do: 'go', to: 'finish' })}>
              Let my assistant finish today
            </Button>
          </div>
        ))}
    </section>
  )
}

function ClockOffers({ d, move }: { d: GmDraft; move: GmMover }) {
  return (
    <section className="cc-stat-section" aria-label="Offers for your pick">
      <h3 className="cc-stat-title">They want your pick</h3>
      {d.offers.map((o) => (
        <div key={o.club.key} className="cc-gm-package">
          <div>
            <b>{o.club.nickname}</b>: {o.get.map((g) => g.text).join(' and ')} for {o.send.map((g) => g.text).join(' and ')}
          </div>
          <Button
            variant="default"
            disabled={move.isPending}
            aria-label={`Trade the pick to the ${o.club.nickname}`}
            onClick={() => move.mutate({ do: 'trade', trade: { other: o.club.key, players: [], picks: o.picks, other_players: [], other_picks: o.other_picks } })}
          >
            Trade
          </Button>
        </div>
      ))}
    </section>
  )
}

function Board({ d, undrafted, position, onPosition, onOpen, move }: { d: GmDraft; undrafted: boolean; position?: string; onPosition: (p?: string) => void; onOpen: (p: Prospect) => void; move: GmMover }) {
  const wishes = d.wishes.map((w) => w.id)
  return (
    <section className="cc-stat-section" aria-label={undrafted ? 'Undrafted players' : 'The board'}>
      {undrafted && (
        <>
          <h3 className="cc-stat-title">Your list ({wishes.length})</h3>
          <p className="cc-stat-note">You sign up to {d.wish_limit}, in this order: one a round with the other clubs, the worst records first, so list a few more.</p>
          {wishes.length > 0 && (
            <div className="cc-gm-chips">
              {d.wishes.map((w) => (
                <button key={w.id} type="button" className="cc-gm-chip" disabled={move.isPending} aria-label={`Take ${w.name} off the list`} onClick={() => move.mutate({ do: 'wish', players: wishes.filter((x) => x !== w.id) })}>
                  {w.position} {w.name} ×
                </button>
              ))}
            </div>
          )}
        </>
      )}
      <NativeSelect className="cc-select cc-season-pick" label="Position" size="md" value={position ?? ''} onChange={(e) => onPosition(e.currentTarget.value || undefined)} data={[{ value: '', label: 'Any' }, ...POSITIONS.filter((p) => d.counts[p.key] || p.key === position).map((p) => ({ value: p.key, label: `${p.key} (${d.counts[p.key] ?? 0})` }))]} />
      <p className="cc-stat-note">Graded by your scouts: other clubs see some players differently, and nobody knows for sure.</p>
      {d.board.length === 0 ? (
        <p className="cc-stat-empty">Nobody.</p>
      ) : (
        <ol className="cc-honours-list" aria-label={undrafted ? 'Undrafted' : 'Board'}>
          {d.board.map((p) => (
            <li key={p.player.id} className={undrafted ? 'cc-gm-with-button' : undefined}>
              <button type="button" className="cc-gm-row" onClick={() => onOpen(p)}>
                <span className="cc-honour-lead">{p.player.position}</span>
                <span className="cc-num cc-gm-ovr">{Math.round(p.grade)}</span>
                <span className="cc-honour-who">
                  <span className="cc-honour-name">
                    {p.player.name}
                    {(p.need === 'need' || p.need === 'thin') && p.taken_there === 0 && <span className="cc-gm-tag">{p.need === 'need' ? 'Need' : 'Thin'}</span>}
                  </span>
                  <span className="cc-honour-sub">
                    {p.college?.school}
                    {p.stats && ` · ${p.stats}`}
                  </span>
                </span>
                <span className="cc-honour-figure">
                  <span className="cc-num">{rangeText(p.potential)}</span>
                  <span className="cc-figure-label">CEILING</span>
                </span>
              </button>
              {undrafted && (
                <Button variant="default" size="sm" disabled={move.isPending} aria-label={`${p.wanted ? 'Take off the list' : 'List'}: ${p.player.name}`} onClick={() => move.mutate({ do: 'wish', players: p.wanted ? wishes.filter((x) => x !== p.player.id) : [...wishes, p.player.id] })}>
                  {p.wanted ? 'Listed' : 'List'}
                </Button>
              )}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

function ProspectSheet({ p, d, move, onClose }: { p: Prospect; d: GmDraft; move: GmMover; onClose: () => void }) {
  const canPick = d.status === 'live' && d.clock?.yours && !d.assistant
  return (
    <Modal opened onClose={onClose} title={p.player.name} centered closeButtonProps={{ 'aria-label': 'Close', size: 44 }}>
      <div className="cc-confirm cc-gm-sheet">
        <GmSaid move={move} />
        <Text size="sm">
          <b>{p.player.position}</b> · {p.college?.school}
          {p.stats && ` · ${p.stats}`}
        </Text>
        <div className="cc-gm-facts">
          <Fact label="Scouts’ grade" value={p.grade.toFixed(1)} />
          <Fact label="In college now" value={rangeText(p.overall)} />
          <Fact label="Could reach" value={rangeText(p.potential)} />
          <Fact label="As a rookie pro" value={rangeText(p.as_pro)} />
          <Fact label="On the league’s board" value={`No. ${p.rank}`} />
          {p.expected !== null && <Fact label="Should go about" value={`Pick ${p.expected}`} />}
        </div>
        <Text size="sm" c="dimmed">
          College and the NFL are rated on their own scales: an 88 in college starts lower as a pro.
        </Text>
        {canPick ? (
          <Button loading={move.isPending} onClick={() => move.mutate({ do: 'pick', player: p.player.id }, { onSuccess: onClose })}>
            Draft {p.player.name}
          </Button>
        ) : (
          d.status !== 'over' && (
            <Text size="sm" c="dimmed">
              You can take him when you are on the clock.
            </Text>
          )
        )}
      </div>
    </Modal>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="cc-tile">
      <div className="cc-label">{label}</div>
      <div className="cc-nfl-money">{value}</div>
    </div>
  )
}

function Picks({ d }: { d: GmDraft }) {
  const rounds = [...new Set(d.picks.map((p) => p.round))]
  const [round, setRound] = useState(String(d.clock?.round ?? 1))
  return (
    <section className="cc-stat-section" aria-label="Picks">
      <h3 className="cc-stat-title">Yours</h3>
      <PickList picks={d.mine} label="Your picks" />
      <div className="cc-wrap-chips">
        <Segmented label="Round" variant="chips" options={rounds.map((r) => ({ value: String(r), label: `Rd ${r}` }))} value={round} onChange={setRound} />
      </div>
      <PickList picks={d.picks.filter((p) => String(p.round) === round)} label={`Round ${round}`} />
    </section>
  )
}

function PickList({ picks, label }: { picks: readonly RoomPick[]; label: string }) {
  if (picks.length === 0) return <p className="cc-stat-empty">None.</p>
  return (
    <ol className="cc-honours-list" aria-label={label}>
      {picks.map((p) => (
        <li key={p.id} className="cc-nfl-pick" data-mine={p.mine || undefined}>
          <span className="cc-honour-lead">{p.overall}</span>
          <TeamCrest abbr={p.team.abbr} colors={briefColors(p.team)} size={30} />
          <span className="cc-honour-who">
            <span className="cc-honour-name">{p.player ? `${p.player.position} ${p.player.name}` : clubName(p.team)}</span>
            <span className="cc-honour-sub">{[p.player ? clubName(p.team) : `Round ${p.round}, pick ${p.round_pick}`, p.compensatory ? 'compensatory' : p.from ? `from ${p.from}` : null].filter(Boolean).join(' · ')}</span>
          </span>
        </li>
      ))}
    </ol>
  )
}
