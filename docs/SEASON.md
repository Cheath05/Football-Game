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

A user who coaches in the NFL (`meta.league` "nfl") has a loop of his own over the same events,
`career/pro_loop.py`: docs/NFL.md, "N4a". `run_college_event` is shared, so college football plays
the same whoever he coaches.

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
Every table runs best first (`season/standings.py`): conference winning percentage, then the conference's
tiebreakers (head-to-head, common opponents, the highest-placed common opponent), then the overall record,
opponents' record, the power rating and a seeded draw. Before a conference's first conference game, its table
goes by the overall record (`StandingsTable.ordered_by`; the pages mark that column).

## API (all under `/api`; every route needs a loaded career, else 409 like `/api/career`, except `/career/new` and `/career/openings`, which read the base world)

```ts
// POST /career/new      {slot: 1|2|3, mode, team: string | null, coach: string, opening?: string} -> CareerOut
// GET  /career/openings -> {openings: TeamBrief[]}        (coach mode: about five low-prestige FBS jobs)
// POST /career/advance  {to: 'week' | 'user_game' | 'regular_season_end'} -> AdvanceOut
// GET  /dashboard       -> DashboardOut
// GET  /schedule?team=&season=   (defaults: the user's team, this season) -> ScheduleOut
// GET  /scoreboard?season=&week= (defaults: the latest week with a result) -> ScoreboardOut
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
                       headlines: string[]              // what happened, newest last
                       game_day: GameLine | null        // stopped on the user's game day: his game (below)
                       season_over: number | null }     // a season that ended on the way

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
  game_day: boolean              // Continue stopped on the user's game day: next_game is still to play
}

interface ScheduleOut { team: RankedTeam; season: number; games: GameLine[] }  // bye weeks have no line

interface ScoreboardOut { season: number; week: number
                          weeks: { week: number; label: string; date: string; played: boolean }[]
                          games: GameLine[] }                // FBS games first, top-25 matchups first

interface StandingsRow { team: RankedTeam; conf_w: number; conf_l: number; w: number; l: number
                         pf: number; pa: number; streak: string }
interface StandingsTable { conference: string; name: string
                          ordered_by: 'conference' | 'overall'   // overall until its first conference game
                          rows: StandingsRow[] }                 // best first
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

**Game day (Continue stops before the user's game).** `week` stops on the day of the user's next game
before any game that day is played (title games, bowls and CFP games too), with `AdvanceOut.game_day`
set to his game and `DashboardOut.game_day` true: Home shows the game-day card (the opponent, Watch, Sim
and the play-call settings). From there:
- **Watch** (`POST /api/live`) or **Sim** (`advance {to: 'user_game'}`) plays his game alone. Its new
  injuries are stored a week longer while the week's injury clocks are still to drop (as a watched game's
  are); the day's polls, ticket money and brackets wait for the rest of the day.
- **Continue** (`week`) then plays the rest of the day (his game too, simmed, if he hasn't played it) and
  goes on to his next game day. A week without a game of his (a bye, or a postseason he's out of) is played
  through to its end, as before.
- The "Sim to" targets (`regular_season_end`, `postseason_end`, `season_end`, `next_season`) play
  everything, his games included, without stopping.
- The loop keeps the stop in the season's postseason state (`extra.game_day`; `extra.user_played` for a day
  whose user game was played on its own).

`AdvanceOut.season_over` is the season that ended during the advance (the season-summary pop-up):

```ts
// GET /season-summary?season=  (default: this season) -> SeasonSummaryOut
interface SeasonSummaryOut {
  season: number; over: boolean; team: RankedTeam
  lines: string[]          // the user's season in two or three lines: record and place, postseason results
  conference: { name: string; summary: string; champion: TeamBrief | null; place: number | null
                top: StandingsRow[]; news: { date: string; kind: string; headline: string }[] }  // top 3, 5 stories
  national: { summary: string; champion: TeamBrief | null; cfp: { seed: number; team: RankedTeam }[] | null
              final: GameLine | null; top10: RankedTeam[] }          // the final AP top 10
  champions: { summary: string; teams: { conference: string; team: TeamBrief }[] }   // FBS conferences
}
```
- **CFP format:** follows `settings.cfp_format`. `"auto"` uses the season's own (12 teams in 2026, 24 from 2027).
  `"12"` or `"24"` uses that format, with its title games.

```ts
// POST /career/advance {to}
type AdvanceTo =
  | 'week'                // Continue: to the next stop (below)
  | 'next_event'          // up to and including the next game day (stopping before it if it's the user's)
  | 'user_game'           // Sim: to the user's next game (regular or postseason), and that game alone played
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

## M7: recruiting

Settings: `data/config/recruiting/recruiting.yaml` (sources cited there) and `states.yaml` (where prospects
come from). Code: `recruiting/` (`prospects`, `interest`, `programs`, `cycle`, `actions`, `assistant`,
`enroll`, `queries`, `hooks`, `cfbd`, `checks`); routes in `api/recruiting.py`.

### The cycle

- **The class:** during season S the class of S+1 is recruited: about 3,000 prospects.
  - 35 five-stars, 350 four-stars, 1,400 three-stars, 900 two-stars and the rest unrated, by national rank.
  - Each has a 247-style composite rating, position, state and national ranks, hometown and state
    (weighted by talent production), size, and what matters to him (3-4 of the ten factors).
  - Hidden: his true overall as a freshman, potential, development trait and every rating (PlayerMaker).
    The services' grade is talent plus room to grow, with error, so some five-stars bust.
  - With `CFBD_API_KEY`, `python -m cfbcoach.recruiting.cfbd --year 2027` caches the real class in
    `data/raw/cfbd/` (never committed). A class made later puts the real prospects first.
- **Interest:** each prospect scores a program on ten factors (0-1): prestige against what his rank
  expects, proximity (miles, or his region), the pipeline in his state, playing time at his position,
  the head and position coaches, winning, conference, facilities, NIL (M8's facilities and collective)
  and scheme fit. His **appeal** is their average weighted by what matters to him. **Interest** (0-100)
  grows with effort times appeal and the staff's recruiting skill, and fades without effort.
- **Each week** (Sundays from July 1 until signing day, run by the career loop before each day it plays):
  0. With the assistant on, its week on the user's board (`assistant.run_week`): lost causes off the board
     (committed elsewhere; or on it 4+ weeks, third or worse and 15+ interest behind the leader), the board
     topped up to 35 from its suggestions, offers to the best chances at the positions still needed (1.5 a
     place; pulled, and off the board, where the class is full), official visits at the remaining home
     games against the weakest opponents, unofficial visits for the next best chances, and the week's
     hours planned like "Contact top targets". It spends the user's own hours, as he would.
  1. The user's visits that are due: official visits once their home game is played (a big win sways most),
     then unofficial ones.
  2. AI programs manage their boards. Each recruits toward a class sized to its roster, by position, from
     the national ranks its prestige can reach. It offers its best targets, pulls offers where it's full,
     and hosts its keenest targets at home games.
  3. Effort: the user's contact plan (his own or the assistant's), or the AI's prestige-weighted hours.
  4. Decisions: a ready prospect commits to his best offer if it is good enough and clearly ahead
     (readier still, to his best). A commitment can flip to a much better offer, or decommit when it sours.
  - A class is capped at 28 and never takes a roster past 105.
