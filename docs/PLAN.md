# CFB Coach: an NCAA D-I football manager sim (plan)

## Context
The user wants a manager sim for NCAA Division I American football, in the style of their soccer sim, footsim
(`~/Developer/Soccer-Game`, read only, **never modify**). It should include:
- real ratings, found online;
- the real D-I structure;
- recruiting;
- the CFP in both its current 12-team format and the 24-team format starting in 2027;
- offense and defense playbooks and styles;
- watching full games or highlights;
- the other things a head coach looks after.

It must install on their iPhone the way footsim does. The code goes in `github.com/Cheath05/Football-Game`, cloned to `~/Developer/Football-Game`.
That repo is **public** and holds only a README on `main`.

## Decisions (user's answers marked ✔)
- ✔ **Name: CFB Coach.** The package is `cfbcoach`, the bundle id `com.alexbenton.cfbcoach.personal`, and the env vars `CFBCOACH_*`.
- ✔ **FCS:** about 125 schools are quick-sim opponents with a simulated 24-team FCS playoff; the user coaches FBS only.
  An FCS team is a strength rating plus a seeded lineup generated when it meets an FBS team (names stay stable within a season), so its rosters aren't stored.
- ✔ **Play calling:** the AI offensive and defensive coordinators call plays from the user's playbook and game plan.
  - While watching, the user can step in: call the next play, take over offense and/or defense, call a timeout, or change the plan.
  - "Ask me" prompts cover 4th downs and 2-point tries.
- ✔ **Workflow:** for each milestone, commit, push to `main`, add a `docs/PLAN.md` progress entry, and install on the phone.
  Then **stop for the user's play-test and go-ahead.**
- **Stack: the same as footsim**, so its phone pipeline carries over unchanged.
  - Backend: Python 3.13, FastAPI, SQLite (one file per save), with YAML config validated by frozen Pydantic models; uv, just, ruff, strict mypy and pytest.
  - Frontend: React 19, Vite, Mantine 9 and TanStack Router/Query, always dark, with the phone layout.
- **Ports:** game :8400, Vite :5400, e2e throwaway :8465 (it refuses :8400). The phone's loopback range is 47681–47730.
  - Add to `~/Developer/.claude/launch.json` and the dev-ports memory at M0.
- **Git:** EA data never enters git (`data/raw`, `data/worlds`, `saves` and `reports` are gitignored).
  - The Apple team id goes in a gitignored `ios/Config/Local.xcconfig`, as in AR-OS.
  - Code copied from footsim gets a provenance header and an entry in `docs/PROVENANCE.md`. It is copied, never imported.
- **Career:** it starts in summer 2026 on CFB 27 launch ratings.
  - The 2026 season has the 12-team CFP and conference title games; 2027 and later have the 24-team CFP and no Power Four title games. A setting can override this.
  - Two modes: *Classic* (any FBS school) and *Coach career* (start small, with job offers and a hot seat, and you can be fired).

## Data (checked live, 1 Dec 2026)
- **Ratings: EA SPORTS College Football 27.** EA's official ratings site server-renders 100 players a page in its `__NEXT_DATA__` JSON.
  - Launch ratings come from `https://www.ea.com/games/ea-sports-college-football/ratings?iteration=1-base&page=N`: 11,730 players over 118 pages.
    The latest is week 11, with 10,988 players.
  - **Per player:** team, conference, position (LEDG/REDG/SAM/MIKE/WILL…), height, weight, hometown and state, class year, redshirt status,
    jersey, overall, and **55 attributes**.
  - `ratingsFilters.teamGroups` lists every conference's teams with their EA ids.
  - The JSON API returns nothing for CFB, so `cfbcoach fetch-ratings [--iteration 1-base]` pages the site at one request a second or slower.
    It caches the raw JSON in `data/raw/ea_cfb27/<iteration>/`, so the world rebuilds offline.
  - A `--generated` world is the fallback, and also what the tests use.
- **Optional: CollegeFootballData.com.** The user requests a free key by email and puts it in an untracked `.env`.
  - It adds the **real 2026 schedules**, the **real class of 2027** (247 composite stars, positions, hometowns), venues and colors.
  - Without the key, these are generated.

