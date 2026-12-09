import type { TeamSeason } from '../api/types'
import { seasonFinish } from '../lib/games'
import StatTable, { type Column } from './game/StatTable'

/** Its conference title game: "W 31-24 v UGA", once played. */
const titleGame = (s: TeamSeason) => {
  const g = s.title_game
  if (!g) return '–'
  return (
    <span className="cc-title-game" data-result={g.result} title={`${g.name ?? 'Conference championship'}: ${g.result === 'W' ? 'won' : 'lost'} ${g.score} against ${g.opponent.school}`}>
      <span className="cc-title-game-result">{g.result}</span> {g.score} v {g.opponent.abbr}
    </span>
  )
}

const COLUMNS: Column<TeamSeason>[] = [
  { label: 'W-L', title: 'Record', value: (s) => `${s.w}-${s.l}` },
  { label: 'CONF', title: 'Conference record', value: (s) => `${s.conf_w}-${s.conf_l}` },
  { label: 'TITLE GAME', title: 'Conference title game', value: titleGame, align: 'left' },
  { label: 'AP', title: 'Final AP rank', value: (s) => s.ap_rank ?? '–' },
  { label: 'CFP', title: 'Playoff seed or final committee rank', value: (s) => (s.cfp_seed ? `#${s.cfp_seed} seed` : (s.cfp_rank ?? '–')) },
  { label: 'POSTSEASON', title: 'How it ended', value: seasonFinish, align: 'left' },
]

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** "2 conference titles · 3 title games (2-1)": the conference honours over these seasons. */
function conferenceSummary(seasons: TeamSeason[]): string | undefined {
  if (seasons.length === 0) return undefined
  const titles = seasons.filter((s) => s.conference_champion).length
  const games = seasons.filter((s) => s.title_game)
  const won = games.filter((s) => s.title_game?.result === 'W').length
  const parts = [plural(titles, 'conference title', 'conference titles')]
  if (games.length) parts.push(`${plural(games.length, 'title game', 'title games')} (${won}-${games.length - won})`)
  return parts.join(' · ')
}

/** A team's finished seasons, newest first. A conference champion's season carries a trophy and
 * the conference's name, and its row is marked; the title game's result has its own column. */
export default function TeamSeasons({ seasons, title = 'Seasons', note }: { seasons: TeamSeason[]; title?: string; note?: string }) {
  return (
    <StatTable
      title={title}
      note={note ?? conferenceSummary(seasons)}
      rows={seasons}
      rowKey={(s) => s.season}
      highlight={(s) => s.conference_champion}
      first={{
        label: 'Season',
        value: (s) => (
          <span className="cc-season-cell">
            {s.season}
            {s.conference && <span className="cc-dim"> · {s.conference}</span>}
            {s.conference_champion && (
              <span className="cc-conf-champ" title={`${s.conference_name ?? s.conference ?? 'Conference'} champions`}>
                <TrophyGlyph />
                {s.conference ?? 'Conference'} champions
              </span>
            )}
          </span>
        ),
      }}
      columns={COLUMNS}
      empty="No finished seasons yet: the first ends after the playoff."
    />
  )
}

export function TrophyGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" fill="currentColor" style={{ flexShrink: 0 }}>
      <path d="M7 3h10v2h3v3a4 4 0 0 1-4 4h-.35A5 5 0 0 1 13 14.9V18h3v3H8v-3h3v-3.1A5 5 0 0 1 8.35 12H8a4 4 0 0 1-4-4V5h3V3Zm0 4H6v1a2 2 0 0 0 1 1.73V7Zm10 0v2.73A2 2 0 0 0 18 8V7h-1Z" />
    </svg>
  )
}
