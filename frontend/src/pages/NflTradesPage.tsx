import { Button, Modal, NativeSelect, Skeleton, Text } from '@mantine/core'
import { useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import { errorText } from '../api/client'
import { useGmMove, useGmTrades, useTradeAsk, useTradeCheck, type Assets, type GmMover, type GmOffer, type Piece, type TradeAnswer, type TradeIn } from '../api/nflGm'
import { GmFrame, GmWaiting } from '../components/GmBits'
import Segmented from '../components/Segmented'
import TeamCrest from '../components/TeamCrest'
import { briefColors, shortDate } from '../lib/games'
import { clubName, dollars } from '../lib/nfl'
import { capText, readyTrade, rowNote, toggled } from '../lib/nflGm'
import { usePageHeader } from '../lib/pageHeader'

const NOTHING = { players: [], picks: [], other_players: [], other_picks: [] }
type Pieces = Omit<TradeIn, 'other'>

// Trades for the user's NFL club (docs/NFL.md, N4b): an offer built from both clubs' players and picks
// with the other club's answer as it is built, "What would you want?", and the offers other clubs have
// made (?view=offers). ?club= is the other club, ?want= and ?pick= something of its to ask for.
export default function NflTradesPage() {
  usePageHeader('Trades')
  const search = useSearch({ from: '/nfl/trades' })
  const navigate = useNavigate({ from: '/nfl/trades' })
  const trades = useGmTrades(search.club)
  const move = useGmMove()
  const t = trades.data
  if (!t) return <GmWaiting title="Trades" error={trades.error} onRetry={() => void trades.refetch()} />
  const waiting = t.offers.filter((o) => o.status === 'open').length
  const view = search.view ?? 'build'
  return (
    <GmFrame title="Trades" about={t.open ? (shortDate(t.deadline) ? `The deadline is ${shortDate(t.deadline)}. Your cap room: ${dollars(t.room)}.` : '') : `The deadline has passed: trades open again ${t.reopens ? shortDate(t.reopens) : 'in March'}.`} move={move}>
      <Segmented
        label="Trades"
        options={[
          { value: 'build', label: 'Make an offer' },
          { value: 'offers', label: waiting ? `Offers to you (${waiting})` : 'Offers to you' },
        ]}
        value={view}
        onChange={(v) => void navigate({ search: (s) => ({ ...s, view: v === 'offers' ? 'offers' : undefined }), replace: true })}
        grow
      />
      {view === 'offers' ? (
        <Offers offers={t.offers} assistant={t.assistant} move={move} />
      ) : (
        <>
          <NativeSelect
            className="cc-select"
            label="Trade with"
            size="md"
            value={search.club ?? ''}
            onChange={(e) => {
              const club = e.currentTarget.value || undefined
              move.reset()
              void navigate({ search: { club }, replace: true })
            }}
            data={[{ value: '', label: 'Pick a club' }, ...t.clubs.map((c) => ({ value: c.key, label: clubName(c) }))]}
          />
          {search.club && (t.theirs && t.other?.key === search.club ? <Builder key={`${search.club}-${search.pick ?? ''}-${search.want ?? ''}`} club={search.club} name={t.other.nickname} mine={t.mine} theirs={t.theirs} want={search.want} pick={search.pick} open={t.open} move={move} /> : <Skeleton h={300} radius="lg" />)}
        </>
      )}
    </GmFrame>
  )
}

function Builder({ club, name, mine, theirs, want, pick, open, move }: { club: string; name: string; mine: Assets; theirs: Assets; want?: number; pick?: number; open: boolean; move: GmMover }) {
  const [pieces, setPieces] = useState<Pieces>({
    ...NOTHING,
    other_players: want !== undefined && theirs.players.some((p) => p.player.id === want) ? [want] : [],
    other_picks: pick !== undefined && theirs.picks.some((k) => k.id === pick) ? [pick] : [],
  })
  const [adding, setAdding] = useState<'mine' | 'theirs' | null>(null)
  const ask = useTradeAsk()
  const trade = readyTrade({ other: club, ...pieces })
  const check = useTradeCheck(trade)
  const set = (next: Partial<Pieces>) => {
    ask.reset()
    move.reset()
    setPieces((p) => ({ ...p, ...next }))
  }
  const wants = pieces.other_players.length + pieces.other_picks.length > 0
  const answer = trade && !check.isPlaceholderData ? check.data : undefined
  return (
    <>
      <div className="cc-gm-sides">
        <Side title={`You get from the ${name}`} assets={theirs} players={pieces.other_players} picks={pieces.other_picks} onAdd={() => setAdding('theirs')} onPlayer={(id) => set({ other_players: toggled(pieces.other_players, id) })} onPick={(id) => set({ other_picks: toggled(pieces.other_picks, id) })} />
        <Side title="You send" assets={mine} players={pieces.players} picks={pieces.picks} onAdd={() => setAdding('mine')} onPlayer={(id) => set({ players: toggled(pieces.players, id) })} onPick={(id) => set({ picks: toggled(pieces.picks, id) })} />
      </div>
      <section className="cc-stat-section" aria-label="Their answer" aria-live="polite">
        {!trade ? (
          <Text size="sm" c="dimmed">
            {wants ? `Add what you would send, or ask the ${name} what they would want.` : `Start with what you want from the ${name}.`}
          </Text>
        ) : check.error ? (
          <p className="cc-gm-answer" data-level="no">
            {errorText(check.error)}
          </p>
        ) : answer ? (
          <TheirAnswer a={answer} />
        ) : (
          <Skeleton h={64} radius="md" />
        )}
        <div className="cc-game-buttons">
          <Button disabled={!trade || !answer?.accepts || !open} loading={move.isPending} onClick={() => trade && move.mutate({ do: 'trade', trade }, { onSuccess: () => setPieces(NOTHING) })}>
            Make the trade
          </Button>
          <Button variant="default" disabled={!wants || !open || answer?.accepts} loading={ask.isPending} onClick={() => ask.mutate({ other: club, ...pieces })}>
            What would you want?
          </Button>
        </div>
      </section>
      {ask.error && (
        <p className="cc-gm-answer" data-level="no" role="alert">
          {errorText(ask.error)}
        </p>
      )}
      {ask.data && (
        <section className="cc-stat-section" aria-label="What they would want">
          <p className="cc-gm-answer" data-level={ask.data.packages.length ? 'yes' : 'no'}>
            {ask.data.text}
          </p>
          {ask.data.packages.map((p, i) => (
            <div key={i} className="cc-gm-package">
              <div>
                <b>You send {list(p.send)}</b>
                <span className="cc-staff-sub">{capText(p.answer.cap_now, p.answer.cap_next)}</span>
              </div>
              <Button variant="default" aria-label={`Offer ${list(p.send)}`} onClick={() => set({ players: p.players, picks: p.picks })}>
                Offer this
              </Button>
            </div>
          ))}
        </section>
      )}
      {adding && (
        <Chooser
          title={adding === 'mine' ? 'What you send' : `What you want from the ${name}`}
          assets={adding === 'mine' ? mine : theirs}
          players={adding === 'mine' ? pieces.players : pieces.other_players}
          picks={adding === 'mine' ? pieces.picks : pieces.other_picks}
          onPlayer={(id) => set(adding === 'mine' ? { players: toggled(pieces.players, id) } : { other_players: toggled(pieces.other_players, id) })}
          onPick={(id) => set(adding === 'mine' ? { picks: toggled(pieces.picks, id) } : { other_picks: toggled(pieces.other_picks, id) })}
          onClose={() => setAdding(null)}
        />
      )}
    </>
  )
}

const list = (pieces: readonly Piece[]) => pieces.map((p) => p.text).join(', ')

function TheirAnswer({ a }: { a: TradeAnswer }) {
  const blocked = a.accepts && !a.ok
  return (
    <div className="cc-gm-their">
      <p className="cc-gm-answer" data-level={blocked ? 'no' : a.accepts ? 'yes' : a.share >= 0.7 ? 'maybe' : 'no'}>
        {blocked ? a.reason : a.said}
      </p>
      <div className="cc-bar" role="img" aria-label={`${Math.round(a.share * 100)}% of what they want`}>
        <span className="cc-bar-fill" style={{ width: `${Math.round(a.share * 100)}%`, background: a.accepts ? 'var(--cc-good)' : 'var(--cc-accent)' }} />
      </div>
      {a.ok && (
        <p className="cc-stat-note">
          For you: {capText(a.cap_now, a.cap_next)}
          {a.dead > 0 && `, with ${dollars(a.dead)} of dead money`}.{a.room_after !== null && ` It leaves ${dollars(a.room_after)} of room.`}
        </p>
      )}
    </div>
  )
}

function Side({ title, assets, players, picks, onAdd, onPlayer, onPick }: { title: string; assets: Assets; players: number[]; picks: number[]; onAdd: () => void; onPlayer: (id: number) => void; onPick: (id: number) => void }) {
  return (
    <section className="cc-gm-side" aria-label={title}>
      <h3 className="cc-stat-title">{title}</h3>
      <div className="cc-gm-chips">
        {assets.players
          .filter((p) => players.includes(p.player.id))
          .map((p) => (
            <button key={p.player.id} type="button" className="cc-gm-chip" aria-label={`Take out ${p.player.name}`} onClick={() => onPlayer(p.player.id)}>
              {p.player.position} {p.player.name} ({p.overall}) ×
            </button>
          ))}
        {assets.picks
          .filter((k) => picks.includes(k.id))
          .map((k) => (
            <button key={k.id} type="button" className="cc-gm-chip" aria-label={`Take out ${k.text}`} onClick={() => onPick(k.id)}>
              {k.text} ×
            </button>
          ))}
        <Button variant="light" size="sm" className="cc-gm-add" aria-label={`Add: ${title}`} onClick={onAdd}>
          Add
        </Button>
      </div>
    </section>
  )
}

function Chooser({ title, assets, players, picks, onPlayer, onPick, onClose }: { title: string; assets: Assets; players: number[]; picks: number[]; onPlayer: (id: number) => void; onPick: (id: number) => void; onClose: () => void }) {
  const [kind, setKind] = useState<'players' | 'picks'>('players')
  return (
    <Modal opened onClose={onClose} title={title} centered closeButtonProps={{ 'aria-label': 'Close', size: 44 }}>
      <div className="cc-confirm cc-gm-sheet">
        <Segmented
          label="Players or picks"
          options={[
            { value: 'players', label: 'Players' },
            { value: 'picks', label: 'Picks' },
          ]}
          value={kind}
          onChange={setKind}
          grow
        />
        <ul className="cc-honours-list cc-gm-choose" aria-label={kind}>
          {kind === 'players'
            ? assets.players.map((p) => (
                <li key={p.player.id}>
                  <button type="button" className="cc-gm-row" aria-pressed={players.includes(p.player.id)} data-on={players.includes(p.player.id) || undefined} onClick={() => onPlayer(p.player.id)}>
                    <span className="cc-honour-lead">{p.player.position}</span>
                    <span className="cc-num cc-gm-ovr">{p.overall}</span>
                    <span className="cc-honour-who">
                      <span className="cc-honour-name">{p.player.name}</span>
                      <span className="cc-honour-sub">
                        {rowNote(p)}
                        {p.contract && ` · ${dollars(p.contract.average)} a year`}
                      </span>
                      <span className="cc-honour-sub">{p.fresh ? 'Only just signed: no trade value yet' : `Worth ${p.worth}`}</span>
                    </span>
                    <span className="cc-gm-tick" aria-hidden="true">
                      {players.includes(p.player.id) ? '✓' : '+'}
                    </span>
                  </button>
                </li>
              ))
            : assets.picks.map((k) => (
                <li key={k.id}>
                  <button type="button" className="cc-gm-row" aria-pressed={picks.includes(k.id)} data-on={picks.includes(k.id) || undefined} onClick={() => onPick(k.id)}>
                    <span className="cc-honour-lead">{k.year}</span>
                    <span className="cc-num cc-gm-ovr">{k.round}</span>
                    <span className="cc-honour-who">
                      <span className="cc-honour-name">{k.text}</span>
                      <span className="cc-honour-sub">Round {k.round}</span>
                    </span>
                    <span className="cc-gm-tick" aria-hidden="true">
                      {picks.includes(k.id) ? '✓' : '+'}
                    </span>
                  </button>
                </li>
              ))}
        </ul>
        <Button onClick={onClose}>Done</Button>
      </div>
    </Modal>
  )
}

const STATUS: Record<GmOffer['status'], string> = { open: 'Waiting for your answer', accepted: 'You took it', declined: 'You turned it down', gone: 'No longer stands' }

function Offers({ offers, assistant, move }: { offers: readonly GmOffer[]; assistant: boolean; move: GmMover }) {
  if (offers.length === 0)
    return (
      <Text size="sm" c="dimmed">
        {assistant ? 'Your assistant runs trades: the clubs call him.' : 'No club has called. A few do each year: in March, and in the weeks before the deadline.'}
      </Text>
    )
  return (
    <ul className="cc-gm-offers" aria-label="Offers to you">
      {offers.map((o) => (
        <li key={o.id} className="cc-gm-offer" data-status={o.status}>
          <div className="cc-gm-offer-head">
            {o.club && <TeamCrest abbr={o.club.abbr} colors={briefColors(o.club)} size={30} />}
            <span className="cc-honour-who">
              <span className="cc-honour-name">{o.club ? clubName(o.club) : ''}</span>
              <span className="cc-honour-sub">
                {STATUS[o.status]}
                {o.status === 'open' && ` until ${shortDate(o.expires)}`}
              </span>
            </span>
          </div>
          <p>
            <b>You get</b> {list(o.get)}
            <br />
            <b>You send</b> {list(o.send)}
          </p>
          {o.status === 'open' && o.answer && (
            <>
              <p className="cc-stat-note">
                {o.text} {o.answer.ok ? `For you: ${capText(o.answer.cap_now, o.answer.cap_next)}.` : o.answer.reason}
              </p>
              <div className="cc-game-buttons">
                <Button disabled={move.isPending || !o.answer.ok} onClick={() => move.mutate({ do: 'answer', offer: o.id, accept: true })}>
                  Accept
                </Button>
                <Button variant="default" disabled={move.isPending} onClick={() => move.mutate({ do: 'answer', offer: o.id, accept: false })}>
                  Turn down
                </Button>
              </div>
            </>
          )}
        </li>
      ))}
    </ul>
  )
}
