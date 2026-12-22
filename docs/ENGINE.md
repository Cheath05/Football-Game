# The game engine (M2): design and contracts

This is the contract that the engine, the exhibition screen, the season loop (M3) and the viewer (M4)
build against. The plan's "Match engine" section in `docs/PLAN.md` is the background; this file is the
working spec. Change a contract here first, then the code.

## Principles

- **One snap engine for every game an FBS team plays.** FCS against FCS uses the score model (`engine/fast.py`).
- **Resolve first, animate later.** A snap is decided from ratings, the calls and the dice. M4's
  choreographer draws its picture afterwards from its own stream, so watching never changes a result.
- **Deterministic.** Randomness only through `cfbcoach.core.rng` (draws only through `random()` and the
  helpers there). A game has two streams, both keyed by content:
  - `derive_random(seed, "game", key, "play")`: everything that decides how a snap goes;
  - `derive_random(seed, "game", key, "call")`: the coordinators' choices.

  The AI always draws its call, even when the user overrides it (M4), so the call stream stays in
  step. The same seed, setup and commands give the same game: instant, watched or replayed.
- **Tactics change choices, never ability.** Playbooks, game plans and coordinators change what is
  called and the risks taken. Ratings decide how a call goes.
  - Home field and a coordinator's rating are the only non-player edges.
  - Home field is crowd noise (false starts, a small read penalty for the visiting QB).
  - A coordinator's rating is how well he picks calls and spots tendencies.
- **Tunable numbers live in YAML** (`data/config/football/`). They compile to plain tuples and dicts when
  they load, so no Pydantic runs per snap.
- **Fast.** Aim for ≤30 µs a snap and ≤5 ms a game on the Mac (about 1.75× slower on the phone).
  - Per-player composites are computed once per game from the few attributes each one uses.
  - No per-snap object churn: `__slots__` state, local-variable caching, and lookups indexed by small ints.

## Package layout (`backend/src/cfbcoach/engine/`)

| Module | What |
|---|---|
| `__init__.py` | the public API below |
| `config.py` | Pydantic models for `data/config/football/*.yaml`, `load_football()`, and the compiled plain-data form |
| `inputs.py` | `TeamInput`, `PlayerInput`, `GamePlan`, `GameSetup` (plain frozen dataclasses) |
| `load.py` | builds a `TeamInput` from a save or world database: roster, depth chart, playbooks, plan; FCS teams get a generated lineup |
| `fcs.py` | generated FCS lineups from `team.fcs_rating`, seeded by `(season, team key)` so names stay stable in a season |
| `lineup.py` | the depth chart, the personnel on the field per formation, rotation shares, and composites |
| `state.py` | `GameState` (`__slots__`) |
| `coordinator.py` | offensive and defensive play calling, 4th-down and 2-point charts, tempo, timeouts, kneel and spike, onside kicks |
| `resolve_pass.py`, `resolve_run.py`, `resolve_special.py`, `tackling.py`, `penalties.py`, `injuries.py` | the snap |
| `rules.py` | the clock, downs, scoring, tries, kickoffs, the two-minute timeout, overtime |
| `game.py` | `Game`: `next_decision()`, `apply(command)`, `snap()`, `run()` |
| `report.py` | `GameReport`: the box score, player lines, drives, scoring and the play log, plus play text |
| `fast.py` | the score model for FCS against FCS (and the M3 safety valve) |

The calibration harness is in `backend/src/cfbcoach/calibration/`. Its targets are in
`data/config/calibration/game_targets.yaml`.

## Public API (`cfbcoach.engine`)

```python
def play_game(setup: GameSetup) -> GameReport: ...
def play_exhibition(conn: Connection, home: str, away: str, *, seed: int, neutral: bool = False,
                    playbooks: dict[str, str] | None = None) -> GameReport: ...
def playbook_catalog() -> dict[str, list[dict[str, str]]]: ...
```

