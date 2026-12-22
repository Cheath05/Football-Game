import { Text, Title } from '@mantine/core'
import type { ReactNode } from 'react'

import type { PlayerCareerStats, PlayerSeason, StatTotals } from '../api/types'
import { useDevice } from '../lib/device'
import { average, stat } from '../lib/gameReport'
import StatTable, { type Column } from './game/StatTable'

// A player's seasons (footsim 1.2): a line per season and school with his stats, as his position
// makes them matter, and his career's totals. A computer shows a table per kind of stat; a phone
// keeps a few key columns in one table and folds the rest away under "Every stat".

interface Row {
  key: string
  season: number | null // null: the career's totals
  school: string | null // its abbreviation
  current: boolean
  games: number
  stats: StatTotals
}

const v = (r: Row, group: string, field: string) => r.stats[group]?.[field] ?? 0

/** NCAA passer rating. */
function rating(r: Row): string {
  const att = v(r, 'passing', 'att')
  if (!att) return '–'
  return ((8.4 * v(r, 'passing', 'yds') + 330 * v(r, 'passing', 'td') + 100 * v(r, 'passing', 'comp') - 200 * v(r, 'passing', 'int')) / att).toFixed(1)
}

const G: Column<Row> = { label: 'G', title: 'Games with a stat line', value: (r) => r.games }

const GROUPS: { group: string; title: string; columns: Column<Row>[] }[] = [
  {
    group: 'passing',
    title: 'Passing',
    columns: [
      { label: 'C/ATT', title: 'Completions / attempts', value: (r) => `${v(r, 'passing', 'comp')}/${v(r, 'passing', 'att')}` },
      { label: 'YDS', title: 'Passing yards', value: (r) => v(r, 'passing', 'yds') },
      { label: 'AVG', title: 'Yards per attempt', value: (r) => average(v(r, 'passing', 'yds'), v(r, 'passing', 'att')) },
      { label: 'TD', title: 'Touchdown passes', value: (r) => v(r, 'passing', 'td') },
      { label: 'INT', title: 'Interceptions thrown', value: (r) => v(r, 'passing', 'int') },
      { label: 'RTG', title: 'Passer rating (NCAA)', value: rating },
    ],
  },
  {
    group: 'rushing',
    title: 'Rushing',
    columns: [
      { label: 'CAR', title: 'Carries', value: (r) => v(r, 'rushing', 'car') },
      { label: 'YDS', title: 'Rushing yards', value: (r) => v(r, 'rushing', 'yds') },
      { label: 'AVG', title: 'Yards per carry', value: (r) => average(v(r, 'rushing', 'yds'), v(r, 'rushing', 'car')) },
      { label: 'TD', title: 'Rushing touchdowns', value: (r) => v(r, 'rushing', 'td') },
      { label: 'LONG', title: 'Longest run', value: (r) => v(r, 'rushing', 'long') },
    ],
  },
  {
    group: 'receiving',
    title: 'Receiving',
    columns: [
      { label: 'REC', title: 'Receptions', value: (r) => v(r, 'receiving', 'rec') },
      { label: 'YDS', title: 'Receiving yards', value: (r) => v(r, 'receiving', 'yds') },
      { label: 'AVG', title: 'Yards per catch', value: (r) => average(v(r, 'receiving', 'yds'), v(r, 'receiving', 'rec')) },
      { label: 'TD', title: 'Receiving touchdowns', value: (r) => v(r, 'receiving', 'td') },
      { label: 'LONG', title: 'Longest catch', value: (r) => v(r, 'receiving', 'long') },
    ],
  },
  {
    group: 'defense',
    title: 'Defense',
    columns: [
      { label: 'TKL', title: 'Total tackles', value: (r) => stat(v(r, 'defense', 'tkl')) },
      { label: 'TFL', title: 'Tackles for loss', value: (r) => stat(v(r, 'defense', 'tfl')) },
      { label: 'SACK', title: 'Sacks', value: (r) => stat(v(r, 'defense', 'sacks')) },
      { label: 'INT', title: 'Interceptions', value: (r) => v(r, 'defense', 'int') },
      { label: 'PD', title: 'Passes defended', value: (r) => v(r, 'defense', 'pd') },
      { label: 'FF', title: 'Fumbles forced', value: (r) => v(r, 'defense', 'ff') },
      { label: 'TD', title: 'Defensive touchdowns', value: (r) => v(r, 'defense', 'td') },
    ],
  },
  {
    group: 'kicking',
    title: 'Kicking',
    columns: [
      { label: 'FG', title: 'Field goals made / attempted', value: (r) => `${v(r, 'kicking', 'fgm')}/${v(r, 'kicking', 'fga')}` },
      { label: 'LONG', title: 'Longest field goal', value: (r) => (v(r, 'kicking', 'fgm') > 0 ? v(r, 'kicking', 'long') : '–') },
      { label: 'XP', title: 'Extra points made / attempted', value: (r) => `${v(r, 'kicking', 'xpm')}/${v(r, 'kicking', 'xpa')}` },
      { label: 'PTS', title: 'Points', value: (r) => v(r, 'kicking', 'pts') },
    ],
  },
  {
    group: 'punting',
    title: 'Punting',
    columns: [
      { label: 'NO', title: 'Punts', value: (r) => v(r, 'punting', 'punts') },
      { label: 'AVG', title: 'Yards per punt', value: (r) => average(v(r, 'punting', 'yds'), v(r, 'punting', 'punts')) },
      { label: 'IN20', title: 'Downed inside the 20', value: (r) => v(r, 'punting', 'in20') },
      { label: 'LONG', title: 'Longest punt', value: (r) => v(r, 'punting', 'long') },
    ],
  },
  {
    group: 'returns',
    title: 'Returns',
    columns: [
      { label: 'KR', title: 'Kick returns', value: (r) => v(r, 'returns', 'kr') },
      { label: 'KR YDS', title: 'Kick return yards', value: (r) => v(r, 'returns', 'kr_yds') },
      { label: 'PR', title: 'Punt returns', value: (r) => v(r, 'returns', 'pr') },
      { label: 'PR YDS', title: 'Punt return yards', value: (r) => v(r, 'returns', 'pr_yds') },
      { label: 'TD', title: 'Return touchdowns', value: (r) => v(r, 'returns', 'td') },
    ],
  },
]