- **Signing:**
  - The early period's last day (Dec 4, 2026) signs 90% of commitments.
  - National Signing Day (Feb 3, 2027) signs the rest. Open prospects take their best offer, and AI
    programs short of 15 sign the best left. The rest are `gone`.
  - Signing Day comes after the season's end, so its steps run at the rollover.
- **Rollover:** the signees become players (`source = 'recruit'`, enrolled that season). Walk-ons fill
  any floor or roster-minimum shortfall, and the next class is made.
  - The enrolled class is then slimmed to keep a long career's save small: prospects who never signed
    are deleted, and signees keep their name, position, size, home state, stars, composite, ranks,
    program, player and hidden overall/potential/trait (their ratings, hometown, what mattered, grade,
    pace and readiness are cleared). The next rollover's prune drops the class's interest, offers,
    visits and events. Old classes still show on the class and rankings routes (`class_year=`).
- **News** (kind `recruiting`): the user's commitments, flips, decommitments and signing-day counts,
  plus every five-star's commitment.

### Save tables

Defined in `recruiting/tables.py` on the shared metadata (the migration step is still to be sequenced).
Until then, `ensure_tables` creates them in older saves.

| Table | Holds |
|---|---|
| `recruit` | key (`hs-2027-0042`), class_year, name, position, size, home_town, home_state, stars, rating, national/position/state rank; hidden overall, potential, dev_trait, ratings (JSON), grade; matters (JSON), pace, readiness, status (`open`, `committed`, `signed`, `enrolled`, `gone`), team_id, committed_on, signed_on, source (`generated`/`cfbd`), player_id |
| `recruit_interest` | recruit_id, team_id, interest, on_board, added_on, last_points, view (the program's read of him); the user's knowledge (scouting), calls, texts, coach_visit, coach_visits |
| `recruit_offer` | recruit_id, team_id, made_on, status (`open`, `pulled`, `accepted`, `declined`), nil (cents, M8) |
| `recruit_visit` | recruit_id, team_id, kind (`official`/`unofficial`), game_id, date, status (`scheduled`, `done`, `cancelled`), boost |
| `recruit_event` | recruit_id, team_id, date, kind (`commit`, `flip`, `decommit`, `sign`), note |

The `game_meta` row `recruiting` holds class_year, last_step, early_done, signing_done, auto (the assistant)
and scouting_left.

### API (all under `/api/recruiting`; 422 with the reason when an action breaks a rule)

```ts
interface ProspectBrief {
  id: number; key: string; name: string; position: string
  stars: number                  // 0: unrated
  rating: number | null          // 247-style composite
  national_rank: number; position_rank: number; state_rank: number
  home_town: string; home_state: string; height_in: number; weight_lb: number
  status: 'open' | 'committed' | 'signed' | 'enrolled' | 'gone'
  team: TeamBrief | null         // committed or signed to
  matters: string[]              // what matters most to him, in order
}
interface Scouted {
  knowledge: number              // 0-1
  overall: [number, number]      // a range
  potential: [number, number]
  dev_trait: string | null       // once well scouted
}
interface Plan { calls: number; texts: number; coach_visit: boolean }

// GET  ''                    -> RecruitingOut
// GET  /board                -> BoardOut
// GET  /prospects?position=&stars=&state=&min_interest=&status=&sort=rank|interest&limit=&offset=
//                            -> { class_year; total; rows: (ProspectBrief & { interest: number | null
//                                 on_board: boolean; offered: boolean; scouted: Scouted })[] }
// GET  /prospects/{id}       -> ProspectOut
// GET  /class?team=&class_year=   -> ClassOut   (default: the user's team, this class)
// GET  /rankings?class_year=      -> { class_year; rows: { rank; team: TeamBrief; commits; signed
//                                     five; four; three; average: number | null; points }[] }
// GET  /assistant            -> AssistantOut
// PUT  /assistant {auto}     -> AssistantOut   (on: it runs the user's board each week)
// POST /board {recruit_id, on?}                      -> BoardOut
// POST /plan {recruit_id, calls, texts, coach_visit} -> BoardOut   (within the week's hours)
// POST /offers {recruit_id}                          -> ProspectOut
// DELETE /offers/{recruit_id}                        -> ProspectOut
// POST /visits {recruit_id, kind: 'official' | 'unofficial', game_id?}   -> ProspectOut
// POST /scout {recruit_id}                           -> { knowledge }
// POST /plan/top                                     -> BoardOut
//   "Contact top targets": every plan is replaced. In-home visits (assistant.visits_a_week) for
//   offered prospects with at least assistant.visit_interest who have the user first or second;
//   then the most calls and texts, best chances first (offered, standing <= 2, interest), until
//   the hours run out; prospects committed to the user get one text.

interface RecruitingOut {
  class_year: number; date: string; next_step: string | null
  early_signing: { start: string; end: string }; signing_day: string
  period: 'open' | 'early-signing' | 'early-signed' | 'closed'
  auto: boolean
  hours: { budget: number; planned: number }
  contact: { call_hours: number; text_hours: number; visit_hours: number   // each, from the week's hours
             max_calls: number; max_texts: number }                        // a prospect a week
  scouting: { left: number; cost: number }
  rules: {                       // the numbers the page's help quotes (recruiting.yaml)
    hours_base; staff: number    // hours a week before the staff, and the staff's multiplier
    call_points; text_points; visit_points: number; visits_per_recruit: number
    decay; offer_boost; offer_weekly: number
    official_boost; official_min_interest; unofficial_boost: number; unofficial_per_week: number
    big_margin: number
    results: { big_win; win; loss; big_loss: number }
    commit_min; margin; flip_margin; interest_weight; appeal_weight: number
    scouting_contact: number     // knowledge a week of calls adds
  }
  offers: { open: number; max: number }
  board: { count: number; max: number }
  class: { commits: number; signed: number; cap: number; rank: number | null; points: number }
  needs: Record<string, number>  // high-school places still wanted, by position (the roster plan's)
  portal_needs: Record<string, number>  // starting places the roster plan fills from the portal
  home_games: { game_id: number; date: string; opponent: TeamBrief }[]   // for official visits
}
interface BoardOut {
  class_year: number
  rows: {
    prospect: ProspectBrief; interest: number
    standing: number             // 1: the school he's keenest on
    offered: boolean; knowledge: number; scouted: Scouted; appeal: number
    plan: Plan; coach_visits_left: number; last_points: number
    visit: { kind: string; date: string; status: string } | null
    top_schools: { team: TeamBrief; interest: number; offered: boolean }[]
  }[]
}
interface ProspectOut extends ProspectBrief {
  class_year: number; scouted: Scouted
  interest: number | null; on_board: boolean; offered: boolean; plan: Plan | null
  appeal: number | null
  factors: Record<string, number> | null   // the ten factors, for the user's program
  fit: number | null
  top_schools: { team: TeamBrief; interest: number; offered: boolean }[]
  offers: { team: TeamBrief; status: string; made_on: string }[]
  visits: { team: TeamBrief; kind: string; date: string; status: string }[]
  timeline: { date: string; kind: string; team: TeamBrief | null }[]
}
interface ClassOut {
  class_year: number; team: TeamBrief; rank: number | null; points: number
  stars: Record<string, number>; positions: Record<string, number>
  recruits: ProspectBrief[]
}
interface AssistantOut {
  auto: boolean
  suggestions: { prospect: ProspectBrief; need: number; appeal: number
                 fit: number | null; reasons: string[] }[]
}
```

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
- **The day after the regular season** (the day after its last week, before the title games): the coaching carousel (moved here from the rollover in M8, so coaches leave before the portal; M9 moved it from the day after selection day, so job offers come before the early signing period).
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
  - AI programs upgrade their weakest facility when their reserves allow;
  - (M9) each university covers 75% of its program's negative reserve as institutional support
    (`deficit_cover`), so a program that spends past its means stays a little in the red rather
    than sinking for good.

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
                ready: string | null; upgrade_cost: number | null; months: number
                upkeep: number           // a year, at this level
                helps: string[]          // what it does, in the game's numbers (finance.facility_effects)
                next_level: string[] }[] // what the next level adds; [] at level 10
  rules: {                               // the numbers the page's help quotes (money.yaml)
    cap: number                          // this season's revenue-share cap
    facilities_weight_top; facilities_weight: number   // facilities' share of a recruit's choice
    underpaid; morale_per_week; stars; portal_underpaid; retention_money; retention_role: number
    operations; upkeep_per_level; deficit_cover; cfp_per_round; bowl: number
    ai_upgrade_reserve; nil_regression: number }
}
// Ledger kinds. In: opening, tickets, tv, donors, support, cfp, bowl.
// Out: staff, revenue_share, facilities, recruiting, operations, upgrade.
```

News kind `portal`: the window's opening, the user's players entering, and commitments to or from the user's team.

### The roster plan and the portal assistant

`career/rosterplan.py` plans the user's next season by position; money.yaml's `plan` holds its numbers.
- **Returning:** players with eligibility left next season (5-in-5), each with his chance of leaving: a
  draft declaration (the draft's rule: an underclassman of his year among the best prospects by draft grade
  declares with its chance; once the class is set, whether he did) and the portal (his entry chance; once
  the window opens, whether he entered). A returner at least `leaving` (0.5) likely to go isn't counted on.
- **Coming:** the class's commits and signees, and transfers committed to the team.
- **Need:** places short of the ideal depth (recruiting's ideal roster at 91). **From the portal:** starting
  places nobody counted on can fill (within `starter_margin` of the FBS starters' level). **From high
  school:** the rest.
- The recruiting needs come from it: each weekly step works it out again (game_meta `roster_plan`); the
  class's size is 91 less those counted on, and a position's need is its ideal depth less those counted on,
  its portal places and the class.

`career/portal_assistant.py` (game_meta `portal_assistant` {auto}) works from the plan:
- **Keep:** returners at least `retain_min` likely to enter whom the plan needs (he'd start next season, or
  his position is short), starters within `starter_margin` of the FBS starters' level first, then the other
  starters and the depth (a starter below that level is still kept: the plan counts him, and the portal
  looks for an upgrade too), offered worth × `retain_pay` (never less than now) and a starting
  role if he'd start, within `retain_budget` (35%) of next season's cap. Its reason reads like "Keep:
  starting OT, 2 seasons left, no replacement in the class".
- **Let go:** the rest at risk (with the reason), and those likely to declare for the draft.
- **Chase** (window open): for each portal place, the best undecided entrants at the position at least the
  starters' level less `target_margin`, `offers_per_place` a place, offered worth × `offer_pay` (40% NIL
  while the collective has it) and a starting role.
- **On**, it acts: its retention offers as the window opens (before anyone enters), its offers at every
  round. **Off**, the Portal page shows the lists with their reasons and one-tap offers.

```ts
// GET /portal/plan -> RosterPlanOut
interface RosterPlanOut {
  season: number; next_season: number
  need: number; from_portal: number; from_high_school: number; leaving: number
  positions: {
    position: string; ideal: number; starters: number; level: number | null
    returning: { id; first_name; last_name; overall; potential; class_label: string; seasons_left: number
                 draft; portal; leave: number; reason: string | null; counted: boolean; starter: boolean }[]
    transfers: { id; first_name; last_name; overall: number; starter: boolean }[]
    commits: { id: number; name: string; stars: number; signed: boolean }[]
    counted; projected; need; from_portal; from_high_school: number
  }[]
}
// GET /portal/assistant -> PortalAssistantOut;  PUT /portal/assistant {auto} -> PortalAssistantOut
interface PortalAssistantOut {
  auto: boolean; window: 'before' | 'open' | 'deciding' | 'closed'
  retention_budget: number; retention_used: number
  keep: { id; first_name; last_name; position; overall; seasons_left; chance; reason
          revenue_share; nil; role: string | null; worth: number; offered: boolean }[]   // before the window
  let_go: { id; first_name; last_name; position; overall; seasons_left; chance; reason }[]
  targets: { id; first_name; last_name; position; overall; worth; decides: string
             revenue_share; nil; role: string; reason: string; offered: boolean }[]      // while it's open
  needs: Record<string, { portal: number; high_school: number }>
}
```

Measuring the recruiting assistant: `python -m cfbcoach.recruiting.measure [--seeds 1 2]` runs one cycle
(no games) for four programs across prestige with the assistant and with a manual routine, against AI
programs of about the same prestige: class points and rank, signees, stars, needs filled and the share of
effort spent on prospects who signed elsewhere or nowhere.

## M9 (part 1): awards, the NFL Draft, records and the Hall of Fame

Settings live in `data/config/history.yaml`. Code: `backend/src/cfbcoach/history/` (`awards.py`,
`draft.py`, `records.py`, `hall.py`, `views.py`; `hooks.py` holds the calls the career makes), and
the routes are in `api/history_routes.py`.

### When things happen

- **After each game is stored** (`career/store.py`): its single-game records.
- **At the season's end** (`career/postseason.py`, after the CFP final):
  - every award, with the Heisman vote and the All-America and all-conference teams;
  - the draft class: who declares;
  - season and career records;
  - news for the Heisman, the user's winners and first-team All-Americans, and the user's declarations.
- **At the rollover** (`career/rollover.py`, before the 5-in-5 departures):
  - the NFL Draft, dated April 24 of the next year (7 rounds, 257 picks: 32, 32, 36, 37, 41, 41, 38);
  - drafted players leave (`status = 'drafted'`), and so do declared underclassmen who went undrafted;
  - then the Hall of Fame's class.

### How it plays

- **A player's score** at his position mixes two things, each as standard deviations of the
  position's FBS pool:
  - his production: season stats, worth "yards" by history.yaml (a passing yard 0.55, a touchdown 20, a sack 25…);
  - his overall rating.

  Then come his team's success (record and final AP rank) and a little narrative (a stream per
  player and season). Linemen have no stats, so ratings decide.
- **The Heisman** scores production across positions, with quarterbacks and backs weighing most. It
  leans harder on winning and on Power Four exposure. The 25 leading candidates go on a ballot,
  870 voters each rank three from their own noisy view (3-2-1 points), and the top four are finalists.
- **Other awards** pick from their positions:
  - the Maxwell and Walter Camp use the Heisman score;
  - the Outland and Lombardi use ratings and team, so linemen of every kind compare;
  - Coach of the Year goes by wins over what the preseason AP rank (or prestige) promised;
  - the Broyles goes to an OC or DC, by play-calling and team success.
- **Conference players of the year**: offensive and defensive, one each per conference.
- **All-America teams**: 3, AP style. **All-conference teams**: 2 per conference. The slots are
  QB, 2 RB, 3 WR, TE, 2 OT, 2 OG, C, 2 EDGE, 2 DT, 3 LB, 2 CB, 2 S, K, P and a returner.
  Nobody fills two slots.
- **The draft class** is set at the season's end:
  - every FBS player out of eligibility;
  - underclassmen in their third year or later who rank among the best prospects, and who then
    declare by chance (third-year players in the top 90 at 80%; fourth-year in the top 220 at
    85%, so a few seniors use their fifth year; fifth-year at 95%).

  Players in the transfer portal aren't in the class.
- **A draft grade** is the overall, plus the position's value (QB +4 … LS −12), 15% of the
  potential still to come, and speed and height against the position's norm. The board adds a
  scout's view (sd 1.5). Picks name no NFL teams.
- **Records:** single-game, single-season and career lists, top 5 each, for the FBS and for every
  FBS program, from the career's first season. Stats: passing yards and TD, rushing yards and TD,
  receptions, receiving yards and TD, tackles, sacks, interceptions and field goals made.
  - A career is the stored season totals plus the current season.
  - When an older record falls, the news says so (kind `record`), for the FBS and for the user's
    program. Records set in the same season don't count as falling, so the first season is quiet.
- **The Hall of Fame** inducts a class at each rollover. A bar of 12 points gets a man in.
  - **Players** whose careers just ended, by points:

    | Honour | Points |
    |---|---|
    | Heisman | 8 |
    | Heisman finalist | 1.5 |
    | Any other national award | 2 |
    | All-America team (1st, 2nd, 3rd) | 3, 1.5, 0.75 |
    | Conference player of the year | 1 |
    | First-team all-conference | 0.5 |
    | Each career stat over its "great career" mark | 3 or more |

  - **Retired head coaches**, by their seasons in the career:

    | Achievement | Points |
    |---|---|
    | Each win | 0.1 |
    | National title | 5 |
    | Conference title | 1 |
    | Playoff appearance | 0.5 |

    The user's coach is judged every year while he coaches, and is inducted once he passes the bar.

### Save schema v8 (on the shared metadata, `history/tables.py`; the v8 step `_v8_honours` creates them, and `ensure_tables` covers a save opened mid-upgrade)

| Table | Holds |
|---|---|
| `award` | season, award (history.yaml key, or `poy-offense`/`poy-defense`), conference (a POY's), rank (1 = winner), player_id or staff_id, team_id, points and first_place (the Heisman vote), finalist, line (the season in words) |
| `all_team` | season, scope (`all-america` or a conference key), team_no, slot, place, player_id, team_id, line |
| `draft_entry` | season, player_id, team_id, grade, declared |
| `draft_pick` | year, overall, round, round_pick, player_id, team_id (college), position, grade, declared |
| `record_entry` | scope (`fbs` or a team key), kind (`game`/`season`/`career`), stat, rank, value, player_id, team_id, season, game_id, date |
| `hall_of_fame` | id, year (class), kind (`player`/`coach`), player_id or staff_id, team_id, score, summary |

### API (every route needs a loaded career, else 409)

```ts
interface PlayerRef { id: number; name: string; position: string }
interface CoachRef { id: number; name: string; role: string; is_user: boolean }
interface AwardEntry { rank: number; player: PlayerRef | null; coach: CoachRef | null
                       team: TeamBrief | null; line: string | null      // "4,368 pass yds, 32 TD, 9 INT"
                       points: number | null; first_place: number | null; finalist: boolean }

