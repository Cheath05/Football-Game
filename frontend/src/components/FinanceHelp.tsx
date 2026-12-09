import type { FinanceRules, FinancesOut } from '../api/types'
import { money } from '../lib/management'
import Explain from './Explain'

// The Finances page's "How this works" help (M8), in plain words with the game's own numbers
// (money.yaml, served with the page as `rules`). Every claim is what the code does.

const pct = (x: number) => `${Math.round(x * 100)}%`

/** Where the money comes from and where it goes. */
export function MoneyHelp({ rules: r }: { rules: FinanceRules }) {
  return (
    <Explain title="How this works: money in and out">
      <p>
        <b>Money in.</b> TV (by conference: Power Four schools get far more), donors (by prestige, more after a winning season), tickets at every home game (seats × how full × price;
        fuller when you win, are prestigious, or have a better stadium), {money(r.cfp_per_round)} for each playoff game you play and {money(r.bowl)} for a bowl. Group of Six schools also get
        support from the university.
      </p>
      <p>
        <b>Money out.</b> Staff salaries, the players’ revenue share, facility upkeep ({money(r.upkeep_per_level)} a level a year), recruiting travel, and operations:{' '}
        {pct(r.operations)} of what football earns goes to the rest of the athletic department.
      </p>
      <p>Most of it is posted on the 1st of each month (July to June); tickets after each home game; playoff and bowl money when the season ends.</p>
    </Explain>
  )
}

/** The AD's budget, the reserves and what happens in deficit. */
export function BudgetHelp({ f }: { f: FinancesOut }) {
  return (
    <Explain title="How this works: budget and reserves">
      <p>
        <b>The budget</b> is what the athletic director expects the program to spend this season. “Left” is the budget minus this season’s costs so far. Nothing stops you going past it,
        but your job is judged on wins: he expects {f.expected_wins.toFixed(1)} this season.
      </p>
      <p>
        <b>Reserves</b> are everything the program has earned and spent since the career began. Facility upgrades are paid from them, so they need to cover the cost.
      </p>
      <p>
        <b>In deficit:</b> if the reserves are below zero at the end of the season, the university covers {pct(f.rules.deficit_cover)} of the shortfall, so a program never sinks for good.
        But a deficit means no upgrades until it’s paid back.
      </p>
    </Explain>
  )
}

/** The revenue share: the cap, the split, and what it does to retention and recruiting. */
export function ShareHelp({ rules: r }: { rules: FinanceRules }) {
  return (
    <Explain title="How this works: the revenue share">
      <p>
        Schools may pay their players up to the cap, {money(r.cap)} this season. You split it across the roster before the season starts; after that it is fixed for the season. Auto split
        pays players by their worth (position and overall), and keeps any pay you promised.
      </p>
      <p>
        <b>Underpaid players</b> (worth at least {money(r.stars)} but paid under {pct(r.underpaid)} of it) lose up to {r.morale_per_week} morale a week and are likelier to enter the transfer
        portal: up to {pct(r.portal_underpaid)} more likely when they’re paid nothing.
      </p>
      <p>
        <b>Keeping players:</b> a retention offer (on the Portal page, before the window opens) becomes next season’s pay. Money that lifts him toward his worth cuts his chance of leaving by up
        to {pct(r.retention_money)} of the way, and a promised starting role takes {pct(-r.retention_role)} off.
      </p>
      <p>
        <b>Recruiting:</b> high-school recruits don’t see the revenue share. They weigh your NIL collective, and transfers weigh the money you offer them against their worth.
      </p>
    </Explain>
  )
}

/** The NIL collective. */
export function NilHelp({ rules: r }: { rules: FinanceRules }) {
  return (
    <Explain title="How this works: the NIL collective">
      <p>
        Boosters’ money for players’ name, image and likeness. Its size is one of the ten things recruits weigh (against the biggest collective in the country). It pays the NIL part of your
        transfer offers when a player commits.
      </p>
      <p>
        Each season it grows with wins, conference titles, playoff trips and national titles, then drifts {pct(r.nil_regression)} of the way back toward what your prestige and stadium size support.
      </p>
    </Explain>
  )
}

/** What facilities do, what they cost, and when an upgrade is worth it. */
export function FacilityHelp({ rules: r }: { rules: FinanceRules }) {
  return (
    <Explain title="How this works: facilities">
      <p>
        <b>Every facility</b> counts toward your facilities score: the average of all five levels, one of the ten things recruits weigh. For a recruit who ranks facilities first it is about{' '}
        {pct(r.facilities_weight_top)} of his choice; for most it is about {pct(r.facilities_weight)}.
      </p>
      <p>
        <b>The stadium</b> also fills more seats on game days (more ticket money). <b>The training center and weight room</b> together speed every player’s development each offseason. The
        academic center and recruiting lounge count only toward the facilities score.
      </p>
      <p>
        <b>Costs:</b> an upgrade to level n costs the facility’s price × n ÷ 5, paid from reserves at once, and takes months to build. Each level costs {money(r.upkeep_per_level)} a year in
        upkeep.
      </p>
      <p>
        <b>When it’s worth it:</b> when your reserves cover the cost with room to spare (AI programs wait until they have {r.ai_upgrade_reserve}× the cost). The training center and weight room
        pay off every season for every player; the stadium pays back through tickets over several seasons; the cheaper academic center and recruiting lounge are the cheapest way to lift the
        facilities score.
      </p>
    </Explain>
  )
}
