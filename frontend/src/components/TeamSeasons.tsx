import type { TeamSeason } from '../api/types'
import { seasonFinish } from '../lib/games'
import StatTable, { type Column } from './game/StatTable'

const COLUMNS: Column<TeamSeason>[] = [
  { label: 'W-L', title: 'Record', value: (s) => `${s.w}-${s.l}` },
  { label: 'CONF', title: 'Conference record', value: (s) => `${s.conf_w}-${s.conf_l}${s.conference_champion ? ' ★' : ''}` },
  { label: 'AP', title: 'Final AP rank', value: (s) => s.ap_rank ?? '–' },
  { label: 'CFP', title: 'Playoff seed or final committee rank', value: (s) => (s.cfp_seed ? `#${s.cfp_seed} seed` : (s.cfp_rank ?? '–')) },
  { label: 'POSTSEASON', title: 'How it ended', value: seasonFinish, align: 'left' },
]

/** A team's finished seasons, newest first (★: conference champion). */
export default function TeamSeasons({ seasons, title = 'Seasons' }: { seasons: TeamSeason[]; title?: string }) {
  return (
    <StatTable
      title={title}
      rows={seasons}
      rowKey={(s) => s.season}
      first={{ label: 'Season', value: (s) => <span className="cc-season-cell">{s.season}{s.conference && <span className="cc-dim"> · {s.conference}</span>}</span> }}
      columns={COLUMNS}
      empty="No finished seasons yet: the first ends after the playoff."
    />
  )
}
