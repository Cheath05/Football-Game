# Seasons and careers (M3): design and contracts

The contract between the season backend and the career pages. `docs/PLAN.md` has the background,
and `docs/ENGINE.md` the engine's contract.
- The season logic (calendar, schedule, standings, polls) is in `backend/src/cfbcoach/season/`.
- The postseason logic (title games, CFP, bowls, FCS playoff) is in `backend/src/cfbcoach/postseason/`. It joins the loop in M5.

## Career

A career is a save slot whose database started as a copy of the base world (`SaveManager.new_career`).
Its state is the `game_meta` row `career` (JSON). The start page already reads `school`, `abbr`, `coach`,
`season`, `record` and `game_date` from it.

```ts
interface CareerMeta {
  mode: 'classic' | 'coach'
  team: string              // team key: "ohio-state"
  school: string; abbr: string
  coach: string             // "Pat Smith"
  season: number            // 2026
  game_date: string         // ISO date: the career's today
  phase: 'preseason' | 'regular' | 'postseason' | 'offseason'
  week: number | null       // the next week to be played (0-based like the calendar); null outside the season
  record: string            // the user's team: "7-2 (4-2)"
  seed: number              // drawn when the career starts (API layer); every stream derives from it
  settings: { cfp_format: 'auto' | '12' | '24' }
}
```

**New career** (`POST /api/career/new`):
1. Copy the base world into the slot.
2. Write the career meta, starting on July 1 of the first season.
3. Generate and store the season's schedule.
4. Give every team its playbooks (`team_scheme`).
5. Store the AP and Coaches preseason polls.
6. Save.
- *Classic* picks any FBS team.
- *Coach career* picks one of a few low-prestige openings (`GET /api/career/openings`); M9 adds offers and the hot seat.

## Advancing

`POST /api/career/advance {to}` plays forward and autosaves. Weekly is the unit.
- `"week"`: the next week's games, all of them.
- `"user_game"`: up to and including the user's next game.
- `"regular_season_end"`: through the last regular-season week. M5 continues into the postseason.
- Preseason: the first advance moves the date to the first game week.

For each week:
1. **Play every game** on the engine. A game between two FCS teams uses the score model.
   - Rosters are loaded once a week for every team with `engine.load_teams`, leaving out injured players.
   - Game key: `f"{season}-W{week:02d}-{away}@{home}"` (`vs` when neutral). Seed: the career seed.
2. **Store the results:** the `game` row, `team_game_stat`, and `player_game_stat` (real players only: ids > 0).
   Injuries go to `player_state`. The full report (`game_report`) is kept for the user's games.
3. **Every injury clock** drops by a week.
4. **Polls:** AP and Coaches every week, plus the committee rankings from the calendar's first CFP ranking week.
5. **News:**
   - the user's result;
   - the user's ranking moves;
   - top-10 upsets;
   - the user's injuries.

**Time budget:** a whole regular season in ≤15 s on the Mac (`cfbcoach sim-season`).

## Save schema v3 (new tables)

