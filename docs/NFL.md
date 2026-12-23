# The NFL: a second league (plan)

The user asked (21 Dec 2026) to "implement the NFL into this as well using agents as needed and QoL
improvements". This is the plan. Decisions marked *default* were made without asking, so the work could
go on. Each can be changed later.

## What it is

- **One world, two leagues.** Every save holds college football (as now) and the NFL: 32 teams in 2
  conferences and 8 divisions, with real rosters from EA SPORTS Madden NFL ratings. The fallback is a
  generated league, as with college. The AI runs both leagues every season.
- **The leagues are connected.** The NFL Draft (already in the game) sends drafted college players to NFL
  teams, so a player you recruited can be followed through his NFL career (Alumni, his player page).
- **You coach one team** *(default)*.
  - **Before the career:** a new career can start at any NFL team (*NFL* career), just as *Classic* starts
    at any FBS school.
  - **During a Coach career:** a coach with a high reputation can get NFL offers, and an NFL coach can be
    fired and offered college jobs.
- **The NFL side has an NFL front office** *(default: you are head coach and general manager, the common
  sim choice)*:
  - the 53-man roster and practice squad;
  - salary cap and contracts;
  - re-signing, the franchise tag, free agency and trades;
  - the draft war room, with the college players as the prospects;
  - aging and retirement.
- **College-only systems stay college-only:** recruiting, the portal, NIL, polls, the CFP and bowls.
  Menus show what fits the league you coach in.

## Data

- **Ratings:** `cfbcoach fetch-ratings --game madden` pages EA's Madden ratings site the same way the CFB
  fetcher does (one request a second or slower). It caches the raw JSON in `data/raw/ea_madden<yy>/`, which
  is never committed.
  - The importer maps positions with the shared `domain/positions` table.
  - It reads age and years pro.
  - It fits an NFL overall formula, so the game's overall is within ±2 of Madden's for 90% or more of
    players.
  - The site's exact shape is still being researched; see Research below.
- **Contracts:** generated, not scraped *(default)*: the terms of use of contract sites rule them out.
  - Pay comes from position, overall, age and experience: a market curve per position, in YAML.
  - Rookie deals follow the rookie wage scale by draft slot.
  - The league is seeded so every team starts under the cap, with a realistic spread of cap room.
- **The schedule:** generated from the NFL's own formula.
  - Six division games.
  - One AFC and one NFC division rotation.
  - Two same-place games in the conference.
  - A 17th game against the other conference.
  - The real 2026 schedule is used instead when a free machine-readable source exists.
- **Coaches:** generated names *(default)*, as for college staff.

## Rules (`data/config/leagues/nfl/football/`, built in N2a: docs/ENGINE.md, "League rules")

The snap engine is shared: one engine, with rules switched per league in YAML.

- **The clock:** a first down doesn't stop the clock. There is a two-minute warning in each half. A run out
  of bounds stops the clock only in the last 2:00 of the first half and the last 5:00 of the second. A
  10-second runoff applies.
- **Tries:** the PAT is snapped from the 15, and a 2-point try from the 2.
- **Kickoffs:** the dynamic kickoff, with its landing zone and the touchback at the 35 (the 2025 rule).
  Onside kicks must be declared.
- **Overtime:** a 10-minute period in the regular season, with ties allowed. Both teams get the ball
  unless the first possession's kicking team scores a safety (the 2025 rule). Playoff games
  continue until there is a winner.
- **Other:**
  - Hash marks: the engine resolves nothing by the hash, and only the pictures use the NFL's hashes, for
    both leagues. College keeps them as they are, so nothing in college changes.
  - Two feet in bounds on a catch (college: one).
  - A runner is down only when touched (college: when he goes down).
- **Calibration:** NFL per-team-game targets, from the real 2025 season, go in
  `data/config/leagues/nfl/game_targets.yaml`, with their own tuning. Accepting the work takes 1,000 games
  (CLAUDE.md).

## The NFL season

- **The calendar** runs on real dates: Thursday, Sunday and Monday games, with the week stored on each game
  rather than worked out from the date.
  - Weeks 1–18 hold 17 games each, plus one bye.
  - Wild Card, Divisional and Conference rounds follow, then the Super Bowl.
  - The trade deadline, free agency and the draft fall on their 2026–27 dates.
- **Standings:** divisions with ties. The NFL tiebreakers are applied in order: head-to-head, division
  record, common games, conference record, then strength of victory and strength of schedule.
- **Playoffs:** 7 teams per conference. The top seed gets a bye, and the bracket is reseeded each round.
- **Weekly news and awards:**
  - weekly power rankings;
  - MVP, OPOY, DPOY and the rookie awards;
  - All-Pro teams;
  - Super Bowl MVP;
  - NFL records.
- **Both leagues share one career date.** One loop runs both leagues' events in date order:
  - The college regular season and the NFL's overlap, Sep–Jan.
  - The NFL Draft in late April falls between the college season's end and the college rollover. It takes
    the drafted players.

## Building it (milestones; each ends with `just check`, commit, push, phone install)

Agents do the work in parallel where the pieces don't overlap. Only one heavy job runs at a time on this
8 GB Mac.

1. **N0, the league foundation** (one agent, first). It must keep every college result identical.
   - Save schema: `league` on teams and conferences; age and years pro on players; namespaced EA ids.
   - League-aware config loaders: `load_world(league)`, `load_football(league)`, the season config and the
     overall formula.
   - Every player-wide query is filtered by league: the rollover's `graduate`, `progress`, `balance` and
     `starter_levels`, plus team ratings and the "not FBS means FCS" fallbacks.
2. **N1, the NFL world.**
   - The Madden fetcher and importer, the NFL overall formula and the generated fallback.
   - Teams, divisions and colours.
   - The NFL team, roster and player pages: age, experience and contract columns.