- **`play_game`** runs a game from its setup.
- **`play_exhibition`** plays one game between any two teams in a world or save database, FBS or FCS.
  - The teams are given by key; the season comes from the database.
  - Teams with no stored roster (FCS) get their generated lineup.
  - Raises `ValueError` for an unknown team or the same team twice.
  - `playbooks` can set `"home_offense"`, `"home_defense"`, `"away_offense"` and `"away_defense"` (playbook keys).
  - The game's key is `f"exh-{season}-{away}@{home}"` (`vs` instead of `@` when neutral).
- **`playbook_catalog`** returns `{"offense": [{"key", "name", "summary"}], "defense": [...]}`.

For M3's season loop (also from `cfbcoach.engine`):

```python
def load_teams(conn: Connection, keys: Iterable[str], *, season: int,
               unavailable: frozenset[int] | set[int] = frozenset(),
               playbooks: Mapping[str, tuple[str | None, str | None]] | None = None,
               ) -> dict[str, TeamInput]: ...
@dataclass(frozen=True)
class GameSetup:  # GameSetup(home, away, key, seed, neutral)
    home: TeamInput; away: TeamInput; key: str; seed: int
    neutral: bool = False; season: int = 0   # season is reported with the result
def play_fast(home_key: str, away_key: str, *, home_rating: float, away_rating: float,
              key: str, seed: int, neutral: bool = False) -> FastResult: ...
@dataclass(frozen=True)
class FastResult:
    home_key: str; away_key: str; home: int; away: int; overtimes: int
    periods: tuple[tuple[int, ...], tuple[int, ...]]   # (home, away): Q1..Q4, then one per OT
```