## Structure and rules (YAML, keyed by season)
- **2026 FBS: 138 teams.**
  - Power Four: SEC 16, Big Ten 18, Big 12 16, ACC 17.
  - Group of Six: Pac-12 8, Mountain West 10, American 14, Sun Belt 14, MAC 13 and C-USA 10.
  - Independents: Notre Dame and UConn.
  - Power Four teams play 9 conference games; most Group of Six teams play 8.
  - Protected rivalries are in `world/rivalries.yaml`.
- **CFP 2026 (12 teams):**
  - **Field:** the 4 Power Four champions, the best Group of Six champion, and 7 at-large teams.
  - **Seeding:** straight by ranking. Automatic qualifiers below 12th take the bottom seeds, and Notre Dame is in if it ranks in the top 12.
  - **Bracket:** seeds 1–4 get byes, and seeds 5–12 play on campus. The quarterfinals are 1 v 8/9, 2 v 7/10, 3 v 6/11 and 4 v 5/12.
  - **Dates:** semifinals at the Orange (Jan 14) and Sugar (Jan 15), and the final in Las Vegas on Jan 25.
- **CFP 2027 onward (24 teams):**
  - **Field:** 4 Power Four champions, the best Group of Six team, and 19 at-large.
  - **Bracket:** seeds 1–8 get byes. Rounds 1 and 2 are played on campus (9 v 24 … 16 v 17).
  - **Dates:** quarterfinals on Dec 31 and Jan 1, semifinals on Jan 13–14, and the final in New Orleans.
  - **Calendar:** the regular season ends in late November, then an open week. Power Four title games end; Group of Six title games stay.
  - Details not yet announced are YAML assumptions, with notes.
- **NCAA rules:**
  - **Roster and money:** a 105-man roster, any number on scholarship. The revenue-share cap is about $21.58M (2026-27) and rises 4% in years 2 and 3.
  - **Eligibility (5-in-5, June 2026):** 5 seasons in 5 years, with no redshirts and no 4-game rule.
  - **Calendar:** one January portal window of about 10 days. Early signing is Dec 2–4, and National Signing Day is in February.
  - **Postseason:** 6 wins makes a team bowl eligible, and there are about 40 bowls.
  - **Game rules:**
    - 15-minute quarters, 40/25-second play clock, 3 timeouts per half.
    - The clock keeps running after a first down, except in the last 2:00 of each half. There is a two-minute timeout.
    - Overtime: possessions from the 25, a 2-point try is required in the 2nd overtime, and alternating 2-point plays from the 3rd.

## Match engine (`cfbcoach/engine/`)
**One snap engine for every FBS game, deterministic. Each play is resolved first, then animated.**
- **Play data** (YAML in `data/config/football/`):
  - positions and composite weights;
  - formations and personnel; fronts; coverages and zone landmarks;
  - routes; pass and run concepts; playbooks with situation weights;
  - concept-versus-coverage and scheme-versus-front modifiers;
  - special teams, penalties and the rules.
  - All of it compiles to plain tuples at load, so no Pydantic runs per snap.
- **Modules:**
  - `lineup.py` caches composites (attributes × weights, with numpy); fatigue scales them, and depth-chart rotation handles substitutions.
  - `coordinator.py` picks a situation bucket, then weights plays by playbook × game plan. A better coordinator samples more candidates and
    counters the tendencies it has seen this game. It also covers the 4th-down and 2-point charts, timeouts, tempo, kneel/spike and onside kicks.
  - `resolve_pass.py`:
    - each blocker–rusher pair has a pressure hazard, which gives the time to pressure;
    - the separation on up to 3 reads is route skill against the covering defender plus a modifier;
    - the QB's read decides the outcome: throw, sack, scramble or throwaway;
    - then complete, incomplete or interception.
  - `resolve_run.py`: box count and point-of-attack matchups give the yards before contact; vision decides cutbacks; option and RPO plays use a read.
  - `tackling.py`: tackles level by level, where broken tackles add yards (so explosive plays emerge naturally) and fumbles can happen.
    It names tacklers who could plausibly reach the spot.
  - Also: `resolve_special.py`, `penalties.py` (accept or decline by expected points), `injuries.py`, `rules.py`, `state.py` (`__slots__`), and
    `game.py` (next_decision, apply, snap, run, replay).
  - `report.py` holds one GameReport type: box score, player lines, drives and the compact play log. `fast.py` is the FCS score model.