3. **N2, NFL games and seasons.** These can be built at the same time as each other.
   - **Engine rules and calibration:**
     - per-league rules (clock, tries, kickoff, overtime with ties, hashes);
     - NFL coordinator tuning;
     - a 1,000-game acceptance run.
   - **Season:**
     - the NFL calendar and schedule formula, standings and tiebreakers;
     - the reseeded 14-team playoff and the Super Bowl;
     - the Scoreboard, Standings, Schedule and Playoff pages by league;
     - NFL awards and records.
4. **N3, the front office.** These can be built at the same time as each other.
   - **Contracts and the cap:** generation, cap tables, re-signing, the franchise tag, cuts and dead money.
   - **Player careers:** aging, progression, decline and retirement for pros.
   - **The draft to NFL teams:** draft order from the standings, tradeable picks, AI picks by need, rookie
     contracts, and undrafted free agents.
   - **Free agency:** AI bidding, with the user's offers.
   - **Trades:** a value model, AI accepting and proposing trades, and the trade deadline.
5. **N4, the NFL career.**
   - New-career NFL mode, and NFL jobs in Coach career.
   - The hot seat and goals with NFL inputs.
   - A league-aware menu.
   - NFL screens: Cap, Contracts, Free agency, Trades, Draft room.
   - The guide and changelog.
   - QoL across both leagues:
     - a league switcher on the browse pages;
     - the "your former players in the NFL" view;
     - draft-night news for your college players;
     - search across both leagues.

## What's built

### N0, the league foundation, and N1, the NFL world (21 Dec 2026)

- **Save schema v11** (`persistence/migrations.py`, step 11, self-contained):
  - `league` ('ncaa' by default, or 'nfl') on `team` and `conference`;
  - on `player`: `birth_date`, `years_pro` (null for college players; it is what marks a pro), `college`
    (as EA writes it) and `college_key` (that school's world team, when it is one);
  - EA ids unique per source (`ux_player_ea`: source, ea_id) and per league (`ux_team_ea`), because Madden's
    ids overlap College Football's. Old saves keep their column UNIQUE constraints (SQLite can't drop
    them without a table rebuild), which is harmless since they hold no NFL rows.
- **College football can't see the NFL** (`world/leagues.py`):
  - Every player-wide query in a college process adds `college_player()` (years_pro IS NULL). That covers:
    - the rollover (graduation, progression, starter levels, balance, freshmen, the player-state reset);
    - team ratings, recruiting's roster counts and walk-ons;
    - the portal, practice, season start and the injury list.
  - NFL teams have the level "NFL", so everything that picks FBS or FCS by level leaves them out.
  - `load_teams_info` (the career loop, polls, schedules and standings) lists college teams only.
  - NFL rows come after college ones: conference and team ids follow the college ones, and player ids
    start at 10,000,001. New college players are numbered after the highest college id, so a college
    career is byte-identical with or without the NFL in its world.
  - Tested:
    - a career's season and rollover give every college row the same with and without the NFL;
    - the rollover leaves every NFL row untouched;
    - the draft board lists no pros.