/** The stat groups that matter at a position, most first. */
const BY_POSITION: Record<string, string[]> = {
  QB: ['passing', 'rushing'],
  RB: ['rushing', 'receiving'],
  FB: ['rushing', 'receiving'],
  WR: ['receiving', 'rushing'],
  TE: ['receiving'],
  K: ['kicking'],
  P: ['punting'],
}
const DEFENSE = new Set(['DT', 'EDGE', 'LB', 'CB', 'S'])

/** The phone's key columns at a position (after G). */
function keyColumns(position: string): Column<Row>[] {
  const pick = (group: string, labels: string[]) => {
    const cols = GROUPS.find((g) => g.group === group)?.columns ?? []
    return labels.map((l) => cols.find((c) => c.label === l)).filter((c): c is Column<Row> => !!c)
  }
  if (position === 'QB') return pick('passing', ['YDS', 'TD', 'INT'])
  if (position === 'RB' || position === 'FB') return pick('rushing', ['YDS', 'AVG', 'TD'])
  if (position === 'WR' || position === 'TE') return pick('receiving', ['REC', 'YDS', 'TD'])
  if (position === 'K') return pick('kicking', ['FG', 'XP'])
  if (position === 'P') return pick('punting', ['NO', 'AVG'])
  if (DEFENSE.has(position)) return pick('defense', ['TKL', 'SACK', 'INT'])
  return []
}

const any = (stats: StatTotals, group: string) => Object.entries(stats[group] ?? {}).some(([k, n]) => k !== 'long' && n > 0)

const first = {
  label: 'Season',
  value: (r: Row): ReactNode =>
    r.season === null ? (
      <span className="cc-season-cell">Career</span>
    ) : (
      <span className="cc-season-cell">
        {r.season}
        {r.school && <span className="cc-dim"> · {r.school}</span>}
        {r.current && <span className="cc-dim"> (so far)</span>}
      </span>
    ),
}

export default function PlayerSeasons({ position, seasons, career, inCareer, title = 'Seasons', empty = 'No stats yet: his seasons show here once he plays.' }: {
  position: string
  seasons: PlayerSeason[]
  career: PlayerCareerStats | null
  inCareer: boolean
  title?: string // a pro has two: his NFL seasons and his college ones
  empty?: string
}) {
  const { phone } = useDevice()
  if (seasons.length === 0) {
    if (!inCareer) return null
    return (
      <section className="cc-player-seasons" aria-label={title}>
        <Title order={3}>{title}</Title>
        <Text size="sm" c="dimmed" mt={6}>
          {empty}
        </Text>
      </section>
    )
  }
  const rows: Row[] = [...seasons]
    .reverse() // newest first
    .map((s) => ({ key: `${s.season}-${s.team?.key ?? ''}`, season: s.season, school: s.team?.abbr ?? null, current: s.current, games: s.games, stats: s.stats }))
  if (career && seasons.length > 1) rows.push({ key: 'career', season: null, school: null, current: false, games: career.games, stats: career.stats })
  const totals = career?.stats ?? {}
  const mine = BY_POSITION[position] ?? (DEFENSE.has(position) ? ['defense'] : [])
  const shown = [...mine, ...GROUPS.map((g) => g.group).filter((g) => !mine.includes(g) && any(totals, g))]
  const tables = shown.map((group) => {
    const g = GROUPS.find((x) => x.group === group)
    if (!g) return null
    return <StatTable key={group} title={g.title} rows={rows} rowKey={(r) => r.key} first={first} columns={[G, ...g.columns]} empty="None yet." highlight={(r) => r.season === null} />
  })
  const note = career ? `${career.seasons} ${career.seasons === 1 ? 'season' : 'seasons'}, ${career.games} ${career.games === 1 ? 'game' : 'games'} with a stat line` : undefined
  if (!phone) {
    return (
      <section className="cc-player-seasons" aria-label={title} data-testid="player-seasons">
        <div className="cc-section-head">
          <Title order={3}>{title}</Title>
          {note && (
            <Text size="sm" c="dimmed">
              {note}
            </Text>
          )}
        </div>
        {tables.length ? tables : <StatTable title="Games" rows={rows} rowKey={(r) => r.key} first={first} columns={[G]} empty="None yet." highlight={(r) => r.season === null} />}
      </section>
    )
  }
  return (
    <section className="cc-player-seasons" aria-label={title} data-testid="player-seasons">
      <StatTable title={title} note={note} rows={rows} rowKey={(r) => r.key} first={first} columns={[G, ...keyColumns(position)]} empty="None yet." highlight={(r) => r.season === null} />
      {tables.length > 0 && (
        <details className="cc-fold cc-seasons-fold">
          <summary>Every stat</summary>
          <div className="cc-seasons-all">{tables}</div>
        </details>
      )}
    </section>
  )
}