- **Animation (`engine/choreo/`):** only for watched snaps, about 1 ms each.
  - Every player is aligned on the real hash and gets up to 6 timed waypoints by role:
    - routes;
    - man coverage trailing at the resolved separation;
    - zone drops that break on the throw;
    - blocks that engage;
    - the winning rusher arriving at the pressure time;
    - the ball carrier's cuts;
    - pursuit capped at each player's own speed, so nobody teleports.
  - The output is 10 Hz frames `[t, ball x,y,h, carrier, x0,y0 … x21,y21]` in yards.
- **Determinism:**
  - Seeds are keyed by content: `derive_seed(seed, "game", "2026-W05-michigan@ohio-state", purpose)`.
  - Draws use `random.Random` with only `.random()` and our own helpers, so golden values survive Python upgrades.
  - The animation has its own stream per snap, so **watched, instant and replay give the same result**, which a test checks.
- **Time budgets:**
  - ≤30 µs per snap, which is ≤5 ms per game.
  - A Saturday (about 80 FBS games plus FCS) in ≤0.4 s on the Mac and ≤0.7 s on the phone.
  - A full season in ≤15 s on the Mac.
  - Safety valve: a setting that sends conferences the user doesn't follow to the score model.
- **Calibration targets**, per FBS team per game (`calibration/game_targets.yaml`; real 2026 medians in brackets):

  | Stat | Target band (real) |
  |---|---|
  | Points | 25.5–28 (26.2) |
  | Plays | 66–69 (67.6) |
  | Yards per play | 5.25–5.6 (5.4) |
  | Pass attempts | about 30 |
  | Completion % | 60.5–63.5 (62) |
  | Yards per rush | 4.1–4.45 |
  | Sacks | 1.9–2.3 |
  | Giveaways | 1.1–1.4 |
  | Penalties | 5.8–6.8 |
  | 3rd-down conversion | 37–41% |
  | 4th-down attempts | about 1.9 |
  | Field goal % | 74–79% |
  | Seconds per play | about 26–27 |

  Also checked, though not tuned to: the margin's standard deviation about 15–16 points, home edge about 2.5–3 points,
  FBS beating FCS 92–95% of the time, and overtime in 4–6% of games.
  Tuning uses 200 seeded games and acceptance 1,000, one batch at a time in a pinned worktree (the footsim practice).

## Watching (adapts footsim's LiveSession and WebSocket)
- **Snap pacing:** huddle 2.0 s (0.6 s with no huddle), set 1.0 s, the play in real time, then the result for 1.2 s.
  - Touchdowns and turnovers hold for 3 s at any speed.
  - Speeds 1/2/4/8×: a full game takes about 28, 15, 10 or 8 minutes.
- **The call locks at "set"** and the play is resolved then. Commands are logged as `(snap_no, cmd)`.
- **Modes:**
  - *Full game.*
  - *Highlights:*
    - scoring plays and turnovers: touchdowns, turnovers, blocked kicks, safeties;
    - kicks: field goals of 40+ yards, misses;
    - big plays: passes of 20+ yards, runs of 15+, returns of 30+;
    - key downs: sacks on 3rd or 4th down, 4th-down tries, 2-point tries.

    Each play shows whole, from snap to whistle, with drive cards in between ("MICH 9 plays, 62 yds, 4:12 — FG").
    Optional *crunch time* switches to the full game for the last 3:00 of a one-score game.
  - *Scores only.*
  - *Instant result*, and spectating any game.
  - Nothing appears before the picture reaches it.
- **WebSocket `/api/games/{id}/live`:**
  - Server to client: `init`, `play`, `result`, `drive`, `decision` (with the suggested call), `sync`, `ack`, `end`.
  - Client to server: `pause`, `resume`, `speed`, `mode`, `skip`, `finish`, `call`, `use_suggested`, `caller`, `fourth`, `try`, `gameplan`, `timeout`, `depth`.
- **Phone viewer:**
  - The field runs vertically, with the offense attacking up, and the camera follows the ball.
  - A scorebug shows down and distance, ball on and timeout pips.
  - The play-call bottom sheet has "OC/DC suggests" top-3 picks, then formation chips and plays tagged RUN, PASS, RPO, PA, SCREEN or SHOT.
    On defense the picks are front, coverage and blitz.
  - Tabs: Box, Play-by-play, Drives, Depth, Plan. Substitutions use tap-to-pick, with 44 px targets.