- **League-aware config:**
  - `data/config/leagues/nfl/`:
    - `teams.yaml` (2 conferences, 8 divisions, 32 teams with EA ids, colours and stadiums);
    - `roster.yaml` (53 active plus a 16-man practice squad; position floors);
    - `overall.yaml` and `profiles.yaml` (the fit);
    - `fit.yaml`, `generation.yaml` (ages, potential by age, traits, the generated league, depth);
    - `colleges.yaml` (Madden's spellings of college names).
  - `load_world("nfl")`, `load_overall("nfl")`, `load_profiles("nfl")` and `load_fit_settings(league=...)`
    are league-aware. College defaults are unchanged; the engine is untouched.
- **Fetching:** `cfbcoach fetch-ratings --game madden [--iteration …]` (`importers/madden_fetch.py`).
  - It reads each team's whole roster (`&team=<id>`) at one request a second, and pages through everything
    only when there are players on no team.
  - It caches under `data/raw/ea_madden27/<iteration>/`, never committed.
  - Run on 21 Dec:
    - week 14: 1,989 players, all on rosters, in 33 requests;
    - launch (`1-base`): 3,111 players, 1,240 of them free agents, in 64 requests.
- **The overall formula:** `cfbcoach fit-overall --league nfl` on week 14. 99.3% of 1,989 players are
  within 2 of Madden's (MAE 0.28; within 1, 96.9%). In the built world, launch free agents included, it is
  99.0% of 3,067. The weakest position is LS (70% of 33).
- **The world build** (`world/nfl.py`, `world/nfl_checks.py`; `cfbcoach build-world [--no-nfl]
  [--nfl-iteration …]`):
  - Madden's week-14 rosters, each player rated by the NFL formula, with his birth date, years pro and
    college. The college is linked for 2,990 of 3,067 players; the rest went to schools outside the world.
  - Launch free agents who are on no week-14 roster form the pool: 1,078 players, team NULL, status
    `free_agent`.
  - Generated depth players (young, ratings copied from Madden's at the position) fill each roster to the
    floors and 69 players.
  - Hidden potential and the development trait come from age (room to grow at 21, none past about 28)
    and how good he is.
  - `--generated`, or no Madden data cached, gives a generated league: 69 a team plus 150 free agents.
  - Checks:
    - 32 teams in 8 divisions of 4;
    - every roster between 69 and 90, meeting the floors;
    - 0 unmapped teams and positions;
    - the fit's 90% bar.
  - The world is 4.5 MB.
- **Pages:**
  - **Teams** has an FBS / FCS / NFL switch (`?level=nfl`), with the NFL in division cards and an AFC / NFC
    picker.
  - **An NFL team's page** has its division in the banner. Its roster shows Age, Exp (R for a rookie) and
    College in place of Class and Hometown; there is no Class filter or sort.
  - **A pro's page** shows his age, experience, birth date and Madden ratings, and links his college when
    it is a world team. Free agents read "NFL free agent".
  - **The header search** finds NFL teams by name and alias (chiefs, kc, niners, pats, bucs), ranking a
    college team first only on a tie ("miami").
  - Where a college page would show seasons or moves: "The NFL season arrives in a later update."
  - API: `/api/conferences?league=nfl`; NFL counts in `/api/world`; pro fields on rosters and players.
- **Not yet** (N2 onwards): NFL games, schedules, standings, contracts, aging of pros, the draft into NFL
  teams, free agency and trades. Pros are frozen as built.

### N2a, NFL game rules in the one snap engine (21 Dec 2026)

- **Per-league football:** `load_football(league)` and `engine/leagues.py football_for(league)`. The
  NFL's override files are in `data/config/leagues/nfl/football/` (`rules`, `special_teams`,
  `coordinators`, `tuning`), merged over college football's. College's files, and every college game,
  are unchanged.
- **Choosing the league:** a game between two NFL teams plays by the NFL's rules (`GameSetup.league`,
  or the teams' levels). `GameSetup.playoff` marks a game that must have a winner.
- **The rules:**
  - The clock runs on first downs. There is a two-minute warning in each half.
  - Out of bounds stops the clock only in the last 2:00 of the 1st half and the last 5:00 of the 2nd.
  - The 10-second runoff.
  - The PAT is from the 15 and the 2-point try from the 2.
  - The dynamic kickoff: short or out of bounds gives the ball at the 40. A ball that lands in the zone
    and rolls in is a touchback at the 20; one that lands in the end zone in the air is a touchback at
    the 35. There is no fair catch.
  - Onside kicks are declared.
  - Two feet in bounds, and a runner who falls untouched isn't down.
  - NFL overtime: a 10-minute period in the regular season, with a tie possible; 15-minute periods
    until a winner in the playoffs.
  - Hash marks are unchanged (docs/ENGINE.md, "League rules").
- **Ties:** `GameReport.winner` is None and the JSON `"winner"` is `null`.
  `GameResult(tie_allowed=True)` has `tied` and `outcome(team)`.
- **NFL coordinators:**
  - The clock: more of the play clock used.
  - The 4th-down chart and a field-goal threshold.
  - The NFL's 2-point chart.
  - Dynamic-kickoff aims: for the landing zone (a return) or deep (a touchback at the 35), by the
    coverage against the returner and the score late.
- **NFL tuning** makes up for Madden's rating scale. Against FBS starters, NFL starters rate
  10–13 points higher at route running and coverage, 6–7 at hands, RB vision and K leg, and about
  13 lower at QB decisions. Defensive composites are only 1–3 points higher.
- **Calibration:** `cfbcoach calibrate --league nfl --games N` (NFL-against-NFL games, 76% within a
  conference). The targets are `data/config/leagues/nfl/game_targets.yaml`, from the 2025 table below.
  The 1,000-game acceptance batch (seed 1, the generated-from-Madden world) is in band on every tuned
  stat:

| Stat | Sim | Band | Real 2025 |
|---|---|---|---|
| Points | 22.93 | 22–24 | 23.0 |
| Plays | 59.84 | 59.5–62 | 60.6 |
| Yards per play | 5.29 | 5.25–5.6 | 5.41 |
| Pass attempts | 32.32 | 31–33.5 | 32.1 |
| Completion % | 64.92 | 63–65.5 | 64.3 |
| Yards per attempt | 6.86 | 6.75–7.25 | 7.0 |
| Rushes (sacks apart) | 25.32 | 25–27.5 | 26.1 |
| Yards per rush | 4.32 | 4.3–4.7 | 4.51 |
| Sacks | 2.21 | 2.15–2.6 | 2.37 |
| Interceptions | 0.72 | 0.6–0.8 | 0.70 |
| Fumbles lost | 0.49 | 0.38–0.54 | 0.46 |
| Penalties | 6.37 | 5.9–6.9 | about 6.4 |
| 3rd-down conversion % | 38.51 | 38–41 | 39.5 |
| 4th-down attempts | 1.74 | 1.4–1.85 | 1.63 |
| 4th-down conversion % | 55.15 | 50–60 | 55 |
| Field goal attempts | 2.17 | 1.8–2.2 | 2.0 |
| Field goal % | 86.15 | 83.5–87.5 | 85.6 |
| Punts | 3.84 | 3.25–3.85 | 3.55 |
| Drives | 10.90 | 10.1–10.9 | 10.5 |
| Seconds per play | 30.08 | 29–30.4 | about 29.7 |
| Kicked try % (from the 15) | 94.69 | 94.5–97 | 95.9 |
| Kickoffs returned % | 74.61 | 70–78 | 74 |

  Game-level results, with bands in `game_targets.yaml` (`extras`). The sim columns are from 1,000
  games (seed 1) and 3,000 games (seed 2). The 2-point rate is also measured on 4,000 tries from the
  2, set up directly:

  | Stat | First pass | Now (1,000) | Now (3,000) | Band | Real 2025 |
  |---|---|---|---|---|---|
  | Margin standard deviation | 12.9 | 13.29 | 13.42 | 13.4–15 | 14.2 |
  | Home edge (points) | 1.4 | 2.17 | 2.07 | 1.6–2.8 | 2.2 |
  | Overtime | 8.2% | 6.2% | 5.6% | 4–6.5% | 5.1% |
  | Ties | 0.8% | 0.4% | 0.33% | 0–1% | |
  | 2-point conversion, in games | 54.7% | 53.0% | 52.5% | 42–50% | 46% |
  | 2-point conversion, 4,000 tries | | 49.9% | | 42–50% | 46% |

  Why the first pass's games were too close, and what changed:
  - **Rating gaps turned into too few points.**
    - The spread of team strength (each team's margin against an average opponent) was 3.4 points;
      the real NFL's is about 5. Each point of team rating was worth 1.2 points of margin, against
      2.3 in the college sim.
    - Madden's scale sits several points off College Football's (above), so every offense-against-
      defense comparison started off centre, where the engine's soft cap flattens differences.
    - Now NFL composites are moved onto the college scale and their spread widened (tuning.yaml
      `ratings`; docs/ENGINE.md). Team strength's spread is now 5.2 points, at 2.1 points a rating
      point.
  - **Trailing teams caught up in the 4th quarter.**
    - A 4th quarter's margin ran against the first three's (correlation -0.28).
    - Teams down 3 played for the tying field goal through the whole last two minutes, and leaders
      rested starters at college football's thresholds.
    - Now the NFL plays for a tying kick only in the last 40 seconds (`clock.kick_tie`), and rests
      starters only at a 28-point 4th-quarter lead. The correlation is -0.17.
  - **What is left:** each game's scoring is a little too steady. The margin left after team strength
    varies by 11.6 points (real about 12.3). The tuning that keeps drives and punts in band works
    against it, so the margin's spread is at the bottom of its band.
  - **The 2-point try:** an NFL try is now called as an ordinary down (`two_point.untimed`), not as a
    hurry-up play against prevent coverage. On 4,000 tries set up directly it converts 49.9%. In
    games it still converts about 53%, which is above its band. Why game tries do better than the
    set-up ones (about 0.16 tries a team-game, so 330 a 1,000-game batch) is not yet known.
- **Tests:** `tests/engine/test_engine_nfl.py` covers:
  - every rule above;
  - overtime possession, sudden death, the safety, the tie and playoff overtime;
  - NFL determinism: watched, instant, traced and replayed games are the same;
  - that the leagues don't share cached call tables;
  - an NFL golden game, `engine_golden_nfl.json`.

  The college golden game is unchanged.

### N2b, the NFL season alongside college every career (21 Dec 2026)

- **The calendar** (`data/config/leagues/nfl/calendar.yaml`, `defs/nfl_season.py`, `nfl/calendar.py`):
  real dates by rule (Labor Day anchors the season; 2026's opener is Wed 9 Sep by override). 2026:
  Week 18 on 9–10 Jan 2027, Wild Card 16–18 Jan, Divisional 23–24 Jan, Conference 31 Jan, Super Bowl
  LXI on Sun 14 Feb 2027 at SoFi Stadium (Super Bowl sites by year, then an assumed rotation). Also the
  trade deadline (10 Nov), the franchise tag window (17 Feb–3 Mar), free agency (11 Mar) and the draft
  (29 Apr–1 May 2027): calendar entries for N3. Every game keeps its week.
- **The schedule** (`nfl/schedule.py`): the real one when nflverse's `games.csv` has the season (the
  world build copies it into the world's meta, `nfl.schedules`, so the phone plays it too; else
  `data/raw/nflverse/games.csv`; abbreviations to team keys, `LA` → the Rams; results ignored;
  international games neutral, with their stadium). Otherwise the NFL's formula from last season's
  places (its standings, or roster ratings before the first): 6 division games, 4 against a
  same-conference division (3-year rotation), 4 against an other-conference division (4-year
  rotation), 2 same-place, and a 17th against a same-place team of a non-rotation other-conference
  division (the NFC hosts in even years). Every team plays 17 (8 or 9 at home), with one bye in weeks
  5–14; game days Thursday, Sunday and Monday (Thanksgiving's three, two Saturday games in Week 18).
  Deterministic for a seed (`nfl-schedule` stream). `season.yaml`'s `schedule` holds the rotations.
- **Playing the games** (`nfl/season.py`): the career loop (`career/loop.py`) runs the NFL's events
  (`nfl_games` game days, `nfl_all_pro`, `nfl_honors`) in date order with college football's, after
  a day's college games; they never stop an advance and touch nothing of college football's (their
  own tables and `nfl-…` random streams). Through the offseason Continue plays one NFL game day at a
  time once the portal is done; `next_season` plays what's left before the rollover. The engine plays
  them under the NFL's rules (`GameSetup(league="nfl", playoff=…)`: ties possible in the regular
  season); Quick results covers the NFL's regular season unless the user follows "NFL" (Settings),
  a quick overtime game ending tied now and then (`quick.tie_share_of_overtime`). Box scores, player
  lines and injuries (`nfl_player_state`, counted down by NFL week) are kept as for college.
- **Standings** (`nfl/standings.py`): W-L-T, a tie half a win; the NFL's division and wild-card
  procedures (head-to-head or sweep, division record, common games (min 4 for wild cards), conference
  record, strength of victory and of schedule, a coin toss from the `nfl-tiebreak` stream), restarting
  at step 1 when a group shrinks, and a division's tied clubs cut to its best first.
- **Playoffs** (`nfl/playoffs.py`): 7 a conference, only the top seed has a bye, reseeded after the
  Wild Card round, the conference championships and the Super Bowl at its neutral site. The champion
  is a `champion` row of kind `nfl` (college readers leave it out).
- **News, power rankings and awards:** a few headlines a week (upsets by the power rankings,
  blowouts, shootouts, ties, big games), clinches (division titles, playoff spots), the playoff field,
  each playoff result and the champion, in Home's new **NFL** news section (`season.yaml`'s `news`).
  Weekly power rankings (`nfl/power.py`: margin-capped ratings against the schedule, a roster prior
  early). The All-Pro teams after Week 18 and the MVP, OPOY, DPOY, OROY and DROY (with finalists) at
  NFL Honors (`nfl/awards.py`; production and overall within the position, team winning, a little
  story), and the Super Bowl MVP. NFL leaders with the NFL passer rating (14 attempts a team game).
- **Save schema v12:** `nfl_game`, `nfl_team_game_stat`, `nfl_player_game_stat`, `nfl_player_state`,
  `nfl_award`; each season's progress in `game_meta` (`nfl-<season>`).
- **Existing careers:** a save without NFL rows gains the NFL from the current base world when it
  loads (`nfl/upgrade.py`: conferences, teams, players and free agents, renumbered after the save's
  own rows), once; its season is scheduled if the date allows, else it starts next season and the
  scoreboard and news say so.
  The pros are the base world's as they are: a career met in 2029 gets them at the same ages, so birth
  dates and college years move with the career. Versions 1.37 to 1.39 left the birth dates behind;
  `right_years` puts such a career right when it opens (once: it compares each pro with the base world's
  by key, and never touches a rookie of the career's own).
  EA ids the save already uses are left blank on the NFL's rows: a save from before v11 still has its
  UNIQUE on the id alone, and Madden's ids overlap College Football's.
- **The rollover:** the NFL season is always finished first; NFL rosters carry over as they are
  (until N3: `nfl.season.new_season` was its hook).
- **API** (`api/nfl.py`): `GET /api/nfl/scoreboard`, `/standings`, `/playoffs`, `/teams/{key}`,
  `/games/{id}`, `/awards`, `/leaders`, `/around`; quick results list "NFL".
- **Pages:** NFL in the menu: Scores, Standings (divisions and power rankings), Playoffs (picture,
  bracket, champion, Super Bowl history) and Awards; NFL box scores on the college game page's
  report; an NFL team's page shows its season; Home's folded Around the NFL card; College / NFL
  switches on Scoreboard, Standings and Leaders.
- **Tests:** `tests/unit/test_nfl_season.py` (calendar, schedule import and formula, standings with
  ties and tiebreakers, seeding and reseeding, power, passer rating), `tests/career/test_nfl_season.py`
  (a whole season beside college, the same for a seed, quick results, old saves),
  `tests/career/test_nfl_api.py`, `tests/career/test_career_nfl.py` (college unchanged with the NFL
  season running), vitest in `lib/nfl.test.ts`, and `frontend/e2e/nflseason.mjs`.

### Watching the NFL, and a favourite team (21 Dec 2026)

- **Watch:** the coming game day's games live, and any game the engine played this season or last again
  (`nfl/watch.py`, `nfl/replays.py`, `live/kickoff.py`; docs/LIVE.md, "NFL games"). Watched, instant and
  replayed games are the same, and nothing else changes. No schema change: the setups are `bulk:` rows of
  `game_meta`.
- **Game of the week:** the week's two best teams by the power rankings going into it, less when they're far
  apart (`season.yaml`, `game_of_week`); first on the Scores page.
- **Favourite team** (`nfl/favorite.py`; Settings, `CareerSettings.nfl_team`): its last result and next game
  on Home's Around the NFL card, a star on its news, its games never quick results, and Sim to its next game.
- **Sim to the Super Bowl:** a date advance now reaches the Super Bowl while the NFL's season is on (it's
  after National Signing Day: `career.loop.last_stop`). The calendar shows it.
- **API:** `GET /api/nfl/scoreboard` adds `coming`, `game_of_week`, `favorite` and each game's `watch`;
  `/games/{id}` adds `watchable` and `watch_note`; `/around` adds `favorite`; `GET` and `PUT /api/nfl/favorite`.
- **Tests:** `tests/career/test_nfl_watch.py`, `tests/engine/test_live_nfl.py`, vitest in `lib/nfl.test.ts`,
  `lib/live/bug.test.ts` and `lib/live/draw.test.ts`, and `frontend/e2e/nflwatch.mjs`.

### N3, the front office (22 Dec 2026)

All 32 clubs are run by the AI (since N4 all but the user's, which he runs himself). Everything a club
does is an action the user shares (`nfl/office.py`): `office.propose(action)` answers with a `Verdict`
(whether, why not, the cap change, the dead money, the room after), `office.apply(action)` does it or
raises `Refused`. The AI's steps take `user`, a club they leave alone (N4b: `nfl/user.py`'s `user_club`).

- **Tunables:** all in `data/config/leagues/nfl/front_office.yaml` (`defs/nfl_front.py`).
- **Contracts** (`nfl/contracts.py`): yearly salaries, a signing bonus spread over up to five years,
  guarantees, the cap hit, dead money (a cut before June 1 counts at once, after it over two years; a trade
  leaves only the bonus; a cut in the season adds the salary already earned), restructures, the rookie scale
  by pick, minimum salaries by experience. No real contract is copied: every deal comes from per-position
  market curves by overall, age and experience.
- **The cap:** $301.2M in 2026, 7% more a year; the 51 biggest hits count until the final cutdown, then
  everyone; unused room carries over, up to a limit.
- **The front office** (`nfl/office.py`): the clubs' rosters, contracts, caps and picks in memory, loaded
  from and saved to the career; actions `Sign`, `ReSign`, `FranchiseTag`, `PickUpOption`, `Release`,
  `Restructure`, `Claim`, `PracticeSquad`, `Promote`, `InjuredReserve`, `Activate`, `Trade`.
- **Setup** (`nfl/setup.py`): the world build gives every pro a contract, every club its cap, dead money and
  three years of picks; a career that has none gets them when it loads (in the season, its rosters settled
  to 53, a practice squad and injured reserve).
- **The year** (`nfl/offseason.py`), in date order:
  - in the season: the final cutdown (12 days before week 1: 53 players, waivers, practice squads of 16),
    each week's moves (injured reserve, practice-squad call-ups, signings at thin positions) and the
    trade deadline;
  - in the spring: retirements, options and re-signings; the franchise tag; the league year and free
    agency on 11 March (five waves of bids by need, cap, age and winning); trades; the draft; undrafted free
    agents;
  - on 1 July: rookies report, a year of aging and growth, the cap put right, camp rosters.
- **Careers** (`nfl/careers.py`): growth toward potential by age and development trait, faster the further he
  is from it; decline by position (running backs early, quarterbacks and kickers late); each club develops
  its players better or worse, for some years at a time; every position's starters are held at the level the
  career began with, so ratings neither inflate nor collapse. Stars' retirements are in the news.
  Free agents nobody signs leave the game quietly, once the clubs have filled their camps on 1 July; only a
  club's player, or a star, is listed as retired.
- **One draft, two leagues** (`nfl/draft.py`, `history/draft.py`): the college game still decides who is
  drafted (its board's first 257); the NFL decides where and by whom: the reverse of the standings, playoff
  teams after by how far they went, traded picks, up to 32 compensatory picks, each pick by value and need,
  trades up on the night. `draft_pick` (college) and `nfl_pick` (NFL) hold the same picks. On 1 July the
  drafted players, and about 290 undrafted, become pros under the same player ids: `years_pro` 0, a birth
  date, their college kept, and their ratings on Madden's scale (a line per position, then the NFL's typical
  ratings plus most of what set the player apart). The college game is otherwise byte-identical to a world
  without the NFL.
- **Trades** (`nfl/trades.py`): picks by a draft chart, players by the years of play left on their deals less
  what they cost; the AI makes about 20 a year in the spring and 5 to 10 before the deadline.
  `evaluate_trade(office, offer)` answers a user's offer, with a reason when it is refused.
- **Save schema v13:** `nfl_contract`, `nfl_dead_money`, `nfl_cap`, `nfl_pick`, `nfl_transaction`,
  `nfl_slot` (practice squad and injured reserve), `nfl_season_stat`; the front office's progress in
  `game_meta` (`nfl-front`). A finished season's stats are summed and older game lines dropped, so a long
  career's save stays small. SQLite keeps the deleted rows' room, so a save or autosave first compacts the
  working database when a fifth of it is free (`persistence/database.py`'s `compact`; 0.4 s for 54 MB).
- **API** (`nfl/front_queries.py`, `api/nfl.py`): `GET /api/nfl/teams/{key}/books`,
  `/players/{id}/contract`, `/transactions`, `/free-agents`, `/draft`, `/former`.
- **Pages:** Moves, Free agents, Draft and Your players under NFL; the cap, contracts and picks on a club's
  page and a contract column on its roster; a pro's contract, NFL honours and seasons on his page; the
  college Draft and Alumni pages name the NFL clubs.
- **Health check:** `cfbcoach nfl-health --seasons 10` (`nfl/health.py`; `--quick` for the score model) plays
  a career and reports each year: legal clubs at five points of the year, cap use, ratings and ages by
  position, retirements, contracts, trades, the draft classes and parity.
- **Tests:** `tests/unit/test_nfl_contracts.py`, `tests/career/test_nfl_front.py`,
  `tests/career/test_career_nfl.py` (college unchanged; only players done with college turn pro), vitest, and
  `frontend/e2e/nflfront.mjs`.

### N4a, coaching an NFL club (22 Dec 2026)

`CareerMeta.league` ("ncaa", or "nfl") says where the user coaches. In the NFL `team` is his club's
key and `school` its name; `nfl/user.py` `user_club(conn, meta)` is his club's id, None while he is
out of work. The general manager's side (every front-office decision and its pages) is N4b.

**Starting.** `POST /api/career/new` takes `league`. `GET /api/career/nfl-clubs` lists the 32 by
division with rating, place, cap room, the real 2025 record and the owner's expected wins; `opening`
marks the few weak clubs a coach career may start at. `nfl/start.py`, `nfl/job.py` `start`.

**The season** (`career/pro_loop.py`, which `career/loop.py` `advance` hands over to). Both leagues'
events run in date order, exactly as for a college user; only the stops differ. Continue goes to the
morning of his next game, then plays that day and goes on to the next one; a week without his game is
played to its end. In the spring
it goes from one of the front offices' big days to the next, then to the draft's end. The phase in
`meta` is the NFL's (preseason until the Monday of week 1, postseason once the seeds are set,
offseason after the Super Bowl); code of college football's that asks for a phase gets its own from
`college_meta`. Every college program is an AI's. Sim to reaches the draft's last day.
`nfl/user_stops.py` `pending(conn, meta, day)` lists the front-office decisions the loop stops for,
each once, on its own day, before anything of that day.

**His games** (`nfl/club.py`, used by `nfl/season.py` and `nfl/watch.py`). The club has rows in the
same tables as a college program: `depth_chart`, `team_state` (practice), the game plan and playbooks.
After each roster day and before each game day the chart is tidied (`tidy_depth`): players no longer
active, or hurt, are out, and holes are filled from the automatic chart, or by a man who can fill in
(a back at fullback). Watched, instant and replayed games are the same; what he called is
kept in the game's setup row, so a replay follows it. His games keep the whole report
(`bulk:nfl-report:<season>:<id>`), never a quick result. `nfl/gameday.py` gives the scouting report
and the summary in the college pages' shapes.

**Coaching.** Playbooks, scheme fit, sliders and the depth chart are the college pages. Practice
focuses that only grow players are left out, because pros don't grow in practice. Coordinators
(`nfl/coaches.py`) are `staff` rows with status `nfl`, so college football never sees them.

**The job** (`nfl/job.py`, tuned in `data/config/leagues/nfl/coach.yaml`). The owner's expected wins
come from the roster's rating against the league's on July 1, his goals from its place among the 32.
The verdict comes the day after the regular season; a playoff club keeps its coach. The same day, in
coach mode, clubs that fell short of their rosters and colleges may make offers, open for 14 days; a
college coach hears from the NFL once his own season is over. `job.move` handles every move with the
NFL on either side: the season so far goes in his history, the old team gets a new head coach or an
AI, `meta` changes, and he starts there the next season. `CoachSeason.league` splits the history, and
the summary has a record for each league. What a season has to remember is in the `game_meta` row
`nfl-user` (`UserSeason`). No schema step: still v13.

**Pages.** `lib/league.ts` is the frontend's one place that asks which league. `nav.ts` has a menu for
each (NFL tabs: Home, Roster, Schedule, Front office, More), Home is `components/NflHome.tsx`
(`GET /api/nfl/home`), and the college-only pages' endpoints (recruiting, portal, money) answer 422.

### N4b, the user as general manager (22 Dec 2026)

A user who coaches in the NFL runs his club's front office. Every decision is an office action, so a
refusal is the same sentence wherever it is made. While he himself acts, `office.acting` is his club and a
few more rules hold for it; the AI's clubs, and his own while his assistant acts, play exactly as in N3:
with every switch on, the league is the AI-only league, table for table.

- **Tunables:** `data/config/leagues/nfl/gm.yaml` (`defs/nfl_gm.py`).
- **His state** (`nfl/gm.py`, the `nfl-gm` row of `game_meta`; no schema step): the assistant's switches and
  log, bids and how they went, waiver claims, the practice-squad and undrafted lists, trade offers. It
  belongs to one club: a new job (`job.move`, `gm.new_job`) starts it afresh, but for the switches, and the
  AI runs the club he left from that day on.
- **The steps** (`nfl/offseason.py`): `Seat.skip(area)` is the club a step leaves alone. In an area that is
  his, the assistant does the least the rules need when a deadline comes (cuts to 53, minimum players where a
  position would be empty, the cap put right, the picks he left), and it goes in the log and the news. The
  waiver wire clears the day after the cutdown (step `nfl_waivers`) only when he runs his own squad.
- **Stops** (`nfl/user_stops.py`): `pending(conn, meta, day)` gives the decisions due by a day, each with a
  key that names it for good. The career's loop stops once for each; running past one is always safe.
  After the draft one says when the picks' deals won't fit under the cap on July 1 (`gm.rookie_bill`).
- **Pages:** `/nfl/office` (what needs you, the cap for four years, needs, contracts, the assistant),
  `/nfl/market` (bids, results, signings, waivers, the practice squad), `/nfl/trades`, `/nfl/draft-room`. A
  player's sheet prices every move and quotes an offer as it is put together (`nfl/gm_views.py`,
  `nfl/gm_actions.py`, `nfl/gm_draft.py`; `api/nfl_gm.py`, `/api/nfl/gm/*`).
