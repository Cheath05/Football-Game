import { Button, Text } from '@mantine/core'
import { useNavigate } from '@tanstack/react-router'

import { errorText } from '../api/client'
import { usePlanChecked, useTodo } from '../api/weekly'
import { todoHref, todoTag } from '../lib/weekly'

/** Home's to-do card: what needs the player this week (an injured starter, a hole on the depth chart,
 * no game plan for the coming opponent, recruiting hours or a deadline), each a tap away from where
 * it's fixed. Nothing to do: a single "All set" line. */
export default function TodoCard() {
  const todo = useTodo()
  const keep = usePlanChecked()
  const navigate = useNavigate()
  const t = todo.data
  if (!t) return null
  if (t.items.length === 0) {
    return (
      <section className="cc-todo cc-todo-done" aria-label="This week’s to-do list">
        <span className="cc-todo-check" aria-hidden="true">
          ✓
        </span>
        <span>All set for this week</span>
      </section>
    )
  }
  return (
    <section className="cc-stat-section cc-todo" aria-labelledby="home-todo">
      <div className="cc-section-head">
        <h3 className="cc-stat-title" id="home-todo">
          This week
        </h3>
        <span className="cc-todo-count" aria-label={`${t.total} to do`}>
          {t.total}
        </span>
      </div>
      <ul className="cc-todo-list">
        {t.items.map((item) => {
          const href = todoHref(item.link)
          return (
            <li key={item.key} className="cc-todo-item" data-kind={item.kind}>
              <a
                href={href}
                className="cc-todo-link"
                onClick={(e) => {
                  if (e.metaKey || e.ctrlKey || e.shiftKey) return
                  e.preventDefault()
                  void navigate({ href })
                }}
              >
                <span className="cc-todo-tag">{todoTag(item.kind)}</span>
                <span className="cc-todo-title">{item.title}</span>
                {item.detail && <span className="cc-todo-detail">{item.detail}</span>}
              </a>
              {item.action === 'plan_checked' && (
                <Button variant="default" size="sm" className="cc-todo-action" loading={keep.isPending} onClick={() => keep.mutate()}>
                  Keep my plan
                </Button>
              )}
            </li>
          )
        })}
      </ul>
      {t.total > t.items.length && (
        <Text size="sm" c="dimmed">
          And {t.total - t.items.length} more.
        </Text>
      )}
      {keep.error && (
        <Text size="sm" c="red" role="alert">
          {errorText(keep.error)}
        </Text>
      )}
    </section>
  )
}
