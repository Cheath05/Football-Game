import { useId, type ReactNode } from 'react'

export interface Column<Row> {
  label: string // the header: "YDS"
  title: string // what it means, for screen readers and on hover: "Yards"
  value: (row: Row) => ReactNode
  align?: 'left' // figures are right-aligned; text isn't
  sorted?: boolean // the column the rows are ordered by (best first)
}

/** A box-score table: its title, then a row per player (or drive). The first column (who) stays
 * pinned on the left while the figures scroll sideways inside the table's own box, so a narrow
 * screen never scrolls the page itself sideways. */
export default function StatTable<Row>({ title, rows, rowKey, first, columns, empty, highlight, note }: {
  title: string
  rows: readonly Row[]
  rowKey: (row: Row, index: number) => string | number
  first: { label: string; value: (row: Row) => ReactNode }
  columns: readonly Column<Row>[]
  empty: string // what an empty table says instead: "No punts."
  highlight?: (row: Row) => boolean // a row to mark: the player's own team
  note?: string // a line under the title: how the rows are ordered
}) {
  const id = useId()
  return (
    <section className="cc-stat-section" aria-labelledby={id}>
      <h3 className="cc-stat-title" id={id}>
        {title}
      </h3>
      {note && <p className="cc-stat-note">{note}</p>}
      {rows.length === 0 ? (
        <p className="cc-stat-empty">{empty}</p>
      ) : (
        <div className="cc-table-scroll" role="region" aria-labelledby={id} tabIndex={0}>
          <table className="cc-stat-table">
            <thead>
              <tr>
                <th scope="col" className="cc-sticky">
                  {first.label}
                </th>
                {columns.map((c, i) => (
                  <th key={i} scope="col" data-align={c.align} data-sorted={c.sorted || undefined} aria-sort={c.sorted ? 'descending' : undefined}>
                    <abbr title={c.title}>{c.label}</abbr>
                    {c.sorted && <span aria-hidden="true"> ▾</span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={rowKey(row, i)} data-mine={highlight?.(row) || undefined}>
                  <th scope="row" className="cc-sticky">
                    {first.value(row)}
                  </th>
                  {columns.map((c, j) => (
                    <td key={j} data-align={c.align} data-sorted={c.sorted || undefined}>
                      {c.value(row)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