- **What a player wants** (`FrontOffice.wants`): a free agent his market, less the longer nobody signs him
  but never far under it, and only for one year; one of his own next year's market by his mood; more with
  less guaranteed. While the waves are on, good players hear every club's offer and answer when the wave
  signs; the page shows how many clubs are in and roughly how high.
- **Trades** (`nfl/trades.py`, `nfl/gm_trades.py`): priced against him. Need never lifts what he sends above
  its worth, many small pieces don't add up to a big one, and a man he has just signed has no value for 300
  days. "What would you want?" finds the cheapest packages that do. Clubs make him offers in the spring and
  before the deadline, each one they would accept themselves.
- **The draft room:** his scouts' grade is the view an AI club has (the board, seen a little differently by
  each), with ranges for overall and potential instead of the ratings. The college game still decides who is
  drafted, so he picks from those players only: near the end of the last round the board gets short, and
  whoever is left on it at the end has been taken by somebody.
- **Nothing to farm:** a player he let go doesn't come back that league year (minimum players may); a second
  tag in a row costs a fifth more and a tagged player isn't traded; next year's cap can't be loaded beyond
  what can be got out of (`sunk_most`).
- **Tests:** `tests/career/test_nfl_gm.py` with `tests/career/gm_player.py` (a user who answers every stop
  and tries plenty that should be refused, the club checked after each move), vitest, and
  `frontend/e2e/nflgm.mjs`; both halves of N4 through the career's own loop, and a change of jobs in the
  middle of the spring, in `tests/career/test_nfl_gm_career.py`. `POST /api/nfl/gm/test` (only with
  `CFBCOACH_TEST_HOOKS=1`) makes a career an NFL club's.

