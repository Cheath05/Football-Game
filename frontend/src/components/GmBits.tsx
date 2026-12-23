import { Alert, Button, Skeleton, Stack, Text, Title } from '@mantine/core'
import { Link, useNavigate, useRouterState } from '@tanstack/react-router'
import type { ReactNode } from 'react'

import { ApiError, errorText } from '../api/client'
import type { Answer, GmMover, GmTodo } from '../api/nflGm'
import { shortDate } from '../lib/games'
import { GM_TABS } from '../lib/nflGm'
import QueryProblem from './QueryProblem'

/** The general manager's pages (docs/NFL.md, N4b), each a link of its own. */
export function GmTabs() {
  const path = useRouterState({ select: (s) => s.location.pathname })
  return (
    <nav className="cc-nfl-tabs" aria-label="Front office pages">
      {GM_TABS.map((tab) => (
        <Link key={tab.to} to={tab.to} className="cc-follow-chip cc-nfl-tab" data-on={path === tab.to || undefined} aria-current={path === tab.to ? 'page' : undefined}>
          {tab.label}
        </Link>
      ))}
    </nav>
  )
}

/** A page's title, its tabs and what the last move did. */
export function GmFrame({ title, about, move, children }: { title: string; about?: ReactNode; move: GmMover; children: ReactNode }) {
  return (
    <Stack gap="md" className="cc-gm">
      <div>
        <Title order={2}>{title}</Title>
        {about && (
          <Text size="sm" c="dimmed">
            {about}
          </Text>
        )}
      </div>
      <GmTabs />
      <GmSaid move={move} />
      {children}
    </Stack>
  )
}

/** What the last move did, or why it was refused. */
export function GmSaid({ move }: { move: GmMover }) {
  if (move.error)
    return (
      <Alert color="red" variant="light" role="alert" withCloseButton onClose={() => move.reset()} closeButtonLabel="Dismiss">
        {errorText(move.error)}
      </Alert>
    )
  if (move.data)
    return (
      <Alert color="green" variant="light" role="status" withCloseButton onClose={() => move.reset()} closeButtonLabel="Dismiss">
        {move.data.text}
      </Alert>
    )
  return null
}

/** While a page loads, and for a user who has no NFL team. */
export function GmWaiting({ title, error, onRetry }: { title: string; error: Error | null; onRetry: () => void }) {
  if (error instanceof ApiError && error.status === 404)
    return (
      <Stack gap="md">
        <Title order={2}>{title}</Title>
        <Text>{error.message.charAt(0).toUpperCase() + error.message.slice(1)}.</Text>
        <Link className="cc-nfl-link" to="/nfl">
          The NFL’s scores
        </Link>
      </Stack>
    )
  if (error) return <QueryProblem error={error} onRetry={onRetry} />
  return (
    <Stack gap="md">
      <Skeleton h={40} w={220} />
      <Skeleton h={90} radius="lg" />
      <Skeleton h={420} radius="lg" />
    </Stack>
  )
}

/** One list of what needs a decision: each a tap from where it is made, and what an assistant can do
 * at once is a button. */
export function GmTodoList({ items, move }: { items: readonly GmTodo[]; move: GmMover }) {
  const navigate = useNavigate()
  if (items.length === 0)
    return (
      <section className="cc-todo cc-todo-done" aria-label="What needs you">
        <span className="cc-todo-check" aria-hidden="true">
          ✓
        </span>
        <span>Nothing waits for you</span>
      </section>
    )
  return (
    <section className="cc-stat-section cc-todo" aria-labelledby="gm-todo">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="gm-todo">
          What needs you
        </h3>
        <span className="cc-todo-count">{items.length}</span>
      </div>
      <ul className="cc-todo-list">
        {items.map((t) => {
          const area = t.area
          const canDo = (area === 'contracts' && !t.key.startsWith('rookies')) || area === 'free_agency' || (area === 'squads' && t.key !== 'practice' && t.key !== 'short')
          return (
            <li key={t.key} className="cc-todo-item cc-gm-todo" data-kind="deadline">
              <a
                href={t.page}
                className="cc-todo-link"
                onClick={(e) => {
                  if (e.metaKey || e.ctrlKey || e.shiftKey) return
                  e.preventDefault()
                  void navigate({ href: t.page })
                }}
              >
                {t.day && <span className="cc-todo-tag">By {shortDate(t.day)}</span>}
                <span className="cc-todo-title">{t.label}</span>
                {t.detail && <span className="cc-todo-detail">{t.detail}</span>}
              </a>
              {canDo && area && (
                <Button
                  variant="default"
                  size="sm"
                  className="cc-todo-action"
                  aria-label={`Assistant: ${t.label}`}
                  loading={move.isPending && move.variables.do === 'assist' && move.variables.area === area}
                  disabled={move.isPending}
                  onClick={() => move.mutate({ do: 'assist', area })}
                >
                  Assistant
                </Button>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

/** What a player or a club is likely to say, coloured by how good the news is. */
export function AnswerLine({ answer }: { answer: Answer }) {
  return (
    <p className="cc-gm-answer" data-level={answer.level}>
      {answer.text}
    </p>
  )
}

/** A few figures side by side: "Room $12.4M". */
export function Figures({ items }: { items: readonly { label: string; value: string; bad?: boolean }[] }) {
  return (
    <div className="cc-nfl-cap" role="list">
      {items.map((i) => (
        <div key={i.label} className="cc-tile" role="listitem" data-tone={i.bad ? 'over' : undefined}>
          <div className="cc-label">{i.label}</div>
          <div className="cc-nfl-money">{i.value}</div>
        </div>
      ))}
    </div>
  )
}

/** A player as a row that opens his sheet: position, overall, name and a note, a figure at the end. */
export function PlayerRowButton({ player, overall, note, tags, figure, figureLabel, onClick, pressed }: {
  player: { id: number; name: string; position: string }
  overall: number | string
  note: ReactNode
  tags?: readonly string[]
  figure: ReactNode
  figureLabel: string
  onClick: () => void
  pressed?: boolean
}) {
  return (
    <button type="button" className="cc-gm-row" onClick={onClick} aria-pressed={pressed} data-on={pressed || undefined}>
      <span className="cc-honour-lead">{player.position}</span>
      <span className="cc-num cc-gm-ovr">{overall}</span>
      <span className="cc-honour-who">
        <span className="cc-honour-name">
          {player.name}
          {tags?.map((t) => (
            <span key={t} className="cc-gm-tag">
              {t}
            </span>
          ))}
        </span>
        <span className="cc-honour-sub">{note}</span>
      </span>
      <span className="cc-honour-figure">
        <span className="cc-num">{figure}</span>
        <span className="cc-figure-label">{figureLabel}</span>
      </span>
    </button>
  )
}
