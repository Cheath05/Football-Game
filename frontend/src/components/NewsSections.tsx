import { Button } from '@mantine/core'
import { useState } from 'react'

import type { NewsItem, NewsSection } from '../api/types'
import { useDevice } from '../lib/device'
import { shortDate } from '../lib/games'
import { useLeague } from '../lib/league'
import FavoriteMark from './FavoriteMark'

const SECTIONS: readonly { key: NewsSection; title: string }[] = [
  { key: 'team', title: 'Your team' },
  { key: 'conference', title: 'Your conference' },
  { key: 'recruiting', title: 'Recruiting' },
  { key: 'national', title: 'College football' },
  { key: 'nfl', title: 'NFL' },
]
// An NFL user's: his club, his division, the league, then college football.
const NFL_SECTIONS: readonly { key: NewsSection; title: string }[] = [
  { key: 'team', title: 'Your team' },
  { key: 'conference', title: 'Your division' },
  { key: 'nfl', title: 'NFL' },
  { key: 'national', title: 'College football' },
  { key: 'recruiting', title: 'College recruiting' },
]
const FOLDED = 3 // a long section shows this many on a phone until it is opened

/** The news under its headers (your team, your conference, recruiting and the portal, the rest of
 * college football), newest first in each. On a phone a long section shows its newest few and a
 * "Show more" button. News about the user's favourite NFL team has a star. */
export default function NewsSections({ items }: { items: NewsItem[] }) {
  const sections = useLeague() === 'nfl' ? NFL_SECTIONS : SECTIONS
  if (items.length === 0) return <p className="cc-stat-empty">Nothing yet.</p>
  return (
    <div className="cc-news-sections">
      {sections.map(({ key, title }) => {
        const list = items.filter((n) => (n.section ?? 'national') === key)
        return list.length > 0 && <Section key={key} id={key} title={title} items={list} />
      })}
    </div>
  )
}

function Section({ id, title, items }: { id: string; title: string; items: NewsItem[] }) {
  const { phone } = useDevice()
  const [open, setOpen] = useState(false)
  const shown = phone && !open ? items.slice(0, FOLDED) : items
  const more = items.length - shown.length
  return (
    <section className="cc-news-section" aria-labelledby={`news-${id}`} data-section={id}>
      <h4 className="cc-news-section-title" id={`news-${id}`}>
        {title}
      </h4>
      <ul className="cc-news" aria-label={title}>
        {shown.map((item, i) => (
          <li key={i} className="cc-news-item" data-kind={item.kind} data-favorite={item.favorite || undefined}>
            <span className="cc-news-date">{shortDate(item.date)}</span>
            <span className="cc-news-headline">
              {item.favorite && <FavoriteMark />}
              {item.headline}
            </span>
            {item.body && <span className="cc-news-body">{item.body}</span>}
          </li>
        ))}
      </ul>
      {more > 0 && (
        <Button variant="subtle" size="sm" onClick={() => setOpen(true)} className="cc-news-more">
          Show {more} more
        </Button>
      )}
    </section>
  )
}