## Research (21 Dec 2026; sources in the research notes, summarised)

### Madden NFL 27 ratings
- **Where:** `https://www.ea.com/games/madden-nfl/ratings?iteration=<id>&page=N`. Each page is
  server-rendered `__NEXT_DATA__` holding 100 players, the same shape as the CFB page.
- **Iterations:** `1-base` (launch) and `madden-ratings-week-1` to `madden-ratings-week-14`. The latest
  iteration is the default.
- **Size:** week 14 has 1,989 players (55–70 per team, no free agents). The launch roster has 3,111 players,
  about 1,100 of them free agents.
- **Data paths:**
  - Players: `props.pageProps.ratingDetails.items[]`.
  - Divisions: `ratingsFilters.teamGroups`, 8 of them, with conference labels and EA team ids.
- **Per player:**
  - `id`, `firstName`, `lastName`, `birthdate`, `age`, `height`, `weight`, `college`, `jerseyNum`,
    `yearsPro`, `overallRating`, `archetype`, `team{id,label}`, `position{id}` (22 ids, including
    LEDG/REDG/SAM/MIKE/WILL as in CFB), `playerAbilities[]`;
  - `stats`: 53 attributes plus overall plus runningStyle, each `{value, diff}`. These are the same
    attribute names as CFB.