| Table | Holds |
|---|---|
| `game` | id, `key` (unique, the content key), season, week, date, kind (`regular`, later `title`/`bowl`/`cfp`/`fcs_playoff`), name (rivalry or bowl), home_id, away_id, neutral, conference_game, site, status (`scheduled`/`final`), home_score, away_score, overtimes, periods (JSON: `{"home": [...], "away": [...]}`) |
| `team_game_stat` | game_id, team_id, stats (JSON, ENGINE.md's TeamStats) |
| `player_game_stat` | game_id, player_id, team_id, then a column per stat: passing, rushing, receiving, defense, kicking, punting, returns |
| `game_report` | game_id, report (zlib-compressed JSON, ENGINE.md's GameReport). The user's games only |
| `poll` | season, week, poll (`ap`, `coaches`, `cfp`), rank, team_id, points, first_place |
| `team_scheme` | team_id, offense, defense, plan (JSON game plan) |
| `player_state` | player_id, injury, injury_weeks (M6 adds morale and the rest) |
| `news` | id, date, season, kind, team_id, headline, body |

Standings and records are computed from `game` rows when asked; they're cheap. M5 adds `team_season` at rollover.

## API (all under `/api`; every route needs a loaded career, else 409 like `/api/career`, except `/career/new` and `/career/openings`, which read the base world)

```ts
// POST /career/new      {slot: 1|2|3, mode, team: string | null, coach: string, opening?: string} -> CareerOut
// GET  /career/openings -> {openings: TeamBrief[]}        (coach mode: about five low-prestige FBS jobs)
// POST /career/advance  {to: 'week' | 'user_game' | 'regular_season_end'} -> AdvanceOut
// GET  /dashboard       -> DashboardOut
// GET  /schedule?team=&season=   (defaults: the user's team, this season) -> ScheduleOut
// GET  /scoreboard?season=&week= (defaults: the latest played week)       -> ScoreboardOut
// GET  /standings?season=&conference=  (default: every FBS conference)    -> StandingsOut
// GET  /rankings?season=&week=&poll=ap|coaches|cfp  (default: the latest AP) -> RankingsOut
// GET  /games/{id}      -> GameReport (ENGINE.md). The stored one for the user's games; otherwise rebuilt
//                          from game, team_game_stat and player_game_stat, with empty plays, drives and scoring
// GET  /settings, PUT /settings  {cfp_format}

interface TeamBrief { key: string; school: string; abbr: string; nickname: string
                      color_primary: string; color_secondary: string; level: 'FBS' | 'FCS'
                      conference: string; overall: number | null; prestige: number }
interface RankedTeam extends TeamBrief { rank: number | null; record: string }   // AP rank; record "7-2"

interface AdvanceOut { date: string; phase: string; week: number | null
                       weeks_played: number[]
                       user_games: GameLine[]           // the user's results in this advance
                       headlines: string[] }            // what happened, newest last

interface GameLine { game_id: number; season: number; week: number; date: string; kind: string
                     name: string | null; neutral: boolean; conference_game: boolean; status: 'scheduled' | 'final'
                     home: RankedTeam & { score: number | null }
                     away: RankedTeam & { score: number | null }
                     overtimes: number }

interface DashboardOut {
  career: CareerMeta
  team: RankedTeam & { conference_record: string; ranks: { ap: number | null; coaches: number | null; cfp: number | null } }
  next_game: GameLine | null; last_game: GameLine | null
  top25: RankedTeam[]            // the latest AP poll, all 25
  standings: StandingsTable      // the user's conference
  news: { date: string; kind: string; headline: string; body: string }[]   // newest first, 10
}

interface ScheduleOut { team: RankedTeam; season: number; games: GameLine[] }  // bye weeks have no line

interface ScoreboardOut { season: number; week: number
                          weeks: { week: number; label: string; date: string; played: boolean }[]
                          games: GameLine[] }                // FBS games first, top-25 matchups first

interface StandingsRow { team: RankedTeam; conf_w: number; conf_l: number; w: number; l: number
                         pf: number; pa: number; streak: string }
interface StandingsTable { conference: string; name: string; rows: StandingsRow[] }
interface StandingsOut { season: number; tables: StandingsTable[] }

interface RankingsOut { season: number; week: number; poll: 'ap' | 'coaches' | 'cfp'
                        weeks: number[]                      // weeks this poll has, for a picker
                        rows: { rank: number; team: RankedTeam; points: number | null
                                first_place: number | null; previous: number | null }[]
                        others: { team: TeamBrief; points: number }[] }   // others receiving votes
```

## Pages (M3)

- **Start page:** "New career" on an empty slot: the mode, then the school, then the coach's name, then Start.
- **Home:** the dashboard and a big Continue button with "sim to" options (on the phone too).
- **Roster:** the user's team page.
- **Schedule:** the user's season; any game opens `/games/$id`.
- **Scoreboard:** pick a week.
- **Standings:** pick a conference.
- **Rankings:** AP, Coaches and CFP, with a week picker.
- **Game:** `/games/$id`, the exhibition's report view.
- **Settings:** the CFP format.

## M5: the postseason, history and the rollover

The pure logic is in `backend/src/cfbcoach/postseason/`; the career runs it from `career/postseason.py`
(the steps), `career/loop.py` (the calendar), `career/rollover.py` and `career/history.py` (the reads).

### The season, event by event

`POST /api/career/advance` now walks the whole season in date order. Its events:
- **Game days:** every scheduled game on a date, of any `kind`.
- **FCS selection:** the day after the FCS's last week (Sun Nov 22, 2026). It sets the 24-team FCS field and bracket, and the Celebration Bowl.
- **Title games:** created the day after the regular season's last week, from the final standings.
  They are played on their date (Fri/Sat Dec 4–5, 2026). From 2027 only the Group of Six play them;
  a service academy in the American's game plays the day before Army–Navy.
- **Selection day** (Sun Dec 6, 2026; Sun Nov 28, 2027): the committee's final ranking, the CFP field and bracket, and the 36 bowls.
- **Bowls, CFP rounds and the FCS playoff** on their dates. A CFP or FCS game is created once both of its teams are known.
- **The season's end**, after the CFP final: the final AP and Coaches polls, the champions and every team's season.
  The phase becomes `offseason`.

Notes:
- **Phases:** `preseason` → `regular` (until the last regular-season week's games) → `postseason`
  (title games, Army–Navy, bowls, playoffs) → `offseason`.
- **`week`:** the next event's calendar week, or null in the offseason.
- **CFP format:** follows `settings.cfp_format`. `"auto"` uses the season's own (12 teams in 2026, 24 from 2027).
  `"12"` or `"24"` uses that format, with its title games.

```ts
// POST /career/advance {to}
type AdvanceTo =
  | 'week'                // the next calendar week's game days (Sunday to Saturday), and the steps before them
  | 'next_event'          // up to and including the next game day
  | 'user_game'           // up to and including the user's next game (regular or postseason)
  | 'regular_season_end'  // through the regular season's last week (Army–Navy and title games come after)
  | 'postseason_end'      // through the CFP final (the season's end)
  | 'season_end'          // the same
  | 'next_season'         // to the season's end if need be, then the rollover: the next preseason
```

### Games

Postseason games are `game` rows with kind `title`, `cfp`, `bowl` or `fcs_playoff`, with `name`
(for example "SEC Championship", "Rose Bowl Game", "CFP First Round") and `site`.

| Kind | Key |
|---|---|
| Title game | `2026-title-sec` |
| CFP | `2026-cfp-quarterfinals-2` (round, then place from the top) |
| Bowl | `2026-bowl-<bowl>` |
| FCS playoff | `2026-fcs-first-round-3` |
| Celebration Bowl | `2026-celebration-bowl` |

- The better seed hosts campus rounds.
- Bowls, CFP bowl rounds and finals are `neutral`; the home team is nominal.
- `week` is the game's calendar week (for example 14 for title games, 21 for a January bowl).
- The scoreboard's week labels: `Week 5`; `Championships`; `Bowls, Dec 19`; `CFP Final`.

Poll weeks follow the AP: poll week *N* comes out before week *N*'s games. Preseason is week 0, and
after the CFP final comes the final poll. `RankingsOut.week_labels` maps each week to "Preseason",
"Week 5" or "Final". The committee ranks from week 10 until selection day; its selection-day ranking is the final one.

### Save schema v4 (new tables)

| Table | Holds |
|---|---|
| `team_season` | season, team_id, wins, losses, conf_wins, conf_losses, ap_rank (final AP), cfp_rank (selection day), conference_champion, bowl (name), bowl_result (W/L), cfp_seed, cfp_result ("champion" or the round it went out in) |
| `champion` | season, kind (`national`, `fcs` or a conference key), team_id |
| `player_season_stat` | season, player_id, team_id, games, then a JSON column per stat group (the season's totals) |

`game_meta` row `postseason-<season>`: the steps done, and what each bracket was drawn from. It is kept so past seasons' brackets can be drawn again.

### The rollover (`advance {to: 'next_season'}`)

1. **Season totals:** players' totals go to `player_season_stat`. The season's `player_game_stat` is
   dropped, and so is its `team_game_stat`, except for the user's games. `game` rows, reports and
   `team_season` stay.
2. **5-in-5:** players past their last season leave (`status = 'departed'`, no team).
3. **Progression:** returning players grow by year and development trait, up to their potential (`data/config/development.yaml`).
4. **Freshmen:** each FBS team gets a placeholder freshman class (16–30 players). It refills the
   roster to at least 85, never past 105, and positions below their floor come first. M7 brings recruiting.
5. **Injuries and prestige:** injuries clear; prestige drifts with the season (wins, titles, the playoff).
6. **The new season:** its membership, schedule and preseason polls. The meta moves to July 1, phase `preseason`.

### API

```ts
// GET /postseason?season=   (default: this season) -> PostseasonOut
interface PostseasonOut {
  season: number
  title_games: GameLine[]
  cfp: CfpOut | null              // from selection day
  bowls: GameLine[]               // by date; the Celebration Bowl is apart
  fcs: FcsOut | null              // from the FCS selection
  celebration_bowl: GameLine | null
  champions: { national: TeamBrief | null; fcs: TeamBrief | null
               conferences: { conference: string; name: string; team: TeamBrief }[] }  // at the season's end
}
interface BracketTeam extends TeamBrief { seed: number | null }
interface BracketGame {
  key: string                     // "quarterfinals-2"
  round: string; date: string
  name: string                    // the round's name, or the bowl's ("Vrbo Fiesta Bowl")
  site: string | null             // a bowl or neutral venue; null on campus (the better seed hosts)
  teams: (BracketTeam | null)[]   // two: the better slot first; null while unknown
  winner: string | null           // the winner's key
  game: GameLine | null           // once both teams are known
}
interface BracketRound { key: string; name: string; games: BracketGame[] }
interface CfpOut {
  format: string                  // "twelve-team" | "twenty-four-team"
  teams: number
  field: { seed: number; team: RankedTeam; bid: string; bye: boolean; rank: number | null }[]
  rounds: BracketRound[]; champion: string | null
}
interface FcsOut {
  field: { slot: number; seed: number | null; team: TeamBrief; bid: 'automatic' | 'at-large' }[]
  rounds: BracketRound[]; champion: string | null
}

// GET /history -> HistoryOut
interface TeamSeason {
  season: number; conference: string | null   // its short name that season
  w: number; l: number; conf_w: number; conf_l: number
  ap_rank: number | null; cfp_rank: number | null; conference_champion: boolean
  bowl: string | null; bowl_result: 'W' | 'L' | null
  cfp_seed: number | null; cfp_result: string | null   // "champion" or the round it went out in
}
interface HistoryOut {
  champions: { season: number; national: TeamBrief | null; fcs: TeamBrief | null }[]  // newest first
  team: TeamBrief                 // the user's
  seasons: TeamSeason[]           // the user's finished seasons, newest first
}

// GET /teams/{key}/seasons -> { team: RankedTeam; seasons: TeamSeason[] }   (finished seasons, newest first)
```

Other additions:
- `RankingsOut.week_labels`.
- `StandingsRow.division`.
- `GET /api/conferences` team summaries now carry `prestige`.

## M6: management (staff, depth chart, scheme, practice, morale)

Settings live in `data/config/management.yaml` (staff, practice, morale, depth slots, scheme fit).
Development balance lives in `data/config/development.yaml` (`balance`). Code: `career/staff.py`,
`career/depth.py`, `career/scheme.py`, `career/fit.py`, `career/practice.py`.

### Save schema v5

| Table | Holds |
|---|---|
| `depth_chart` | team_id, position (an engine position, or `KR`/`PR`), players (JSON ids, best first) |
| `staff` | id, key, first_name, last_name, team_id (null: a free agent), role, is_user, play_calling, development, recruiting, discipline (0-100), offense, defense (favourite playbooks), age, salary (US cents a year), contract_years, status (`active`/`retired`) |
| `staff_history` | staff_id, season, team_id, role, event (`coached`, `hired`, `fired`, `poached`, `replaced`, `left`, `retired`), note |
| `team_state` | team_id, staff_budget (cents, for the assistants), chemistry (0-100), practice (the user's focus) |
| `player_state` (new columns) | season_ending, morale (0-100, default 70), dev_points |

A v4 career gets its staffs and depth chart the first time it advances or opens a management page.

### How it plays

- **Development balance:** after progression and the freshmen, each position's league-wide starters
  move back to last season's level (at most `max_shift` overall points a year), so scoring stays
  flat across seasons. On `sim-season --seasons 3 --seed 1` FBS points per team-game were 26.8,
  26.6 and 26.7.
- **Staff:** at career start every FBS team gets 14 coaches. Ratings scale with prestige, and each
  role's own skill is higher. The user is head coach. A pool of 160 free agents is also created.
  OC, DC and STC play-calling feed the engine's `oc`/`dc`/`st` (an empty job plays at 45). Position
  coaches (and the strength coach, for everyone) scale offseason growth.
- **The carousel** (rollover, after progression): coaches age, and contracts run down. Old coaches
  retire. AI head coaches below a .420 season may be fired. Good assistants get poached by bigger
  programs. Open head jobs go to top coordinators, then to free agents. AI openings are filled from
  the pool, which is then topped back up. AI teams whose HC, OC or DC changed choose playbooks again.
  The user's team is never filled for him; departures and openings are in the news.
- **AI schemes:** the roster's fit for each playbook, plus 0.6 for the coordinator's favourite.
- **Depth chart:** the user's chart is filled the engine's way at the start and at each rollover.
  AI teams have none (the engine orders them). `load_teams` plays stored charts and fills any gaps.
  Injured players never reach the engine. In the view, they sit below the healthy players.
- **Practice** (before each of the user's games): the focus adds play-calling points for that game,
  gives development points to players in their first two years (12 points = +1 overall, never
  past potential), and changes the risk of a practice injury and how long injuries last.
- **Morale** (after every game, every FBS player): win +2, loss -2.5, starting +1, benched while
  among his position's best -3, head-coach discipline, and a drift back to 70.
  **Chemistry:** the share of last season's starters who returned.
- **Season-ending:** an injury with more weeks than the team has games left on its schedule.

### API

```ts
// GET /depth-chart -> DepthChartOut;  PUT /depth-chart {chart: {[position]: number[]}} -> DepthChartOut
//   (only the positions sent change; 422 for an unknown position, a player not on the team, a
//   player twice at a position, or more than the chart holds);  POST /depth-chart/auto -> reset
interface DepthPlayer {
  id: number; first_name: string; last_name: string; position: string; jersey: number | null
  overall: number
  depth: number                // where the user listed him, 1 = first
  slot: string | null          // the starting slot he plays ("X", "MIKE", "LT"); null: backup or hurt
  out_of_position: boolean
  injury: string | null; injury_weeks: number; season_ending: boolean
}
interface DepthChartOut {
  stored: boolean
  positions: { position: string; slots: string[]; size: number
               players: DepthPlayer[] }[]   // as they will play: healthy in order, then the injured
  flags: { position: string; player: number; plays: string }[]   // PUT only: out of position
}
// Slots: QB1; RB1 RB2; FB; X Z SLOT Y; TE1 TE2; LT RT; LG RG; C; EDGE L, EDGE R; DT1 DT2;
// MIKE WILL SAM; CB1 CB2 NB; FS SS; K; P; LS; KR; PR.

// GET /scheme -> SchemeOut;  PUT /scheme {offense?, defense?, plan?: Partial<GamePlan>} -> SchemeOut
//   (only the sliders sent change; null resets one to the playbook's default; 422 for unknowns)
interface GamePlan { run_pass, tempo, deep_shots, blitz_rate, shell, man_zone, press,
                     fourth_down, two_point: number | null }   // 0-100
interface SchemeOut {
  offense: string; defense: string; plan: GamePlan
  fit: { offense: Record<string, number>; defense: Record<string, number> }  // roster fit, z-score
  coordinators: { offense: { name: string; prefers: string | null } | null; defense: ... }
  catalog: { offense: Playbook[]; defense: Playbook[] }   // {key, name, summary}
}

// GET /staff -> StaffOut;  GET /staff/candidates?role=OC -> {role, candidates: Coach[]} (best first)
// GET /staff/{id} -> {coach: Coach, history: {season, team, role, event, note}[]}
// POST /staff/hire {staff_id} -> StaffOut (422: job not open, not a free agent, over budget)
// POST /staff/fire {staff_id} -> StaffOut (the coach joins the free agents)
interface Coach {
  id: number; first_name: string; last_name: string
  role: string                 // HC OC DC STC QB RB WR TE OL DL LB DB RC SC
  role_name: string; is_user: boolean; team: string | null
  play_calling: number; development: number; recruiting: number; discipline: number
  skill: string                // which rating the role is about
  offense: string | null; defense: string | null   // favourite playbooks
  age: number; salary: number  // US cents a year
  contract_years: number
}
interface StaffOut { budget: number; payroll: number; room: number
                     coaches: { role: string; role_name: string; coach: Coach | null }[] }

// GET /practice -> PracticeOut;  PUT /practice {focus} -> PracticeOut
interface PracticeOut {
  focus: string   // balanced | offense | defense | special_teams | development | conditioning | game_prep
  options: { key: string; name: string; oc: number; dc: number; st: number
             development: number; injury: number; recovery: number }[]
}
```

Roster and player views (`GET /teams/{key}`, `GET /players/{id}`) now carry `morale`, `injury`,
`injury_weeks` and `season_ending`. They also carry `scheme_fit`: a number 0-100 on the roster,
and `{playbook, fit, best, best_fit}` on the player. In the base world these are null.
`career/fit.py`'s `scheme_fit(position, overall, ratings, playbook)` works from ratings alone,
so recruits can use it. News kind `staff` covers hires, firings, poaching, retirements and openings.

## M8: the transfer portal and money

Settings: `data/config/money.yaml` (sources cited there). Code:
- `career/portal.py`: the portal.
- `money/pay.py`: worth, the cap, and the revenue-share split.
- `money/finance.py`: finance rows, the ledger, the NIL collective and facilities.
- `api/money.py`: the routes.

Recruiting (M7) reads `money.facility_level(conn, team, kind)` and `money.nil_available(conn, team, season)`.
All money is in US cents.

### Save schema v6

| Table | Holds |
|---|---|
| `finance` | season, team_id, budget (the AD's), expected_wins, goal, nil_collective, nil_spent |
| `ledger` | id, season, team_id, date, kind, amount (+ in, - out), note |
| `facility` | team_id, kind (`stadium`, `training`, `academic`, `recruiting`, `weight_room`), level 1-10, upgrading_to, ready |
| `player_pay` | season, player_id, team_id, revenue_share, nil, role (promised: `starter`/`rotation`), source (`auto`, `user`, `retention`, `portal`) |
| `portal_entry` | season (just played), player_id, from_team_id, reason, entered, decides, status (`open`, `committed`, `signed`, `unsigned`), to_team_id, committed |
| `portal_offer` | season, player_id, team_id, kind (`transfer`/`retention`), revenue_share (next season's), nil, role, date, status (`open`, `accepted`, `declined`) |

A v5 career gets its money set up the first time it advances, or the first time a money route is called.

### The season's money and offseason, event by event

- **Preseason (July 1):**
  - every FBS program has a finance row: the AD's budget, expected wins and goal, all by prestige, and the NIL collective;
  - every program has a revenue-share split for the season. It is automatic: a share of the cap that grows with prestige, split by players' worth, with promised pay kept. The user can change his split (`PUT /revenue-share`) until the season starts.
- **The 1st of each month (Jul-Jun):**
  - money in: TV (by tier), donors (by prestige and last season's record), and G6 institutional support;
  - money out: staff salaries, revenue share, facility upkeep, recruiting travel, and operations (a share of what football earns);
  - facility upgrades that are due are finished.
  The months the season never reaches (Feb-Jun) are posted at the rollover.
- **Home games:** tickets (seats × fill × price; fill rises with prestige, the season's record and the stadium) and their operations share.
- **The day after selection day:** the coaching carousel (moved here from the rollover in M8, so coaches leave before the portal).
- **Before the window:** `GET /portal/at-risk` shows the user's players likely to leave, and `POST /portal/retain` makes retention offers.
- **The window opens (Jan 4, 2027; the calendar's `portal`):**
  - players with eligibility left enter by chance, which comes from morale, playing time against their rating, a head coach who left, being a 4th-year-plus, and being underpaid, less any retention. About 10-15% enter;
  - AI programs bid on entrants who'd be in their top 3 at the position. Bids are bounded by next season's revenue-share room (by prestige) and the NIL collective.
- **Rounds** (weekly, 5 of them; those after the season's end run in the offseason): AI programs bid again, and players whose day has come choose. Each offer is scored on money against worth, the role, prestige, distance from home, scheme fit, and a draw. NIL is paid from the collective when the player commits. At the last round, players with no offer are unsigned.
- **Season end:** playoff ($4M a game) and bowl payouts.
- **The rollover:**
  - transfers join their new teams (5-in-5 carries over) with their promised pay;
  - unsigned players leave (`departed`);
  - kept retention promises become next season's pay;
  - development is helped by the training center and weight room;
  - the NIL collective grows with wins, titles and the playoff, then regresses toward its prestige level;
  - AI programs upgrade their weakest facility when their reserves allow.

The user's roster can't go over 105: an offer that would make it too big is refused, and at decision time a full roster loses the player.
Underpaid stars (below 80% of worth) lose morale weekly and are likelier to enter.

### API

```ts
// GET /portal?position=&status=&min_overall=  -> PortalOut   (best first, at most 200)
interface PortalWindow { season: number; opens: string; closes: string
  state: 'before' | 'open' | 'deciding' | 'closed'; entrants: number; undecided: number
  rounds: string[] }                       // dates: AI bids and players decide
interface Entrant {
  id: number; first_name: string; last_name: string; position: string; overall: number
  seasons_left: number; home_state: string | null
  from: string; to: string | null           // team keys
  reason: string                            // what weighed most: playing time, coaching change, graduate, pay, morale
  status: 'open' | 'committed' | 'signed' | 'unsigned'
  decides: string; offers: number; worth: number
  my_offer: { revenue_share: number; nil: number; role: string | null; status: string } | null
}
interface PortalOut { window: PortalWindow; entrants: Entrant[] }

// GET /portal/at-risk -> { window: PortalWindow, players: AtRiskPlayer[] }   (most likely first)
interface AtRiskPlayer { id; first_name; last_name; position; overall: number
  chance: number; reason: string; worth: number; revenue_share: number
  retention: { revenue_share: number; nil: number; role: string | null } | null }

// POST /portal/retain  {player_id, revenue_share, nil, role?}  (before the window) -> OffersOut
// POST /portal/offers  {player_id, revenue_share, nil, role?}  (undecided entrants) -> OffersOut
// DELETE /portal/offers/{player_id} -> OffersOut;   GET /portal/offers -> OffersOut
//   422: over next season's cap, more NIL than the collective has, roster at 105, wrong time
interface OffersOut {
  offers: { player_id; first_name; last_name; position; overall; kind: 'transfer' | 'retention'
            revenue_share; nil; role; date; status }[]
  next_season_cap: number; nil_available: number
}

// GET /revenue-share -> RevenueShareOut;  PUT /revenue-share {amounts: {[player_id]: cents}}
// POST /revenue-share/auto   (PUT and auto: preseason only, else 422; over the cap: 422)
interface RevenueShareOut { season; cap; total; room: number; editable: boolean
  players: { id; first_name; last_name; position; overall; worth; revenue_share; nil: number
             role: string | null; source: string | null; underpaid: boolean }[] }

// GET /finances?season= -> FinancesOut;  GET /finances/ledger?season= -> {season, entries, total}
// POST /finances/facilities/{kind}/upgrade -> FinancesOut   (422: upgrading, at 10, or too dear)
interface FinancesOut {
  season: number; budget: number; expected_wins: number; goal: string
  nil_collective: number; nil_spent: number
  revenue: number; costs: number; net: number; budget_left: number   // the season's
  reserves: number                          // every ledger entry so far
  by_kind: { kind: string; amount: number }[]
  facilities: { kind; name: string; level: number; upgrading_to: number | null
                ready: string | null; upgrade_cost: number | null; months: number }[]
}
// Ledger kinds. In: opening, tickets, tv, donors, support, cfp, bowl.
// Out: staff, revenue_share, facilities, recruiting, operations, upgrade.
```

News kind `portal`: the window's opening, the user's players entering, and commitments to or from the user's team.