- **`load_teams`** loads any number of teams in two queries (the teams, then all their players with
  their ratings): about 0.07 s for the 138 FBS teams and 0.09 s for all 266 on the Mac.
  - `unavailable` player ids (the injured) are left out of the lineups.
  - `playbooks` maps a team's key to its (offense, defense) keys; a team left out, or `None`, gets the AI's
    choice (the best roster fit, nudged by the team's key: `data/config/football/playbook_fit.yaml`).
  - FCS keys get their generated lineup (ids below 0). The first time a season's FCS lineups are made costs
    about 13 ms a team; they are kept for the rest of the process.
  - `ValueError` for an unknown team or playbook.
- **`play_fast`** is the score model for FCS against FCS (`team.fcs_rating` for the ratings). No ties.
- `play_exhibition` is a thin wrapper over `load_teams` and `play_game`.

`GameReport.to_json()` returns the JSON below. The exhibition API returns exactly that.

## Rules (NCAA 2026, `data/config/football/rules.yaml`)

- **Clock and timeouts:**
  - 4 × 15-minute quarters; a 40-second play clock (25 after administrative stoppages).
  - 3 timeouts a half.
  - A **two-minute timeout** at 2:00 of each half.
- **When the clock stops:**
  - A first down no longer stops the clock, except in the last 2:00 of each half.
  - It stops for an incomplete pass, a score, a change of possession, a penalty and a timeout.
  - Out of bounds stops it until the ball is ready for play, and until the snap in the last 2:00 of a half.
- **Kickoffs:**
  - From the kicking team's 35.
  - A touchback, or a fair catch inside the 25, puts the ball on the 25.
  - Onside kicks are possible.
- **Punts:** a touchback goes to the 20. Punts can be fair caught, returned or blocked.
- **Tries:** after a TD, a kick (snapped from the 3) or a 2-point try from the 3.
  The defense can return a turnover on a try for 2 points.
- **Safety:** 2 points, then a free kick from the 20.
- **Overtime:**
  - Each team gets a possession from the opponent's 25, in alternating order.
  - From the 2nd overtime, a touchdown must be followed by a 2-point try.
  - From the 3rd overtime, the teams alternate single 2-point plays from the 3.
  - No ties.
- **Penalties:** accepted or declined by expected points. Enforcement handles half the distance to the goal and automatic first downs.

## League rules (one engine, each league's YAML)

There is one snap engine. A league changes its rules, special teams, coordinators' charts and tuning
in YAML, never in code paths of its own.

- **Loading:** `load_football(league="ncaa")` (engine/config.py), or `football_for(league)`
  (engine/leagues.py), returns the compiled definitions, cached per config folder and league.
  - College football is `data/config/football/`, unchanged.
  - The NFL is `data/config/leagues/nfl/football/`: `rules.yaml`, `special_teams.yaml`,
    `coordinators.yaml` and `tuning.yaml`, deep-merged over the college files (mappings key by key, lists
    replaced). `penalties.yaml` and `injuries.yaml` may be overridden the same way. Any other file name
    there is an error. Plays, formations, playbooks and composites are shared.
  - An unknown league is a `ValueError`.
- **Which league a game uses:** `GameSetup.league` ("ncaa", "nfl", or None). None takes it from the
  teams' levels: "nfl" when both are NFL teams, college football when neither is, and a `ValueError` for
  an NFL team against a college one. `Game(setup, football_for("nfl"))` also works.
- **`GameSetup.playoff`:** a game that must have a winner. `GameSetup.allow_tie` is `not playoff`, and a
  game can end level only when its rules have ties (`overtime.ties`, the NFL's) and the setup allows
  one.
- **The NFL's switches** (`rules.yaml`; college keeps the defaults in brackets):
  - `first_down_stops_late: false`: a first down never stops the clock (true: in the last 2:00 of a
    half).
  - `oob_until_snap: [120, 300]`: out of bounds stops the clock until the snap only in the last 2:00 of
    the 1st half and the last 5:00 of the 2nd; otherwise until the ready-for-play ([120, 120]).
  - `two_minute_name: "Two-minute warning"` ("Two-minute timeout"). The same stoppage, in each half and in
    a timed overtime period.
  - `runoff: 10`, `runoff_inside: 60`: an offensive foul before the snap that stops a running clock in
    the last minute of a half takes 10 seconds off it (0: none). The half can end on it.
  - `kick_try_spot: 85` (none) and `try_spot: 98` (97): the PAT is snapped from the 15 and the 2-point try
    from the 2.
  - `feet_in_bounds: 2` (1): a catch in the sideline zones needs both feet, a small logit penalty
    (`tuning.pass.catch.two_feet`).
  - `down_untouched: false` (true): a runner who stumbles untouched gets up and goes on now and then
    (`tuning.run.get_up`: a rate and up to so many yards).
  - `kickoff_out_of_bounds: 40`, `kickoff_touchback: 20`.
- **The dynamic kickoff** (`special_teams.yaml kickoff.style: dynamic`, with `kickoff.dynamic`):
  - From the 35. Where the ball comes down, measured from the receiving goal line, decides it: a
    `Landing` mean that moves with the kicker's leg, plus a normal spread.
  - Out of bounds, or short of the landing zone (goal line to the 20): the ball at the receiving 40.
  - Landing in the end zone in the air: a touchback at the 35, unless it's returned (`end_zone_return`).
  - Landing in the zone: returned. Now and then, landing within `roll_inside` yards of the goal line, it
    rolls into the end zone for a touchback at the 20 (`roll_in`). There is no fair catch.
  - The kicking team aims deep or for the zone (coordinators.yaml `kickoff`): for the zone more when its
    coverage beats the returner, and less when it leads late. The choice uses the snap's choice uniform,
    so it costs no draws.
  - Free kicks after a safety and onside kicks use the old kind of kick. Onside kicks are declared
    (`coordinators.onside.surprise: 0`).
- **NFL overtime** (`overtime.style: nfl`; `GameState.xt` is the overtime period, `st.ot` stays 0, so
  the clock runs as in regulation):
  - A new toss: the winner receives a kickoff.
  - Regular season: one 10-minute period, 2 timeouts each.
  - Both teams get the ball (`xt_had`). A first-possession touchdown doesn't end it, but a safety by
    the first possession's kicking team does. Once both have had it, the next score, or a change of
    possession with the score unequal, ends it.
  - If the period runs out, the game is over: tied, or won.
  - Playoffs: 15-minute periods, 3 timeouts a half, until there is a winner. The possession carries over
    from period to period.
  - The report's `overtimes` counts the periods played.
- **Ties:** `GameReport.winner` is None and `tied` is true. The JSON `"winner"` is `null`.
  `season.results.GameResult(tie_allowed=True)` can hold a level score, has `tied` and `outcome(team)`
  ("W", "L" or "T"), and its `winner` and `loser` raise on a tie. College results still refuse a level
  score.
- **Hash marks:** the engine resolves nothing by the hash. Only the choreographer's pictures place the
  ball between the hashes, at the NFL's 23.58 and 29.75 yards across (`choreo/scene.py HASHES`), for both
  leagues. College keeps them as they are, so its results and pictures don't change.
- **The NFL's rating scale** (`tuning.yaml ratings`, NFL only; `CompositeSpec` in lineup.py). Each
  composite of an NFL player becomes `value + offset + (stretch - 1) * (value - centre)`:
  - The **offset** moves an average NFL starter to where an average FBS starter sits.
    - Madden's scale is not College Football's: receivers' route running is 10–12 points higher,
      backs' vision and ball security 6–8, a kicker's leg 7, quarterbacks' decisions 13 lower,
      while the defenders are only 1–2 higher.
    - Left alone, every offense-against-defense comparison starts several points off centre, where
      `matchup_cap`'s soft cap flattens it. The better team's edge then counts for less.
  - The **stretch** (1.45 about the NFL starters' means, `centre`) is applied because NFL games
    turned rating gaps into points too weakly. The spread of team strength (each team's margin
    against an average opponent, fitted over a round robin) was 3.4 points against about 5 in the
    real NFL.
  - College football has no `ratings` section, and its composites are untouched.
- **NFL coordinator choices** (coordinators.yaml):
  - `clock.kick_tie: 40`: trailing by a field goal late, NFL offenses keep playing for the
    touchdown, and play for the tying kick only inside the last 40 seconds. College football plays
    for it across its whole `kick_window`.
  - `two_point.untimed: true`: a try is called as an ordinary down. College football calls it by
    the game clock, so a hurrying offense draws prevent coverage.
  - Garbage time (tuning `garbage`): NFL starters rest only at a 28-point lead in the 4th quarter.
- **Cached call tables** (coordinator.py) are keyed by the definitions as well, so one process can play
  both leagues: a college game is the same game before and after an NFL one.
- **NFL stat conventions** (in calibration only; the box score keeps the NCAA's): a sack is a pass play,
  so rushes are rush attempts minus sacks, and yards per rush leaves the sack yards out.

## Stat conventions (NCAA, which is what the calibration targets use)

- A **sack** is a rushing attempt for the QB with negative yards, both in the team totals and in the
  player's rushing line. It is also listed as sacks and sack yards taken. A **kneel** is a rush; a **scramble** is a rush.
- **Plays** = rushes + pass attempts. **Yards per play** = (rush yards + pass yards) / plays.
- A **spike** is an incomplete pass attempt.
- **Giveaways** = interceptions thrown + fumbles lost.
- **Possession** = the game seconds the offense had the ball.
- **Passer rating** is the NCAA efficiency formula.

## Calibration (`data/config/calibration/game_targets.yaml`)

Means per FBS team-game, in FBS-against-FBS games (the real 2026 median is in brackets):

| Stat | Target band (real) |
|---|---|
| Points | 25.5–28 (26.2) |
| Plays | 66–69 (67.6) |
| Yards per play | 5.25–5.6 (5.4) |
| Pass attempts | 28–32 |
| Completion % | 60.5–63.5 (62) |
| Yards per rush | 4.1–4.45 |
| Sacks | 1.9–2.3 |
| Giveaways | 1.1–1.4 |
| Penalties | 5.8–6.8 |
| 3rd-down conversion | 37–41% |
| 4th-down attempts | 1.6–2.2 |
| Field goal % | 74–79% |
| Seconds per play | 26–27.5 (game seconds / both teams' plays) |

Also reported, but not tuned to: the margin's standard deviation (about 15–16 points), the home edge
(2.5–3 points), FBS beating FCS (92–95%), and overtime (4–6% of games).

- **Matchups:** about 75% conference pairs and 25% random FBS pairs.
- **Sample sizes:** tuning uses 200 seeded games; accepting a milestone, 1,000.
- **The NFL:** `cfbcoach calibrate --league nfl --games N` plays NFL-against-NFL games from the world's
  NFL (76% within a conference) against `data/config/leagues/nfl/game_targets.yaml`. Those are the real
  2025 per-team-game rates, using NFL stat conventions. It writes `reports/calibration-nfl-<n>.md`. The
  acceptance table is in docs/NFL.md, "What's built".

## GameReport JSON (version 1)

```ts
type Side = 'home' | 'away'

interface GameReport {
  version: 1
  key: string                 // "exh-2026-michigan@ohio-state"
  seed: number
  season: number
  neutral: boolean
  home: TeamLine
  away: TeamLine
  overtimes: number           // 0 when it ended in regulation
  winner: Side                // no ties in college football
  team_stats: Record<Side, TeamStats>
  players: Record<Side, PlayerLines>
  scoring: ScoringPlay[]
  drives: Drive[]
  plays: Play[]
  injuries: Injury[]
}

interface TeamLine {
  key: string; school: string; nickname: string; abbr: string
  color_primary: string; color_secondary: string
  level: 'FBS' | 'FCS'
  score: number
  periods: number[]           // Q1..Q4, then one entry per overtime
  offense: string; defense: string   // playbook keys
}

interface TeamStats {
  first_downs: number; first_downs_rush: number; first_downs_pass: number; first_downs_penalty: number
  plays: number; total_yards: number; yards_per_play: number
  rush_att: number; rush_yds: number; rush_td: number
  pass_comp: number; pass_att: number; pass_yds: number; pass_td: number; pass_int: number
  sacked: number; sacked_yds: number
  third_conv: number; third_att: number; fourth_conv: number; fourth_att: number
  red_zone_att: number; red_zone_td: number
  penalties: number; penalty_yds: number
  fumbles: number; fumbles_lost: number; turnovers: number
  punts: number; punt_yds: number
  kick_returns: number; kick_return_yds: number; punt_returns: number; punt_return_yds: number
  fg_made: number; fg_att: number; xp_made: number; xp_att: number; two_made: number; two_att: number
  possession_seconds: number
}

interface PlayerRef { id: number; name: string; pos: string; jersey: number | null }

interface PlayerLines {
  passing: (PlayerRef & { comp: number; att: number; yds: number; td: number; int: number; sacked: number; long: number; rating: number })[]
  rushing: (PlayerRef & { car: number; yds: number; td: number; long: number; fum_lost: number })[]
  receiving: (PlayerRef & { rec: number; tgt: number; yds: number; td: number; long: number })[]
  defense: (PlayerRef & { tkl: number; solo: number; ast: number; tfl: number; sacks: number; int: number; pd: number; ff: number; fr: number; td: number })[]
  kicking: (PlayerRef & { fgm: number; fga: number; long: number; xpm: number; xpa: number; pts: number })[]
  punting: (PlayerRef & { punts: number; yds: number; long: number; in20: number; tb: number })[]
  returns: (PlayerRef & { kr: number; kr_yds: number; pr: number; pr_yds: number; long: number; td: number })[]
}

interface ScoringPlay {
  period: number              // 1-4, then 5 = OT1, 6 = OT2, ...
  clock: string | null        // "4:12": the clock when the score happened (after the play); null in overtime
  team: Side
  kind: 'TD' | 'FG' | 'SAFETY' | 'DEF_2PT' | 'TWO_PT'   // TWO_PT: a good 2-point play from the 3rd overtime
  text: string                // "Jalen Smith 12 yd pass to Kyle Doe (Mike Lee kick)"
  home: number; away: number  // the score after it, try included
}

interface Drive {
  n: number; team: Side; period: number
  start_clock: string | null; start: string   // "OSU 25"
  plays: number; yards: number; seconds: number
  result: 'TD' | 'FG' | 'MISSED_FG' | 'PUNT' | 'DOWNS' | 'INT' | 'FUMBLE' | 'SAFETY' | 'HALF' | 'GAME' | 'BLOCKED_KICK'
  points: number
}

interface Play {
  n: number; drive: number | null; period: number; clock: string | null
  offense: Side
  down: number | null; distance: number | null   // null on kicks and tries
  ball_on: string                                 // "MICH 34"
  yardline: number                                // 0-100 from the offense's own goal line
  kind: 'run' | 'pass' | 'sack' | 'scramble' | 'kneel' | 'spike' | 'punt' | 'kickoff' | 'onside' | 'fg' | 'xp' | 'two_point' | 'penalty' | 'timeout' | 'period_end'
  text: string                                    // "Jalen Smith pass complete to Kyle Doe for 12 yds to the MICH 46 (Tyler Brown)"
  yards: number
  home: number; away: number                      // the score after the play
  tags: string[]                                  // score, td, turnover, first_down, big, sack, fg, punt, penalty, fourth_down, two_point, safety, blocked, missed, injury
  call: { formation: string; play: string; front: string; coverage: string; blitz: string } | null   // display names
  ids: number[]                                   // player ids involved, main actor first
}

interface Injury {
  player: PlayerRef; team: Side; period: number; clock: string | null
  kind: string; weeks: number                     // weeks out; 0 = back next game
}
```

- A **`big`** play is a pass of 20+ yards, a run of 15+, or a return of 30+.
- **`score`** tags every play that changes the score: a TD, a made FG, a safety, a good try, a defensive 2.
- **`Play.clock`** is the clock at the snap.
- **`offense` on kicks** (kickoff, onside, punt, FG, try) is the kicking team. `yardline` is measured from its own goal line.
- **`drive`:**
  - Kickoffs have none.
  - Punts, FGs and tries belong to the kicking team's drive. A try isn't counted in its drive's plays or yards.
  - Timeouts and period ends take the drive in progress, else none.
- **`call`** holds display names ("Shotgun Trips Right", "Mesh", "4-3 Over", "Cover 3", "Fire Zone"). The command keys M4 sends come from `Game.next_decision()`.
- **M4** reads the same `plays` (plus the call and ids) to pick highlights and draw plays.
- **M3** stores team and player lines for every game, and the full report only for the user's games.

## Implementation notes (M2)

How the engine meets this contract, and what M3 and M4 build on.

- **Contract change:** `ScoringPlay.kind` gained `'TWO_PT'`, for a good single 2-point play from the 3rd
  overtime on (no other kind fits it). The exhibition page shows an unknown kind as itself.
- **Definitions** (`data/config/football/`): `rules`, `composites` (the depth chart, rotation and the
  composites every player has), `formations`, `plays`, `defense` (fronts, coverages, blitzes), `modifiers`
  (concept against coverage, scheme against front, the blitz, the quarterback's alignment), `special_teams`,
  `penalties`, `injuries`, `coordinators` (situations, sliders' tilts, the 4th-down and 2-point charts, tempo,
  the clock's decisions, expected points), `tuning` (the calibration knobs), `playbooks/{offense,defense}/`
  (one file per playbook: M6 adds its eight as files), `playbook_fit` (the AI's default playbooks), `fcs`
  (generated FCS lineups) and `fast` (the FCS score model). `load_football()` validates and cross-checks them
  all (a broken reference names itself) and compiles them to plain data.
- **The snap:** calls (with the game plan's tilts and the coordinators' counters) → personnel and rotation →
  a pre-snap foul, or the play (`resolve_run`, `resolve_pass`: rush rates and time to pressure, separation on
  up to three reads, the quarterback's progression and decision, the catch, tackling level by level) → a live
  foul taken or declined by expected points → the clock, downs, scores, statistics, an injury now and then.
- **Matchups saturate:** every rating comparison goes through `matchup.edge`, `cap x tanh(diff / cap)` with
  `tuning.yaml`'s `matchup_cap` (15): within FBS a point is nearly a point, but a mismatch of 30 counts like
  one of 15, so huge gaps give big wins, not absurd ones.
- **Garbage time:** a team leading by 35 in the 3rd quarter or 24 in the 4th rests its starters.
- **Game management** (`coordinator.py`; numbers in `coordinators.yaml` `fourth_down`, `clock`, `onside`;
  measured with `python -m cfbcoach.calibration.situations --games 200`, which steps seeded games
  and prints timeouts, kneels, spikes, the 4th-down chart, tries, onside kicks and comebacks by situation):
  - **Clock modes.** A trailing team hurries inside 4:30 when down one score, and `hurry_per_score`
    earlier for each extra score it needs (two: 8:30, three: 12:30; further behind is garbage time). A
    team leading in the 4th protects inside 5:30. In the last 2:00 of the 1st half the two-minute drill
    runs only when field-goal range is in reach (`reach_*`: yards to go against seconds and timeouts);
    otherwise the offense runs the half out and kneels (`half_kneel`) when nothing can come of it.
  - **Playing for the last kick.** Inside 2:00 of the 4th (40 s of the 1st half), with the ball where
    the kicker makes it `kick_p` of the time and a kick that ties or wins, the offense runs the clock
    (protect mode), lets it run to `kick_leave` seconds and calls its timeout (`kick_setup`), then kicks;
    with no timeouts it snaps the kick with a few seconds left; inside `kick_now` it kicks on any down.
    Each team's reliable spot (`GameState.kick_from`) is worked out from its kicker when the game starts.
  - **Spikes and the snap.** The spike is decided before the play clock runs (the runoff used to stop
    the clock first, so the old check never fired): with no timeouts, or after a first down when saving
    the last one. A spike comes `tempo.spike` seconds into the play clock, and a hurrying offense snaps
    before the half runs out when it can (`snap_used`); `play_clock_plan()` reports the same.
  - **Timeouts.** A hurrying offense stops the clock inside 1:15; a trailing defense inside 3:30 of the
    4th; at the end of the 1st half a defense whose opponent is running it out in its own half stops the
    clock to get the ball back (`half_defense*`); and a defense ices a kick that would tie or win in the
    last 30 s (`ice`; it changes nothing about the kick).
  - **4th down.** The chart (`go`, interpolated by field position, plus the aggressiveness slider) goes
    for it on about half of 4th-and-1s in the own 30s and nearly all between the 40s. Trailing late it
    scales with the scores needed: inside `late` x scores the go distance is at least `late_go`, and
    inside `desperate` x scores it always goes, unless a field goal ties, wins or leaves one score fewer
    (down 9-11 with `kick_first` left: kick, then onside).
  - **Onside kicks** trailing late, except one score down with two timeouts and more than 1:30 left
    (kick deep and trust the defense). **Two-point tries** from the chart by margin, from the 4th quarter.
  - **Hail Mary** in the last 6 s from the opponent's 45 to 25 (closer, an ordinary shot).
- **FCS lineups** are made at `team.fcs_rating` plus `fcs.yaml`'s `level` (14). M1's FCS ratings average 28
  below FBS teams'; at face value FBS teams won every game by about 50, against a real 92-95% by about 28.
  With the offset they win about 93.6% (900 games) by about 31. The team's own rating is unchanged everywhere
  else, and `play_fast` (FCS against FCS) needs no offset.
- **Home field** is crowd noise only: a visiting offense's false starts (x2.2), its quarterback's misreads,
  and its protection (the rush gets a jump on the snap count). That gives about 1.5-2.5 points.
- **Steppable game** (`engine.game.Game`): `next_decision()` returns `{"kind": "kickoff" | "play" |
  "fourth" | "try" | "none", "snap", "team", "period", "clock", "score", "timeouts", "down", "distance",
  "yardline", "ball_on", "suggested", "options", "offense": {"suggested", "top"}, "defense": {"suggested",
  "top"}}`. Offensive calls carry `play`, `formation` (keys), `play_name`, `formation_name` and `tag`;
  defensive calls `front`, `coverage`, `blitz` and their names. Commands (plain dicts, logged in
  `Game.commands` as `(snap number, command)`; `Game.replay(setup, commands)` plays the same game):
  `{"type": "offense", "play", "formation"?}`, `{"type": "defense", "front"?, "coverage"?, "blitz"?}`,
  `{"type": "fourth", "choice": "go" | "punt" | "fg"}`, `{"type": "try", "choice": "kick" | "two"}`,
  `{"type": "kickoff", "choice": "deep" | "onside"}`, `{"type": "timeout", "team": "home" | "away",
  "used"?}` and `{"type": "clock", "used", "delay"}`.
  - **The play clock a user takes** (the viewer's real-time clock, LIVE.md "Clocks"). `used` is seconds of
    the play clock, 0-60 (anything else is a `ValueError`).
    - `clock`: the offense snaps `used` seconds into the play clock, instead of the tempo's draw. It's
      clamped to no earlier than the offense can line up and no later than the play clock (40). With
      `delay: true` the play clock ran out: it runs 40 seconds and the snap is a 5-yard delay-of-game
      foul on the offense (replay the down) instead of a play. When the clock waits for the snap (after
      an incompletion, out of bounds, a change of possession) the game clock doesn't move either way.
    - `timeout` with `used`: called that far into the play clock. The game clock runs that long first
      (less the ready-for-play's 7 seconds when it starts from there; never to 0:00, and the two-minute
      timeout wins if it comes first), then the timeout stops it. A `clock` command for the same snap
      then changes nothing: the clock waits for the snap.
    - `Game.play_clock_plan()` (None before a kickoff or a try, or in overtime) says, before a down,
      `play_clock` (40, or 25 when the clock waits for the snap), `mode` (`running`, `ready` or
      `stopped`), `ready_delay`, `min_used` (the earliest the offense can snap: the tempo's huddle, or its
      hurry-up when it's hurrying, less the jitter, at least 3 s), `used` (when the AI offense will snap,
      at most the play clock) and `seconds` (the game clock). It costs no draws: the snap's uniforms are
      drawn once either way, so looking changes nothing. `Game.last_used` is the play clock the last snap
      used (None when it waited for the snap).
    - With no such commands the game is the same as ever; with them, `Game.replay` plays it again.
  `apply()` raises `ValueError` for a command naming nothing the game knows; a command that doesn't fit the
  next snap when it comes is ignored. The call stream draws 19 uniforms every snap whether or not a command
  overrides the AI.
- **Golden values:** `backend/tests/engine/engine_golden.json`, one game on the generated world. After an
  intended change to how games play, refresh them from `backend/` with
  `CFBCOACH_REFRESH_GOLDEN=1 .venv/bin/pytest tests/engine/test_engine_determinism.py`.
- **Commands:** `cfbcoach play-game HOME AWAY [--seed N] [--neutral] [--json] [--world PATH]`,
  `cfbcoach bench [--games N] [--world PATH]` and `cfbcoach calibrate [--games 200] [--seed 1] [--fcs N]
  [--world PATH] [--strict]` (which writes `data/reports/calibration-<games>.md`).
- **Calibration** (1,000 FBS games on the real world, seed 1): points 25.93, plays 67.21, yards per play 5.49,
  pass attempts 31.42, completion 62.31%, yards per rush 4.24, sacks 2.05, giveaways 1.18, penalties 6.32,
  3rd downs 37.82%, 4th-down attempts 1.89, field goals 77.15%, seconds per play 26.78: all in band.
  Margin SD 16.07, overtime 4.0%; the better-rated team wins 53% at a 0-2 gap, 65% at 2-4, 75% at 4-7, 91% at
  7-10 and 97% at 10+.
- **Speed** (the Mac, real world, teams loaded once): about 5.0 ms a game, 28-30 µs a snap. Roughly 45% is
  resolving snaps (a pass about 14 µs, a run about 8), 20% the coordinators' calls, 15% lineups and rotation
  and 20% bookkeeping (statistics, the log and its text, penalties, the clock). Composites are cached per
  player and ratings, call tables per playbook, plan and situation, and resolved defensive calls once each.