- **Not on the site:** contract, dev trait, draft slot and potential. These are generated.
- **What the game uses** *(default)*: the latest week's rosters for the teams, and the launch file's free
  agents as the first free-agent pool.

### The 2026 season
- **Schedule:** 18 weeks, 272 games. The opener is Wed 9 Sep (NE at SEA, the champions). Week 18 is 9–10 Jan
  2027. Byes fall in weeks 5–14.
- **Machine-readable schedule:** the open nflverse `games.csv`
  (github.com/nflverse/nfldata, data/games.csv) has every 2026 game: date, home/away, neutral site and
  division game.
  - The game imports it into `data/raw/nflverse/`, which is not committed, and ignores the real results.
  - Later seasons come from the formula.
- **The formula** (2026 pairings confirmed from the data):
  - 6 division games;
  - 4 against a same-conference division, on a 3-year rotation;
  - 4 against an other-conference division, on a 4-year rotation;
  - 2 same-place games;
  - a 17th game against a same-place team from the other conference, hosted by the NFC in even years.
- **Playoffs:** 14 teams. Division winners are seeds 1–4 and wild cards 5–7. Only seed 1 gets a bye, and the
  bracket is reseeded after the Wild Card round.
- **Playoff dates:** Wild Card 16–18 Jan, Divisional 23–24 Jan, Conference 31 Jan. **Super Bowl LXI: Sun 14
  Feb 2027, SoFi Stadium.**