## Management features
- **Playbooks** (they change choices, never ability, the footsim rule):
  - Offense: Air Raid, Spread RPO, Pro-Style, West Coast, Power I, Pistol, Flexbone Triple Option, Run-and-Shoot.
  - Defense: 4-3, 3-4, 4-2-5 Nickel, 3-3-5 Tite, 3-3-5 Stack, 4-4 Quarters, 46 Bear, 3-2-6 Dime.
  - Game-plan sliders: run/pass mix, tempo, deep shots, blitz rate, coverage shell (Cover 0/1/2/3/4/6), man against zone, press against off,
    and aggressiveness on 4th downs and 2-point tries.
  - Players and recruits show their scheme fit.
- **Roster:**
  - depth chart (with AI auto-fill);
  - roster and player pages, with the 105 limit and the 5-in-5 clock;
  - development, with offseason progression and a weekly practice focus;
  - injuries, morale and chemistry.
- **Staff:** OC, DC, special teams coordinator, position coaches, recruiting coordinator and strength coach, each hired, fired or poached,
  with their own scheme preferences. Plus the coaching carousel.
- **Recruiting** (adapted from footsim's college mode):
  - classes with stars and hidden potential, and the real 2027 class when CFBD data is present;
  - scouting, interest, visits, offers with NIL, commitments and flips;
  - early and regular signing days, state pipelines and a recruiting assistant.
- **Portal:** the January window, retention offers, and AI bidding against you.
- **Money:** revenue-share cap, NIL collective, facilities, staff salaries, ledger.
- **Season:**
  - non-conference scheduling;
  - simulated AP and Coaches polls and weekly committee rankings;
  - title games, bowl selection and both CFP formats;
  - the FCS playoff and a national scoreboard.
- **Career:**
  - awards (Heisman, position awards, All-Americans);
  - NFL Draft declarations;
  - the coach career: offers, hot seat, buyouts;
  - history, records and a Hall of fame;
  - a news inbox;
  - 3 save slots with autosave and backups.

## Save schema and config (outline)
- **`persistence/schema.py`** (money in USD cents, content keys, idempotent migrations from v1):
  - **Career and structure:** `game_meta` (CareerMeta JSON); `season`, `conference`, `membership`, `team`.
  - **Players and staff:** `person`; `player` (with `last_season` under 5-in-5, dev trait, hidden potential, EA id); `player_attr` (55); `player_state`;
    `depth_chart`, `team_scheme`; `staff`, `staff_history`.
  - **Games and rankings:** `game`, `team_game_stat`, `player_game_stat`, `player_season_stat`;
    `drive` (pruned at rollover except the user's); `play_log` and `game_setup` (for watch-again);
    `standing`, `poll`, `rating`, `postseason_entry`, `bowl`.
  - **Recruiting:** `recruit` (source: high school, portal or CFBD); `recruit_interest`, `recruit_offer`, `recruit_visit`.
  - **Money, history and news:** `finance`, `ledger`, `facility`; `award`, `all_team`, `draft_pick`, `team_season`, `record`, `hall_of_fame`; `news`.
- **`data/config/`:**
  - `world/` (conferences_2026, teams_fbs, teams_fcs, rivalries);
  - `postseason/` (cfp formats keyed by their first season, bowls, fcs_playoff);
  - `calendar/`, `rules/ncaa.yaml`, `football/*`;
  - recruiting, portal, program, staff, development, injuries, polls, awards;
  - `import_profiles/ea_cfb27.yaml`.

## Reuse from footsim (copy and adapt, never import)
- **Nearly verbatim** (under `backend/src/footsim/` unless noted):
  - `core/{rng,paths,build_info}.py`; `persistence/{saves,database}.py` and the migration pattern; `defs/{common,loader}.py`; `world/meta.py`;
    `api/{app,session,workers,sim}.py`; `phone/main.py`; `competitions/{bracket,standings,scheduling}.py`.
  - The iOS folder (`ios/`): `project.yml`, the Swift and `PythonHost` files, `scripts/*.sh` and `requirements-phone.txt`.
    The **pins stay identical**, so footsim's wheelhouse and support package copy over after a sha256 check, with no Rust rebuild.
  - The justfile, pyproject and lint settings.
  - Frontend: `theme.ts`, Layout/PhoneNav, `lib/device.ts`, `api/client.ts`; `match-viewer/{useLiveMatch,PlaybackControls,clock}`; `e2e/{target,smoke,phone}.mjs`.
- **Adapt:**
  - `match/live/session.py` and `api/live.py`;
  - `world/college/{recruiting,assistant,visits,program,roster,draft}.py`;
  - `world/season.py`'s after_day pipeline, which becomes `world/calendar.py`;
  - `people/development.py`, `calibration/engine_batch.py`, `importers/build_world.py`.
- **Rename** every Footsim name: cookie `cfbcoach_key`, the env vars, the port range, the world file `base-2026.sqlite`, localStorage keys.
  `assemble_bundle.sh` needs a `v*` tag.
- **Don't copy** footsim's Vite proxy, which strips `/api`.

## Milestones (each ends with commit, push, phone install, then stop for go-ahead)
1. **M0 Shell and phone:** clone the repo, then set up the tooling, `/api/health`, saves, the start page and CLAUDE.md, and the renamed iOS app. Tag v0.1.
   *Done when* `just check` passes, :8400 serves the game, and the app runs on the iPhone next to Footsim.
2. **M1 World:**
   - the EA importer, with team aliases;
   - position mapping (LEDG/REDG → EDGE, SAM/MIKE/WILL → LB);
   - the 5-in-5 last season worked out from class and redshirt;
   - generated walk-ons and long snappers up to the roster floor;
   - our overall formula fitted to EA's;
   - FCS ratings, and the `--generated` fallback;
   - team and roster pages.

   *Done when* there are 138 teams with the right conference sizes and 0 unmapped labels, every team has at least 70 rated players,
   our overall is within ±2 of EA's for 90% or more of players, and the world is ≤30 MB.
3. **M2 Engine:** the snap engine with the full rules, the core playbooks and AI coordinators. An exhibition screen gives an instant result, a box score and play-by-play.
   Also the calibration harness.
   *Done when* a 1,000-game batch is inside the bands, the determinism and golden tests pass, and a game takes ≤5 ms.
4. **M3 Season and career:**
   - schedules, real with CFBD or generated;
   - Continue and Sim-to, the dashboard and schedule;
   - standings with tiebreakers, polls and the scoreboard.

   *Done when* a season sims in ≤15 s on the Mac, and the phone benchmark and a world-health report are recorded.
5. **M4 Watch:** the live session, WebSocket, field view, play-call sheet, highlights, step-in calling, timeouts and 4th-down prompts.
   *Done when* watched, instant and replay match, the e2e live and phone checks pass, playback is smooth on the iPhone, and the play-render catalog has been reviewed.
6. **M5 Postseason:** conference title games, CFP rankings, the 12-team (2026) and 24-team (2027+) brackets, bowls, the FCS playoff, and the rollover with placeholder freshman classes.
   *Done when* the bracket tests match the published rules and a 3-season run completes.
7. **M6 Strategy and staff:** all 16 playbooks, game-plan sliders and scheme fit, depth chart AI, staff and the carousel, practice focus, injuries and morale.
8. **M7 Recruiting:** the full cycle, signing days, the recruiting assistant, and the real 2027 class.
9. **M8 Portal and money:** the portal window, revenue share and NIL, the budget and facilities.
10. **M9 Career and history:** the coach career (offers, hot seat, buyouts), NFL Draft, awards, records and Hall of fame. Then a 10-season world-health run and a save-size check, and polish.

## Risks
- **EA page changes or blocks:** keep the raw cache, a schema-checked parser and the generated fallback; never commit EA data.
- **Calibration:** the harness is ready from M2, and only one heavy batch runs at a time (8 GB Mac).
- **Phone speed:** cached composites, a benchmark from M3, and the fast-conference safety valve.
- **Animation looks wrong:** the resolver produces timelines players can physically reach, and there's a `cfbcoach render-play` catalog to review.
- **iOS wheels:** keep the same pins as footsim.
- **2027 CFP details not yet announced:** documented YAML assumptions, plus a settings override.

## Verification
- **Every milestone:** `just lint` and `just test`, including the determinism tests: the same seed gives the same game and season, and watched, instant and replay are identical.
- **Seasons:** `just sim-season --years 3` checks:
  - 138 FBS teams;
  - the 12-team bracket in 2026 and the 24-team bracket from 2027;
  - no Power Four title games from 2027;
  - bowl tie-ins, the 105 limit and the 5-in-5 roll-off.
- **Engine:** a calibration report against `game_targets.yaml`, plus the `cfbcoach bench` timings on the Mac and the phone.
- **Browser:** Playwright e2e on the throwaway :8465 server with a temporary saves folder. Start a career, watch a game full and as highlights,
  step in to call a play, then a phone-viewport pass with no sideways scroll.
- **Phone:** `just ios-sim`, then `just ios-phone` on the iPhone 17 Pro Max for the user's play-test.

## Progress

Each milestone adds an entry: the commit, what was done, what was tested, what remains, and the next task.

### M0 — Shell and phone app (done, 1 Dec 2026)
- **Commit:** `M0: shell and phone app` on `main`.
- **Versioning:** no version tag yet, so builds read `0.<commit count>`. `v1.0` gets tagged when careers become playable (M3).
- **Done:**
  - **Backend** (`cfbcoach`):
    - paths, a deterministic RNG (`random.Random`, draws only through `random()`, streams keyed by content) and build info;
    - `game.yaml` validation;
    - SQLite save slots with autosave, backups and integrity checks, plus the migration framework;
    - the API (`/api/health`, `/api/game`, `/api/world`, `/api/saves`, `/api/career`, load, delete, save) and the phone entry point (`LoopbackOnly`, works without a world);
    - `cfbcoach info`.
  - **Frontend:** the start page (hero, 3 career slots, the world card, the roadmap from `game.yaml` (removed once M9 was done), version tag) with the phone layout,
    the app shell (side menu, phone tab bar and More sheet, "Coming in Mx" placeholders), and Playwright smoke and phone checks.
  - **iOS:** footsim's Swift host app renamed: `com.alexbenton.cfbcoach.personal`, ports 47681–47730, `cfbcoach_key`, and the
    team id in the git-ignored `ios/Config/Local.xcconfig`. footsim's prebuilt Python packages are reused through `just ios-prebuilt`.
  - **Docs and memory:** README, CLAUDE.md, `docs/PROVENANCE.md`, the app icon (a college football), preview configs, and memory notes.
- **Tested:**
  - `just check`: ruff clean, strict mypy clean (21 files), **80 tests passed**, oxlint 0 warnings, frontend build OK.
  - e2e smoke and phone runs pass on a throwaway :8465 server.
  - Simulator (iPhone 17 Pro Max): **BUILD SUCCEEDED**, the embedded server answers `/api/health` on 47681, and the start page renders.
  - **iPhone 17 Pro Max:** built and signed for the team (wildcard team profile), installed with `devicectl` next to Footsim,
    and launched. 25 seconds of console output showed no Python start-up errors.
- **Notes for later:**
  - The JS bundle is 548 kB (mostly Mantine), so code-split when pages grow.
  - `frontend/src/lib/career.ts` guesses the save-meta field names (`school`, `abbr`, `coach`, `season`, `record`, `game_date`).
    M3's CareerMeta should use them.
  - The nav items' milestones live in `frontend/src/nav.ts`.
- **Next task: M1, the world.**
  - `cfbcoach fetch-ratings`: EA CFB 27 pages (`?iteration=1-base&page=N`), cached in `data/raw/ea_cfb27/`.
  - `data/config/structure/2026.yaml`: 138 FBS teams plus the FCS list.
  - Position and attribute mapping, and the overall fit.
  - `cfbcoach build-world` writing `data/worlds/base-2026.sqlite` plus a report.
  - The team and roster pages.
- **Play-test:** the iPhone app, or `just play` (http://127.0.0.1:8400).

### M1 — The world (done, 2 Dec 2026)
- **Commit:** `M1: the world` on `main`.
- **Done:**
  - **Data:** `cfbcoach fetch-ratings` reads EA's CFB 27 ratings site (100 players a page from `__NEXT_DATA__`, one request a second,
    resumable) into the git-ignored `data/raw/ea_cfb27/1-base/`: 11,730 launch-rating players.
  - **Shared definitions:** 53 attributes (`domain/attributes.py`); 16 positions with EA's mapped onto them (`domain/positions.py`);
    schema v2 (season, conference, team, membership, player, player_attr) with a v1→v2 migration; the world YAML models with
    cross-checks (`defs/world.py`); team ratings from a base lineup (`world/team_ratings.py`).
  - **Teams:** `data/config/world/`:
    - 138 FBS teams in the 2026 alignment (EA ids, colors, stadiums, prestige);
    - 128 FCS teams in 14 conferences, each with a strength rating;
    - the roster rules (105 max, 85 min, floors per position, the rating lineup).
  - **Importer and fit:**
    - `importers/ea_cfb.py` validates every player.
    - `ratings/fit.py` fits **our overall formula: a few "styles" per position** (like EA's archetypes; a player's overall is his best
      style's). It lands within ±2 of EA's for **99.8%** of players (MAE 0.18). The long snapper has a hand-made formula.
  - **Eligibility:** `world/eligibility.py`, the 5-in-5 rule: years in the program from class plus an earlier redshirt; last season = enrolled + 4.
  - **Generation:** `world/generate.py`, the walk-ons and long snappers EA lacks, each made to hit an exact overall, plus potential and dev traits
    (65/25/8/2%). `--generated` builds a whole world with no EA data (the tests use it).
  - **`cfbcoach build-world`:** writes `data/worlds/base-2026.sqlite` (3.1 MB, about 1.5 s): 12,155 players (11,727 EA, 428 generated),
    with rosters of 86–91. It reports to `data/reports/world-ea-1-base.md`.
  - **API:** `/api/conferences`, `/api/teams/{key}`, `/api/players/{id}` and an extended `/api/world`. They read the base world read-only when no
    career is loaded. Potential and dev traits stay hidden.
  - **Pages:** Teams (FBS and FCS, search, conference sections with OVR/OFF/DEF), team pages in the team's colors (rating tiles, roster by
    position with filters) and player pages (eligibility, 8 rating groups as bars). They work without a career, in a browse shell.
    The start page gained "Browse teams".
- **Acceptance (all PASS):** 138 FBS teams in the right conferences, 0 unmapped EA labels, the fewest EA players on a team is 84 (target 70),
  overall within ±2 for 99.8% (target 90%), the world is 3.1 MB (target ≤ 30 MB), and every roster is within 85–105 with its floors.
- **Tested:** `just check`: ruff and strict mypy clean (38 files), **200 tests passed**, oxlint clean, build OK. e2e smoke and phone pass
  on the real world (/world → Miami → Darian Mensah) on a throwaway :8465 server.
- **Phone:** the app bundles the world (3 MB). In the simulator it starts, says the world is built and browses Teams from the
  bundled world. It is built, signed and installed on the iPhone 17 Pro Max.
- **Known gaps:**
  - EA's page sort isn't stable, so 3 players showed up twice and about 3 were missed. Fetching per team would get them all.
  - TE is the weakest fit (98.5% within ±2), because EA sends `release` as 0.
  - FCS prestige is derived from the FCS rating.
  - The JS bundle is about 590 kB.
- **Next task: M2, the game engine** (suggested effort: Max): the snap resolver with the full rules, core playbooks, AI coordinators,
  an exhibition screen with box score and play-by-play, and the calibration harness against `game_targets.yaml`.

### M2–M9 — Engine, seasons, watching, postseason, management, recruiting, money, career (built 2–8 Dec 2026)
The user asked for M2–M9 back to back without stopping for go-aheads ("continue to go through the M phases without
asking"), with phone installs paused until asked. So these milestones were built by parallel agents and landed as
checkpoint commits (`b515278`, `3e2654c`, then this one) rather than one commit each.
- **M2 Engine** (`engine/`, `docs/ENGINE.md`):
  - A deterministic snap engine with the full NCAA rules (clock, timeouts, two-minute timeout, overtime with
    required twos), pass and run resolvers, tackling, special teams, simplified penalties and injuries.
  - AI coordinators, and an exhibition page with box score, drives and play-by-play.
  - Calibration (`cfbcoach calibrate`, 1,000 games): all 13 stats in band. Points 26.1, plays 67.3, YPP 5.56,
    completion 61.9%, 3rd-down 37.9%, overtime 4.8% (a tied team kneels late to play for it).
  - Speed: about 5 ms a game.
- **M3 Season and career** (`season/`, `career/`, `docs/SEASON.md`): schedules, Continue / Sim-to, the dashboard,
  schedule, standings with tiebreakers, AP/Coaches polls and committee rankings, the scoreboard and news.
  A regular season takes 12–14 s on this Mac.
- **M4 Watching** (`live/`, `engine/choreo/`, `docs/LIVE.md`):
  - the WebSocket live session and the canvas viewer: full, highlights and scores modes;
  - play calling on offense and defense, 4th-down and try prompts, timeouts and the game-plan tab;
  - watch again for every user game.

  Watched, instant and replay give identical results.
- **M5 Postseason** (`postseason/`):
  - Conference title games: all of them in 2026, Group of Six only from 2027.
  - The 12-team CFP in 2026 and the 24-team CFP from 2027, both with tests against the published rules.
  - Bowls with tie-ins, the FCS playoff, and the rollover.
- **M6 Strategy and staff:**
  - all 16 playbooks (`cfbcoach calibrate --by-playbook`), game-plan sliders and scheme fit;
  - the depth chart AI, staff and the carousel, practice focus, and development with a scoring `balance`.
- **M7 Recruiting** (`recruiting/`):
  - prospects, interest, the board, scouting, contacts, visits and offers;
  - signing days, the recruiting assistant, and AI programs. Class points follow prestige at r = 0.92.

  It costs about 3.5 s a season.
- **M8 Portal and money** (`money/`, `career/portal.py`):
  - the January portal with retention offers and AI bidding (about 13% of rosters enter);
  - the revenue-share cap, the NIL collective, the budget, facilities, the ledger, and universities covering deficits.
- **M9 Career and history** (`history/`, `career/coach.py`):
  - awards (the Heisman vote, 15 national awards, All-America and all-conference teams, the watch list), and the
    NFL Draft (257 picks with declarations);
  - records (game, season and career, for FBS and the program) and the Hall of Fame;
  - the coach career: reputation, contract, hot seat, firing with buyout, and offers.
  - The rollover prunes old reports, news, ledgers and recruiting detail.
- **Schema:** v8 (v3 M3, v4 history of seasons, v5 management, v6 money, v7 recruiting, v8 honours), each with
  an idempotent migration and a test.
- **Health run** (`cfbcoach sim-season --seasons 10`, report `data/reports/health-10.md`):
  - talent by tier holds steady over 10 seasons;
  - 25.6–27.0 points a team-game;
  - 8 different champions in 10;
  - every regular season under 15 s.
- **Phone:** the 3e2654c build crashed at start (the bundle left out `importers/`, which the game now imports). Now
  the bundle keeps it, and `assemble_bundle.sh` imports every bundled module on the Mac before building.
- **Known gaps:**
  - Plays of 20+ yards run about 3.7 a team-game against about 5 real.
  - Penalties are simplified.
  - Home edge is 2.45 points, and FBS beats FCS 96.5% of the time; both are just outside their expected ranges.
  - The phone timings haven't been measured.

### N0/N1 — The NFL's foundation and world (built 21 Dec 2026)
The NFL joins the world as a second league (`docs/NFL.md`, "What's built").
- **Schema v11:**
  - `league` on teams and conferences;
  - birth date, years pro and college on players;
  - EA ids unique per source and league.
- **College football can't see the NFL:**
  - every college process keeps to `college_player()`;
  - NFL teams have the level "NFL";
  - NFL ids come after college ones;
  - a career's college season and rollover are byte-identical with or without the NFL (tested).
- **Madden NFL 27:**
  - `fetch-ratings --game madden` (week 14 plus the launch file's free agents);
  - an NFL overall formula: 99.3% within 2 of Madden's;
  - 32 teams in 8 divisions, filled to 69 with depth players, plus 1,078 free agents;
  - a generated fallback.
- **Pages:**
  - Teams' FBS / FCS / NFL switch;
  - NFL rosters with Age, Exp and College;
  - pro pages linking their college;
  - the search finds NFL teams (chiefs, niners).
- **Not yet:** NFL games, seasons, contracts and the front office (N2–N4).

### N2 — The NFL season (built 21 Dec 2026)
The NFL plays alongside college football in every career (`docs/NFL.md`, "What's built", N2a and N2b).
- **NFL rules in the shared engine** (`docs/ENGINE.md`, "League rules"), calibrated over 1,000 games; college results unchanged.
- **Season:** the real 2026 schedule (then the NFL's formula), ties, tiebreakers, the 14-team reseeded playoffs, the Super Bowl,
  awards, news and power rankings. Schema v12. Continue is about 17% slower in a game week.
- **Existing careers** gain the NFL when opened (checked with careers made by version 1.11).
- **Watching (1.38):** NFL games live and again, a favourite NFL team, Sim to the Super Bowl (`docs/LIVE.md`).
- **Not yet:** an NFL career (N4).

### N3 — The NFL front office (built 22 Dec 2026)
All 32 NFL teams are run all year by the AI, since N4 all but the user's (`docs/NFL.md`, "What's built", N3): contracts and the salary cap, rosters and practice
squads, aging and retirement, re-signings, the franchise tag, free agency, trades and one draft shared with college football.
Every decision is an action (`nfl/office.py`) the user's NFL team shares (N4). Schema v13; existing careers gain it when opened.
