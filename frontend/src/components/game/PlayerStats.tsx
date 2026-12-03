import type { DefenseLine, GameReport, KickingLine, PassingLine, PlayerRef, PuntingLine, ReceivingLine, ReturnLine, RushingLine, Side } from '../../api/types'
import { SIDES, average, stat } from '../../lib/gameReport'
import Segmented from '../Segmented'
import PlayerName from './PlayerName'
import StatTable, { type Column } from './StatTable'

const PASSING: Column<PassingLine>[] = [
  { label: 'C/ATT', title: 'Completions / attempts', value: (l) => `${l.comp}/${l.att}` },
  { label: 'YDS', title: 'Passing yards', value: (l) => l.yds },
  { label: 'AVG', title: 'Yards per attempt', value: (l) => average(l.yds, l.att) },
  { label: 'TD', title: 'Touchdown passes', value: (l) => l.td },
  { label: 'INT', title: 'Interceptions thrown', value: (l) => l.int },
  { label: 'SCK', title: 'Times sacked', value: (l) => l.sacked },
  { label: 'LONG', title: 'Longest completion', value: (l) => l.long },
  { label: 'RTG', title: 'Passer rating (NCAA)', value: (l) => l.rating.toFixed(1) },
]

const RUSHING: Column<RushingLine>[] = [
  { label: 'CAR', title: 'Carries (sacks count as rushes)', value: (l) => l.car },
  { label: 'YDS', title: 'Rushing yards', value: (l) => l.yds },
  { label: 'AVG', title: 'Yards per carry', value: (l) => average(l.yds, l.car) },
  { label: 'TD', title: 'Rushing touchdowns', value: (l) => l.td },
  { label: 'LONG', title: 'Longest run', value: (l) => l.long },
  { label: 'FUM', title: 'Fumbles lost', value: (l) => l.fum_lost },
]

const RECEIVING: Column<ReceivingLine>[] = [
  { label: 'REC', title: 'Receptions', value: (l) => l.rec },
  { label: 'TGT', title: 'Targets', value: (l) => l.tgt },
  { label: 'YDS', title: 'Receiving yards', value: (l) => l.yds },
  { label: 'AVG', title: 'Yards per catch', value: (l) => average(l.yds, l.rec) },
  { label: 'TD', title: 'Receiving touchdowns', value: (l) => l.td },
  { label: 'LONG', title: 'Longest catch', value: (l) => l.long },
]

const DEFENSE: Column<DefenseLine>[] = [
  { label: 'TKL', title: 'Total tackles', value: (l) => stat(l.tkl) },
  { label: 'SOLO', title: 'Solo tackles', value: (l) => stat(l.solo) },
  { label: 'AST', title: 'Assisted tackles', value: (l) => stat(l.ast) },
  { label: 'TFL', title: 'Tackles for loss', value: (l) => stat(l.tfl) },
  { label: 'SACK', title: 'Sacks', value: (l) => stat(l.sacks) },
  { label: 'INT', title: 'Interceptions', value: (l) => l.int },
  { label: 'PD', title: 'Passes defended', value: (l) => l.pd },
  { label: 'FF', title: 'Fumbles forced', value: (l) => l.ff },
  { label: 'FR', title: 'Fumbles recovered', value: (l) => l.fr },
  { label: 'TD', title: 'Defensive touchdowns', value: (l) => l.td },
]

const KICKING: Column<KickingLine>[] = [
  { label: 'FG', title: 'Field goals made / attempted', value: (l) => `${l.fgm}/${l.fga}` },
  { label: 'LONG', title: 'Longest field goal', value: (l) => (l.fgm > 0 ? l.long : '–') },
  { label: 'XP', title: 'Extra points made / attempted', value: (l) => `${l.xpm}/${l.xpa}` },
  { label: 'PTS', title: 'Points', value: (l) => l.pts },
]

const PUNTING: Column<PuntingLine>[] = [
  { label: 'NO', title: 'Punts', value: (l) => l.punts },
  { label: 'YDS', title: 'Punting yards', value: (l) => l.yds },
  { label: 'AVG', title: 'Yards per punt', value: (l) => average(l.yds, l.punts) },
  { label: 'LONG', title: 'Longest punt', value: (l) => l.long },
  { label: 'IN20', title: 'Downed inside the 20', value: (l) => l.in20 },
  { label: 'TB', title: 'Touchbacks', value: (l) => l.tb },
]

const RETURNS: Column<ReturnLine>[] = [
  { label: 'KR', title: 'Kick returns', value: (l) => l.kr },
  { label: 'KR YDS', title: 'Kick return yards', value: (l) => l.kr_yds },
  { label: 'PR', title: 'Punt returns', value: (l) => l.pr },
  { label: 'PR YDS', title: 'Punt return yards', value: (l) => l.pr_yds },
  { label: 'LONG', title: 'Longest return', value: (l) => l.long },
  { label: 'TD', title: 'Return touchdowns', value: (l) => l.td },
]

const PLAYER = { label: 'Player', value: (p: PlayerRef) => <PlayerName player={p} /> }
const key = (p: PlayerRef, i: number) => `${p.id}:${i}`

/** The Players tab: one team's players at a time (a switch between the two), in the box score's
 * usual tables. A name links to the player's page, except an FCS player's. */
export default function PlayerStats({ report, side, onSide }: { report: GameReport; side: Side; onSide: (side: Side) => void }) {
  const lines = report.players[side]
  const team = report[side]
  return (
    <div className="cc-players">
      <Segmented
        label="Team"
        grow
        options={SIDES.map((s) => ({ value: s, label: report[s].abbr }))}
        value={side}
        onChange={onSide}
      />
      <p className="cc-sr" aria-live="polite">
        {team.school} players
      </p>
      <StatTable title="Passing" rows={lines.passing} rowKey={key} first={PLAYER} columns={PASSING} empty="No passes thrown." />
      <StatTable title="Rushing" rows={lines.rushing} rowKey={key} first={PLAYER} columns={RUSHING} empty="No rushes." />
      <StatTable title="Receiving" rows={lines.receiving} rowKey={key} first={PLAYER} columns={RECEIVING} empty="No catches." />
      <StatTable title="Defense" rows={lines.defense} rowKey={key} first={PLAYER} columns={DEFENSE} empty="No tackles." />
      <StatTable title="Kicking" rows={lines.kicking} rowKey={key} first={PLAYER} columns={KICKING} empty="No kicks." />
      <StatTable title="Punting" rows={lines.punting} rowKey={key} first={PLAYER} columns={PUNTING} empty="No punts." />
      <StatTable title="Returns" rows={lines.returns} rowKey={key} first={PLAYER} columns={RETURNS} empty="No returns." />
    </div>
  )
}