- **Transactions:**
  - trade deadline 10 Nov 2026;
  - franchise tag window 17 Feb – 3 Mar;
  - free agency and the new league year 11 Mar 2027;
  - **Draft 29 Apr – 1 May 2027.**
- **Rosters:** 90 in the offseason, 53 after the cutdown (30 Aug), and a 17-man practice squad.
  48 players dress on game day.
- **Salary cap:** **$301.2M in 2026.** The game assumes +7% a year (about $322M in 2027), set in YAML.

### Rules (2026 NFL Rulebook)
- **Kickoff (the dynamic kickoff):**
  - The kick is from the 35. The coverage team lines up at the receiving 40; the receiving setup zone is
    its 30–35. The landing zone runs from the goal line to the 20.
  - A kick short of the landing zone or out of bounds puts the ball at the 40.
  - A kick that lands in the landing zone and then goes into the end zone is a touchback at the 20. A kick
    that lands in the end zone in the air is a touchback at the 35.
  - There is no fair catch. In 2025, 74% of kickoffs were returned.
- **Onside kicks:** declared in advance, at any time (2026).
- **Try:** the kick is from the 15 (95.9% in 2025); 2 points from the 2 (46%).
- **Overtime:**
  - Regular season: 10 minutes, both teams possess, 2 timeouts each, and a tie is possible.
  - Playoffs: 15-minute periods until there is a winner.