// GET /awards?season=&conference=   (defaults: the latest season with awards; the user's conference)
interface AwardsOut {
  season: number; seasons: number[]                 // seasons with awards, newest first
  heisman: AwardEntry[]                              // the vote's top ten
  awards: { key: string; name: string; about: string
            winner: AwardEntry | null; finalists: AwardEntry[] }[]   // history.yaml's order
  all_america: AllTeam[]                             // teams 1-3
  conferences: { conference: string; name: string; offense: AwardEntry | null; defense: AwardEntry | null }[]
  all_conference: { conference: string; name: string; teams: AllTeam[] }
}
interface AllTeam { team_no: number; players: { slot: string; player: PlayerRef; team: TeamBrief | null; line: string | null }[] }

// GET /awards/watch -> the Heisman watch: the leaders on the season's stats so far; after the
// season's end, the vote's top ten (final: true). Empty before the first game.
interface WatchOut { season: number; final: boolean
                     players: { rank: number; player: PlayerRef | null; team: TeamBrief | null
                                line: string | null; games: number | null }[] }

// GET /draft?year=&team=   (defaults: the latest draft; the user's school). 404 for a year with no draft
interface Pick { overall: number; round: number; round_pick: number; player: PlayerRef
                 team: TeamBrief | null; position: string; grade: number; declared: boolean }
