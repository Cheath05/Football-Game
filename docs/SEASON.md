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