- **Clock:** first downs don't stop it. There is a two-minute warning in each half and a 10-second runoff.
  Out of bounds stops the clock only in the last 2:00 of the first half and the last 5:00 of the game.
- **Other rules:**
  - The hashes are 70'9" from each sideline (the engine already uses this).
  - A catch needs two feet in bounds.
  - An untouched runner who falls isn't down.
  - The tush push is legal.

### Calibration targets (2025 regular season, worked out from nflverse play-by-play)

| Stat | Value |
|---|---|
| Points per team-game | 23.0 |
| Plays | 60.6 (57% dropbacks) |
| Yards per play | 5.41 |
| Pass attempts | 32.1 |
| Completion % | 64.3 |
| Yards per attempt | 7.0 |
| Rushes | 26.1 |
| Yards per rush | 4.51 |
| Sacks | 2.37 |
| Interceptions | 0.70 |
| Fumbles lost | 0.46 |
| Penalties | about 6.4 |
| 3rd-down conversion | 39.5% |
| 4th-down attempts | 1.63 (55% converted) |
| Field goal attempts | 2.0 (85.6%) |
| Punts | 3.55 |
| Drives | 10.5 |
| Clock seconds per scrimmage play | about 29.7 |
| Home edge | +2.2 points |
| Overtime | 5.1% (1 tie) |
| Margin standard deviation | 14.2 |

### Contracts
- **Sources:** contract sites (OverTheCap, Spotrac) forbid scraping, so contracts are **generated** and
  stated as a share of the cap.
  - **Veteran pay per year:** the cap × the position's top share × f(overall) × an age factor.
  - **Position top shares:** QB 21%, EDGE 16.5%, WR 14%, DT 12.5%, CB 11%, OT 10%, C 9%, S 8%, RB and
    OG 7.5%, LB 7%, TE 6.3%, K 2.3%, P 1.4%, LS 0.6%.
  - **f(overall):** about 1.0 at 95, 0.5 at 85, 0.2 at 78, and the minimum below 72.
  - **Age factor:** about −10% a year after 30 (after 27 for running backs).
  - **Length and guarantees:** 1 year at the low end, about 3 years for big deals; about 49% guaranteed.
    The signing bonus is prorated over up to 5 years.
- **Rookie scale for 2026** (4 years, plus a 5th-year option in round 1):
  - per year: #1 $14.3M, #10 $7.7M, #32 $4.2M, #64 $1.97M, #100 $1.67M, #257 $1.125M;
  - a decay curve fitted through these points.
- **Minimum salaries:** $885K for a rookie, up to $1.3M for 7+ years.

### Coaches
- The 32 head coaches of 2026 are known from nflverse. **NFL coaches are generated, as college staff are**
  *(default)*.