interface DraftOut {
  year: number | null; years: number[]
  rounds: { round: number; picks: Pick[] }[]
  team: TeamBrief; mine: Pick[]                      // the school's picks in this draft
  history: { year: number; count: number; first_round: number; picks: Pick[] }[]   // the school's, newest first
  upcoming: { year: number; entrants: number; declared: number
              top: { rank: number; player: PlayerRef; team: TeamBrief | null; grade: number; declared: boolean }[] } | null
}                                                    // between the season's end and the draft

// GET /records?scope=fbs|program&team=   (default: the user's program)
interface RecordsOut {
  scope: 'fbs' | 'program'; team: TeamBrief | null; since: number   // the career's first season
  kinds: { kind: 'game' | 'season' | 'career'; label: string
           stats: { stat: string; label: string
                    entries: { rank: number; value: number; player: PlayerRef; team: TeamBrief | null
                               season: number; game_id: number | null; date: string | null }[] }[] }[]
}

// GET /hall-of-fame
interface Inductee { year: number; kind: 'player' | 'coach'; id: number | null; name: string
                     position: string | null; team: TeamBrief | null; summary: string; score: number }
interface HallOut { players: Inductee[]; coaches: Inductee[]; bar: number
                    your_coach: { name: string; score: number; bar: number; summary: string; inducted: boolean } | null }
```

Also: `SchemeOut.defaults` (M6) is the two playbooks' own slider values, which a null slider plays
at. News kinds `award`, `draft`, `record` and `hall`.

## M9 coach career

The user's coach has a reputation (0-100), a contract and a hot seat; in a coach career he can be
fired, offered other jobs and move schools. Its numbers are in `data/config/coach.yaml`; the code is
`career/coach.py` and `api/coach.py`. The coach's state is the `coach` row of `game_meta` (no new
tables).

### How it plays

- **Start:** a coach career starts at reputation 35 on a 4-year contract; a classic one at 40 + 0.4 ×
  the school's prestige, on 5 years. His salary is the head coach's range for the school's
  prestige.
- **Reputation** moves once a season, at the season's end (at most 15 either way): + or − 2 a win
  above or below the athletic director's expected wins (M8's finance row), + 4 a conference title,
  + 4 a playoff place and + 2 a playoff win, + 8 a national title, + 0.5 a bowl and + 1.5 more for
  winning it, ± 2 a star of the next class's average above or below 3. At the rollover, + 1.5 a
  point his returning players grew above the league's average; − 8 when fired.
- **Hot seat** (0-100, shown on Home and the Coach page): 25 + 12 a win the projected record
  (wins so far, then the expected rate) falls short of expected wins + 6 a win last season fell
  short − 0.4 a reputation point above 50, cooler in his first season at a school (− 15). Labels: Secure, Warm (35), Hot (60), On the brink (80).
- **Firing:** at the coaching carousel (the day after the regular season), when firing is on (a coach
  career, or a classic one with **Allow firing** in Settings) and the hot seat is 60 or more, the AD
  fires him with a chance rising from 0 at 60 to certain at 100. The school pays the buyout (60% of the salary
  left), posted to its ledger as `buyout`; the news says so; his job joins the carousel's openings.
  Out of work, he can follow the season but change nothing (the write routes answer 409 "you're not
  coaching a team"), and Continue still plays on.
- **Offers** (coach careers only): at the carousel, the head-coach openings whose prestige is at most
  his reputation + 12 (and, while employed, at least 5 above his school's) may offer him the job:
  each with a 70% chance, at most 3. Those schools wait for his answer until the day before the
  early signing period, when offers left expire. Declined or expired jobs go to AI coaches.
  Continue stops when he is fired or has offers.
- **Accepting** moves the career: the career's team, school and abbreviation change, his staff row
  moves, and his first season there is the next one. His old school's commits decommit with a 50%
  chance each; his old job goes to an AI coach; the assistants stay with their schools (M6).
- **The rollover:** a year comes off the contract; a coach with a year left and reputation 55 or more
  gets 3 more.
- **Retiring** (out of work only) ends the career: Continue then answers 409.

### API

```ts
// GET  /coach                          -> CoachOut
// POST /coach/offers/{team}/accept     -> CoachOut   (409 with no open offer from that team)
// POST /coach/offers/{team}/decline    -> CoachOut
// POST /coach/retire                   -> CoachOut   (409 unless out of work)
// POST /coach/test {expected_wins?, reputation?} -> CoachOut  (only with CFBCOACH_TEST_HOOKS=1, else 404)
interface HotSeat { value: number; label: string; expected_wins: number; goal: string | null
                    wins: number; losses: number; projected_wins: number; firing: boolean }
interface CoachOut {
  name: string; mode: 'classic' | 'coach'; status: 'employed' | 'unemployed' | 'retired'
  team: string | null; school: string | null; reputation: number
  contract: { years: number; salary: number; buyout: number } | null   // cents
  hot_seat: HotSeat | null; firing: boolean
  offers: { team: string; school: string; prestige: number; salary: number; years: number
            expires: string; status: string }[]                       // the open ones
  history: { season: number; team: string; school: string; wins: number; losses: number
             conf_wins: number; conf_losses: number; expected_wins: number | null
             conference_champion: boolean; bowl: string | null; bowl_result: string | null
             cfp_seed: number | null; cfp_result: string | null; ap_rank: number | null
             reputation: number; outcome: 'coached' | 'fired' | 'left'; note: string | null }[]  // newest first
  summary: { seasons: number; wins: number; losses: number; conference_titles: number; bowls: number
             bowl_wins: number; playoffs: number; national_titles: number; schools: string[]; fired: number }
}
// DashboardOut.coach: { status; reputation; hot_seat: HotSeat | null; offers: number }
// GET /settings -> {cfp_format, allow_firing, mode}; PUT /settings {cfp_format, allow_firing?}
```

### Pages

- **Coach** (`/coach`): reputation, contract and buyout, the hot seat, open offers, and every season
  coached with the career's totals.
- **Offers sheet:** comes up on any page when offers arrive: accept or decline each, or decide later
  (they stay on the Coach page until they expire).
- **Fired sheet:** what happened and the reputation left; look for a job (the Coach page) or retire.
- **Home:** the hot seat card; **Settings:** Allow firing (classic careers).

### A long career

The rollover keeps a long career's save small: game reports and news for the last two seasons
only; the ledger before the finished season as one line a team, kind and season; players' pay and
portal offers for the finished season on; and, for classes already enrolled, the recruits but not
their interest, offers, visits and events. `cfbcoach sim-season
--seasons N` (N > 1) writes `data/reports/health-<N>.md`: per season the scoring, FBS against FCS, the
mean team rating and prestige by tier, the champion, transfers and recruits by prestige third, the
programs in the red, the time and the save's size (`--keep PATH` leaves the finished save there).

## Play-test fixes: potential and class, conference titles, the projected playoff

### Potential and class (`career/potential.py`, `data/config/potential.yaml`)

A player's true potential (his projected peak overall) and development trait stay hidden in the
database. In a career the pages get what the user's staff can tell of them:

- **His own players** (the team the user coaches; nobody while he is out of work): the staff's
  estimate, the true potential plus a normal error whose sd is `own.error_sd` in a player's first
  year in the program, times `own.per_year` for each further year, and smaller by
  `own.per_development` for each development point his position coach has above 60 (a vacant job
  counts as `vacant_development`). `low`-`high` is the estimate ± `margin_sds` sds (at least 1).
  The development trait is shown.
- **Everyone else's:** a range of ± `other.half_width` about a centre off by `other.error_sd`, as a
  recruit's scouted range; no trait.
- Never below his overall nor above 99. Draws come from a stream keyed by the career's seed, the
  user's team, the player and the season: an estimate stands all season and is drawn afresh the
  next. The base world (no career) shows none (`potential: null`).

```
Potential { value: int        # the estimate, or the range's middle (sort by it)
            low: int; high: int
            trait: "normal" | "impact" | "star" | "elite" | null   # his own players only
            own: bool }
```

- `GET /api/teams/{key}`: each `RosterPlayerOut` gains `seasons_left` (of eligibility, counting
  this one: 5-in-5) and `potential: Potential | null`.
- `GET /api/players/{id}`: `potential: Potential | null`.
- `GET /api/depth-chart` (and its PUT and auto): each `DepthPlayer` gains `class_year`,
  `class_label` (Fr, So, Jr, Sr, 5th), `seasons_left` and `potential`.

The pages: every depth-chart row shows the class and seasons left under the name and POT under
the overall (an estimate for the user's players, a range for others'), with an Impact, Star or Elite
trait tagged; the roster gets a POT column and sorting by position, overall or potential; the
player page a Potential tile.

### Conference titles in the history

- `TeamSeason` (in `GET /api/history`'s `seasons` and `GET /api/teams/{key}/seasons`) gains
  `conference_name` (the full name) and `title_game: {game_id, name, opponent: TeamBrief,
  result: "W" | "L", score: "31-24" (the team's first)} | null`, once played.
- `GET /api/history` gains `summary: {seasons, wins, losses, conference_titles, title_games,
  bowl_wins, playoffs, national_titles}` (the user's program over the career), and each
  `champions` row gains `conferences: [{conference, name, team}]`, every conference's champion.

The pages: a champion's season carries a trophy and "SEC champions" and its row is marked; the
title game has its own column; the tables' note counts the titles ("2 conference titles · 3 title
games (2-1)"); History adds the program's totals and the user's conference champion on each
season's row.

### The projected playoff (`career/projection.py`)

`GET /api/cfp-projection` (409 without a career):

```
CfpProjectionOut { season: int
                   selected: bool        # selection day has chosen the real field: see /postseason
                   week: int | null      # the committee ranking it comes from
                   cfp: CfpOut | null    # null before the committee's first ranking, or once selected;
                                         # each field entry also has champion_of: str | null
                   champions: [{conference, name, team}] }   # the FBS conferences' leaders today
```

As selection day does it, with the real code: the committee's latest ranking, each FBS
conference's current champion (`career/postseason.py`'s `conference_champions`: its title game's
winner once played, else its standings leader), and `postseason/cfp.py`'s `build_playoff` in the
season's format (12 teams in 2026, 24 from 2027, or the career's `cfp_format`). Shown under
Rankings → CFP: the field by seed with each bid, then the bracket, which scrolls sideways in its
own box. Once the field is chosen, a link to the Postseason page instead.

## Finding things: ranks before names, the team search, pages that remember

### Ranks before team names

A team in the AP top 25 shows "#12" before its name wherever the pages name it. The ranks come from
the API, never a query per row:
- **`GameLine`, `StandingsRow`, `RankedTeam`** carry `rank` as before: the poll going into that week
  (the scoreboard's week, a game's week), or the latest one.
- **`GET /api/ranks`** (409 without a career) is the AP top 25 as it stands, by team key: the pages'
  one shared lookup (`useRanks`) for names without a rank of their own (team links, the team page,
  the team search, the live viewer's scorebug and pre-game sheet).
- **`GET /api/games/{id}`**: each side (`home`, `away`) gains `rank: int | null`, its AP rank going into
  the game's week.
- **Before a season's first poll**, every one of these uses last season's final AP poll
  (`queries.ap_poll`: two small queries).

```ts
// GET /ranks -> RanksOut
interface RanksOut { season: number              // the poll's: last season's before this one's first
                     week: number | null          // null: no poll at all
                     label: string | null         // "Week 5", "Preseason", "Final", "2026 final"
                     ranks: Record<string, number> }  // team key -> rank, best first
```

### The team search and the conference pickers

- `GET /api/conferences`: each team and each conference gains `aliases: string[]`, what fans call it
  (`data/config/world/aliases.yaml`, `defs/aliases.py`): "osu" (Ohio State, Oklahoma State, Oregon
  State), "bama", "b1g", "mwc". Lower case; a name can belong to several.
- The header's **team search** (a magnifier on the phone, opening a sheet) matches on the device
  (`lib/teamSearch.ts`): school, short name, nickname, abbreviation and aliases, ignoring case,
  accents, punctuation and spaces; exact names first, then a word's start, then anywhere; FBS before
  FCS, then prestige.
- The **conference picker** (Standings, the scoreboard, the teams page): All, the user's own
  conference and the Power Four as buttons; "All conferences" searches the rest by name, short name
  or alias.

### Pages that remember (the address keeps the view)

Back (and the pages' own Back) returns to the same view: each page keeps its choices in its address.

| Page | Search params |
|---|---|
| `/roster`, `/teams/$key` | `unit`, `sort` (`overall`, `potential`); `/roster` also `view` |
| `/schedule` | `season` |
| `/scoreboard` | `season`, `week`, `conference` |
| `/standings` | `season`, `conference` |
| `/rankings` | `season`, `poll`, `week` |
| `/recruiting` | `tab`, and the prospects' `position`, `stars`, `state`, `min_interest`, `status`, `sort` |
| `/portal` | `view`, and the entrants' `position`, `status`, `min_overall` |
| `/records` | `scope`, `kind` |
| `/awards` | `season`, `conference`, `aa` and `ac` (which All-America and all-conference team) |
| `/world` | `level`, `q`, `conference` |

A season picker (schedule, scoreboard, standings, rankings) appears once the career has a past
season; this season leaves `season` out of the address.

## Player information: seasons, the change since the season began, the draft watch

Code: `history/stats.py` (`player_seasons`), `career/season_start.py`, `career/stay.py`,
`api/world.py` (the reads), `api/player_routes.py` (asking him to stay). Settings: history.yaml's
`draft.watch` and `draft.stay`.

### Save schema v10

| Table | Holds |
|---|---|
| `player_season_start` | season, player_id, overall: every rostered player's overall as the season began. Taken at the rollover before the offseason's growth (so the change counts what he gained over the offseason and since; freshmen and other newcomers at their overall on arrival) and at a career's start. The current and the previous season are kept. A career saved before v10 starts its season from its overalls when first opened. |
| `stay_pitch` | season, player_id, chance, stays, date: the user asking a player to stay (once a season) |

### How it plays

- **The draft watch** runs the draft's own declaration rule all season (`history/draft.py`'s
  `board` and `early_rule`: FBS players by draft grade, leaving out this offseason's portal
  entrants; an underclassman of his year within its mark declares with its chance). For the
  user's own players (while he coaches them): within the mark, `likely` ("May leave"); ranked past
  it up to `watch` (1.35) times it, `watch` ("Draft watch"); once the class is set at the season's
  end, `declared`; and `staying` for one who agreed to stay.
- **News:** the day after the regular season (the coaching carousel), one `draft` item names the
  user's players who may leave and those on the watch, and says to ask them to stay.
- **Ask him to stay:** a `likely` player, once a season, until the class is set. His chance:
  `base` + `playing_time` × playing time (1 for a starter on the depth chart; a backup
  `backup_share` × his share of the team's games with a stat line) + `prestige` per 10 prestige
  points over `prestige_par` − `talent` × how high he ranks (1 at the top of the board, 0 at his
  year's mark), kept within `least`–`most`. The answer is drawn from the career's seed (`stay`,
  the season, his key). If he agrees he doesn't declare (the declaration's own draw is still made,
  so nobody else's changes); the roster plan counts him (draft chance 0), so the portal assistant
  doesn't let him go and the recruiting needs are worked out again.

### API

```ts
// GET /teams/{key}: each RosterPlayerOut gains
//   overall_start: number | null        // his overall as the season began (null outside a career)
//   draft_watch: 'likely' | 'watch' | 'staying' | 'declared' | null   // the user's own team only
// GET /depth-chart (PUT, auto): each DepthPlayer gains overall_start
// GET /players/{id} gains
//   overall_start: number | null
//   seasons: { season; team: {key, school, abbr, colors} | null; games: number   // with a stat line
//              current: boolean                                               // still being played
//              stats: Record<group, Record<field, number>> }[]   // oldest first; "long" the longest
//   career_stats: { seasons; games; stats } | null                // every season summed
//   draft_watch: { status; chance: number } | null               // the user's own players
//   stay: { can_ask: boolean; chance: number; asked: 'stays' | 'leaving' | null
//           reason: string | null } | null                        // a likely leaver, or once asked
// POST /players/{id}/stay -> { stays: boolean; chance: number; message: string }
//   404 no such player; 409 while the user isn't coaching; 422 asked already this season, not a
//   likely leaver of his, or the class is set
```

### Pages

- **Roster** (and any team's roster), **depth chart** and **player page:** the overall with its
  change since the season began ("88 ▲+6" green, "▼-2" red).
- **Roster:** May leave / Draft watch / Staying / Declared tags beside the user's players' names.
- **Player page:** Previous and Next (and the arrow keys on a computer) through the list it was
  opened from: a roster as sorted and filtered, the depth chart (pick a player, then Player page),
  or else his team's roster. Each step replaces the page in the history, so Back returns to the
  list (the roster's sort is in its address). An NFL Draft tile for the user's players on the watch,
  with Ask him to stay and its chance. **Seasons:** on a computer a table per kind of stat (as his
  position makes them matter, then any other he has), a line per season and school, this season
  "so far", and the career's line; on a phone the key columns in one table and the rest under
  "Every stat".

## The calendar, "Sim to" days and the career start's progress

Code: `career/loop.py` (the `date` target), `career/calendar_view.py` and `api/calendar.py` (the
calendar), `career/new.py` (`START_STAGES`) and `api/session.py` (the start's stage).

### Simming to a day (`advance {to: 'date', date}`)

- **What it plays:** every event before `date`, exactly as Continue would (the same career as
  pressing Continue that many times: `tests/career/test_career_calendar.py` compares every table).
- **Where it stops:** the morning of `date`. Nothing of that day happens, and the career's date
  moves to it. If the user plays that day, the day's set-up steps run and it stops on his game day
  as Continue does (`game_day` set): Watch or Sim on Home.
- **Continue's stops stop it too:** fired, or job offers. Then the date stays where that happened.
- **The season's end on the way** (the season-summary pop-up) doesn't stop it. It goes on through the
  offseason's steps (the portal's rounds) to the day.
- **The range:** after today, up to National Signing Day. A later day is a 422, because the NFL
  Draft and the rollover come with `next_season`.
- **A preseason day** before game week only moves the date.

```ts
// POST /career/advance {to: 'date', date: '2026-12-06'} -> AdvanceOut
//   422: no date, a day not after today, or one after National Signing Day

// GET /calendar?season=  (default: this season) -> CalendarOut
interface KeyDate { key: string; label: string
                    kind: 'season' | 'poll' | 'recruiting' | 'postseason' | 'cfp' | 'bowls' | 'portal' | 'draft'
                    start: string; end: string }          // end = start for one day
interface SimTarget { key: 'next-game' | 'early-signing' | 'selection' | 'portal' | 'signing-day'
                      label: string; date: string }
interface CalendarOut {
  season: number; today: string; phase: string
  start: string; end: string          // July 1 to the next July 1 (the rollover)
  last_stop: string | null            // National Signing Day (null for a past season)
  game_day: number | null             // the user's game waiting today
  games: GameLine[]                   // the user's, every kind; the opponent's AP rank going into it
  dates: KeyDate[]                    // in order (below)
  targets: SimTarget[]                // Continue's "Sim to" days still ahead, soonest first
}
```

- **The key dates:** camp opens, the preseason AP poll, kickoff, the first CFP rankings, the early
  signing period, the conference championships, selection day, Army–Navy, the bowl season, each
  CFP round's days, the transfer portal window, National Signing Day, spring practice, the NFL Draft
  (`history.yaml`'s `draft.day`) and the next season's start.
- **The targets:** the user's next game day, the early signing period's first day, selection day,
  the portal's opening and National Signing Day, each only while it's ahead.

### The career start's progress

```ts
// GET /career/starting -> { stage: string; done: number; total: number } | null   (null: none starting)
```
- A start takes about 4–5 s on the Mac (measured: 2.5 s choosing every team's playbooks, 1.2 s the
  recruiting class, the rest under 0.3 s each). So the start page polls this route while
  `POST /career/new` runs.
- The stages (`START_STAGES`): copying the world, building the schedules, choosing every team's
  playbooks, hiring the coaching staffs, setting up the finances, scouting the recruiting class,
  taking the preseason polls, saving.
- It never waits for the session's lock. Nothing in the simulation reads the clock.

### Pages

- **Calendar** (`/calendar?month=2026-12`, in the menu; under More on a phone): a month at a
  time, July to the next July.
  - Each day card shows the user's game: home or away, the opponent with his rank, and the result
    once played. Title games, bowls and the CFP are named.
  - The key dates are coloured stripes, with a legend, beside an Up next list: his next four games
    and the next four key dates.
  - Tapping a day opens it: the game (its report once played), the key dates, and **Sim to** for a
    coming day up to National Signing Day. A later day offers **Start next season** instead.
  - A phone shows a compact month: seven columns of at least 44 px, the opponent's abbreviation,
    and a dot for a key date.
- **Continue's menu:** "Sim to the morning of", with the targets and their dates.
- **New career:** the school is a dropdown you can type in, FBS only and strongest first. Each school
  shows its conference, OVR and PRS, and the one picked shows below it (`TeamPicker`
  `variant="select"`). Start shows a progress bar with the stage it's on.

## Management extras: saved game plans, recruiting chances, news sections, alumni, recent moves

Code: `career/plans.py`, `recruiting/chances.py`, `career/news.py` (`section_of`),
`career/queries.py` (the dashboard's news), `history/alumni.py`, `career/moves.py`, `api/manage.py`.
Settings: management.yaml's `saved_plans`, recruiting.yaml's `chances`, history.yaml's `alumni`.

### Save schema v9

| Table | Holds |
|---|---|
| `saved_plan` | id, name (unique), offense, defense, plan (the sliders set, JSON), depth (the depth chart, JSON, or null), team_id, saved (the game date) |
| `alumni_favourite` | player_id, added: the alumni the user has starred |

### How it plays

- **Saved game plans:** up to `saved_plans.max` (20) under names of up to 40 characters; saving under
  a name already used replaces that plan. Loading sets both playbooks and every slider (a slider the
  plan left alone goes back to the playbook's). A plan saved with the depth chart puts back the
  players still on the team, in the saved order; anyone who has left is dropped and the gaps fill as
  Auto-fill would.
- **Recruiting chances** (the current class, open or committed prospects): a score of
  `prestige_weight` × the prestige factor (your prestige against what a recruit of his national rank
  expects) + `proximity_weight` × the distance factor, plus a bonus or penalty for your standing in
  his race (or `not_recruiting` when you aren't in it) and less `committed_elsewhere` when he's
  committed to another school. Above the label thresholds: Good fit, Reach, Long shot, else Out of
  reach. A prospect committed to you is a Good fit; a signed one has none. "Realistic" is Good fit
  or Reach.
- **News sections:** an item is the user's team's (its `team_id`), else recruiting or portal news,
  else the user's conference (a conference member's), else national. The dashboard returns up to 8
  a section from the last 120 days, newest first.
- **Alumni:** everyone with a stat line for the user's team (past seasons and this one's games).
  Honours are his awards with the team (winner, Heisman finalist, conference player of the year),
  All-America and first-team all-conference. A great: `great_games` (20) games and an award,
  All-America or the Hall of Fame; or drafted in round ≤ `great_draft_round` (1); or a career
  stat ≥ `great_stat_share` × the Hall of Fame bar. Where now: on the roster, transferred (to whom),
  drafted, declared, graduated or left.
- **Recent moves** (any team): portal transfers out and in, signed recruits (with stars), early
  draft declarations and coaching changes, newest first, up to 60. Declarations are dated at the
  end of their season's playoff and coaching changes at that season's title setup; no date is later
  than today.

### API

```ts
// GET /scheme/plans -> SavedPlan[]   // by name
//   SavedPlan { id; name; offense; defense; sliders: number   // how many it sets
//               with_depth: boolean; saved: string }
// POST /scheme/plans { name; with_depth?: boolean } -> SavedPlan[]
//   422 an empty or too long name, or 20 plans already (unless it replaces one)
// POST /scheme/plans/{id}/load -> { scheme: SchemeOut; kept: number; dropped: number }
// DELETE /scheme/plans/{id} -> SavedPlan[]
//   all: 409 while the user isn't coaching; 404 no such plan
// Chance { label: 'good' | 'reach' | 'long_shot' | 'out_of_reach'; expects: number
//          prestige: number; miles: number; standing: number | null }
// GET /recruiting/board: each BoardRow gains chance: Chance | null
// GET /recruiting/prospects?realistic=true: only Good fits and Reaches; each ProspectRow gains chance
// GET /recruiting/prospects/{id} gains chance: Chance | null   // the current class only
// GET /dashboard: each NewsItem gains section: 'team' | 'conference' | 'recruiting' | 'national'
// GET /alumni -> { team: TeamBrief; season; alumni: Alumnus[] }
//   Alumnus { player: {id, name, position}; first_season; last_season; seasons; games
//             line: string; production: number; honours: string[]; awards; all_america
//             hall_of_fame: boolean; drafted: {year, round, pick, overall} | null
//             now: { status: 'roster' | 'transferred' | 'drafted' | 'declared' | 'graduated' | 'left'
//                    text: string; team: TeamBrief | null }
//             great: boolean; favourite: boolean }
// PUT /alumni/{player_id}/favourite { on: boolean } -> AlumniOut
//   409 while the user isn't coaching; 422 he never played for the user's team
// GET /teams/{key}/moves -> { team: TeamBrief; moves: Move[] }   // 404 no such team
//   Move { date; kind: 'transfer_out' | 'transfer_in' | 'signed' | 'declared' | 'coach'; text
//          player: {id, name, position} | null; recruit_id: number | null; stars: number | null
//          coach: string | null; team: TeamBrief | null }   // the other team
```

### Pages

- **Playbook:** "Saved plans (n)" beside the title: save the plan (with the depth chart if you like),
  load one, or delete one (Delete, then "Delete it").
- **Recruiting:** each prospect and board row shows its chance; "Realistic for you" (kept in the
  address as `realistic=true`) shows only Good fits and Reaches. A prospect's page says why.
- **Home:** the news under Your team, Your conference, Recruiting and College football; on a phone
  each shows 3 and "Show n more".
- **Alumni** (`/alumni`, from History and the Hall of Fame): favourites and greats as cards, then
  everyone, filtered (All, ★, Greats) and sorted (most recent, games, stats, honours, draft, name).
- **Team page:** "Recent moves", 8 and then "Show all".

## The weekly flow: the to-do card, scouting reports, game summaries, undo last sim

Four helpers around the weekly loop; none changes how a game is played. The numbers are
`data/config/weekly.yaml` (`defs/weekly.py`). No schema change: the to-do, the scouting report and
the summary are worked out when asked; the one thing stored is game_meta `weekly_plan` (the game the
user last set his game plan for), and the backups are files.

### How it plays

- **To-do** (`career/weekly.py`): a starting spot on the depth chart with no healthy player; an
  injured player still listed as a starter; no game plan set for the coming opponent once the game is
  `plan_days` away (setting the scheme, loading a saved plan or "Keep my plan" clears it until the
  next game); recruiting (board empty, hours unplanned, scouting points left, official-visit places at
  a home game coming up, the early signing period or Signing Day close with offers out to prospects
  still deciding; none while the assistant runs the board). Most pressing first, `max_items` shown.
- **Scouting report** (`career/scout_report.py`): the opponent's record, rank and latest results,
  its best players by overall, its tendencies from its playbooks and plan (weighted the way its
  coordinators call plays, at a neutral down and distance), its numbers this season once it has
  played `min_games`, and up to `suggestions` tips from the user's OC and DC: `scouting.rules`, in
  order, each a metric above or below a threshold.
- **Game summary** (`career/postgame.py`): the player of the game (`postgame.score` over both box
  scores), `key_stats_shown` key stats beside the opponent's, the AP move (`pending` until the week's
  poll is out), and the injuries from the stored report with how long each is out.
- **Undo last sim**: `POST /api/career/advance` first copies the working save to
  `slot_N/presim/presim-NNNNNN.sqlite` (SQLite's backup API; `undo.keep` kept, numbered, never
  timed). Undo closes the career, restores the newest backup, reopens it and autosaves. Refused while
  a game is watched live. Loading a manual save or starting a new career forgets the backups (they
  lead up to the autosave, not to it); loading the autosave keeps them. A failed backup never stops
  the sim: the older ones are dropped instead.

### API

- `GET /api/todo` → `{items: [{key, kind, title, detail, link: {to, search}, action}], total}`;
  `POST /api/todo/plan-checked` keeps the plan for the coming game and returns the list.
- `GET /api/scouting?game_id=` (default: the user's next game; 422 for someone else's game) →
  `{game, opponent, recent, players, offense, defense, stats, suggestions}`.
- `GET /api/games/{id}/summary` (the user's played games; 409 unplayed, 422 others') →
  `{game_id, result, score, opponent, player_of_game, key_stats, ranking, injuries}`.
- `GET /api/undo` → `{available, reason, season, date, phase, week, record}`; `POST /api/undo`
  (409 while live, 404 with nothing to undo).

### Pages

- **Home:** "This week" under Continue (or "All set for this week"); the scouting report's tips under
  the coming game (and on the game-day card), the full report a tap away.
- **Before kickoff** (watching live): the tips and the report in the pre-game sheet.
- **After a game:** the summary under each of the user's games in Continue's summary, on the final
  screen of a watched game and on the game's page; "Undo this sim" under Continue's summary.
- **Settings:** Undo last sim, with where it goes back to; a dialog says what's lost first.

## The NFL season (N2b)

The NFL plays its season alongside college football's on the one career calendar (docs/NFL.md,
"What's built", N2b). The career loop's events (`career/loop.py`) include the NFL's
(`nfl/season.py`): a game day (`nfl_games`), the All-Pro teams (`nfl_all_pro`) and NFL Honors
(`nfl_honors`). An NFL event runs when it is the earliest and within the advance's reach (before
`until`, the regular season's end, the week's end or Continue's next key morning); on a day with
college games it comes after them. It never stops an advance, writes only the NFL's own tables, news
items of kind `nfl` and its `game_meta` progress, and draws only from `nfl-…` streams, so a college
season plays the same with or without it.

- **Jan–Feb overlap:** the NFL's playoffs run after the CFP final. In the offseason, its events run
  before each portal step; once the portal is done, Continue plays one NFL game day at a time, and
  `next_season` plays what is left (`finish_season`) before the rollover, then schedules the next
  season (`new_season`).
- **The front offices (N3):** their steps (`nfl/offseason.py`) are NFL events like the game days: the
  final cutdown and the trade deadline in the season; retirements, the tag window, free agency and its
  waves, trades and the draft in the offseason, where Continue stops after the tag window, the start of
  free agency and the draft. The college game picks who is drafted; the NFL's clubs pick the order. On
  1 July those players become pros and the college rollover never sees them again.
- **API and pages:** `GET /api/nfl/*`; the NFL pages (`/nfl`, `/nfl/standings`, `/nfl/playoffs`,
  `/nfl/awards`, `/nfl/games/$id`, `/nfl/transactions`, `/nfl/free-agents`, `/nfl/draft`, `/nfl/former`),
  Home's Around the NFL and its NFL news section.

