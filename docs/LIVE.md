# Watching games (M4): design and contracts

How a game is watched live: the backend's live session and choreographer, and the viewer page.
`docs/ENGINE.md` has the engine (`Game.next_decision()`, `apply()`, `snap()`), and `docs/SEASON.md`
the career loop.

## Principles

- **The engine decides and the picture follows.** A watched snap is resolved by `Game.snap()` exactly as
  in an instant game. The choreographer then draws it from its own stream,
  `derive_random(seed, "game", key, "choreo", snap_no)`. A game watched without any user commands ends
  exactly like the same game played instantly. Tests check that.
- **The client sets the pace.** The server resolves a snap only when the viewer asks for the next one.
  Pause and speed live in the browser, so a slow phone never falls behind and nothing is shown before
  the picture reaches it.
- **Commands are logged** as `(snap_no, command)` and stored with the report. Watching again replays them.

## Starting

- `POST /api/live {game_id}`: the user's next career game. Rules:
  - It must be the next unplayed game of the coming week.
  - Other games that week are untouched; `advance` plays them later and skips games already final.
  - Returns `{live_id}`.
- `POST /api/live {exhibition: {home, away, neutral?, seed?, home_offense?, ...}}`: the same for an
  exhibition. The user picks a side to coach, `user_side: 'home' | 'away' | null`, where null means just watch.
- `POST /api/live {replay: game_id}`: watch a stored game again, with its seed and logged commands. No
  commands are accepted, and nothing is stored.
- `POST /api/live {league: "nfl", game_id | replay}`: an NFL game (see "NFL games").
- One live game at a time. While one is open, `session.busy` is true and career changes are refused.
- When a career game ends, it's stored like any simulated game (SEASON.md's tables, plus the report with
  its `commands`), and the career's news and record update.

## Field coordinates (the snap's offense frame)

- **Units:** yards.
- **`y`** runs along the field from the offense's own goal line: -10 to 110, with the end zones -10 to 0
  and 100 to 110. The offense attacks toward 110.
- **`x`** runs across, 0 to 53.3, from the offense's left sideline. The hashes are at 23.58 and 29.75.
- **Kicks:** the kicking team is the offense (ENGINE.md).
- **Change of possession in a play** (interception, fumble, return): the frame stays the snap's.
  Only the carrier changes.
- **Players** are indexed 0–10 for the offense and 11–21 for the defense. `ids[i]` is the player's id.

## Choreography (`engine/choreo/`)

- **Output for each watched snap:**

  ```ts
  interface Anim {
    hz: 10
    ids: number[]          // 22 player ids, offense first
    roles: string[]        // 22 short roles for labels: "QB", "X", "LT", "MIKE", "CB1" ...
    pre: number[]          // 44 numbers: x0,y0 … x21,y21 at the snap (the formation)
    frames: number[][]     // each [t, bx, by, bh, carrier, x0, y0, … x21, y21]; t in seconds from the snap
                           // bh = ball height (yards), carrier = player index or -1 while the ball is in the air
    events: AnimEvent[]    // snap, handoff, pitch, throw, catch, contact, tackle, td, whistle ...
    down: [number, number, number][]  // [who, from, to]: on the ground (to is at most the last frame's t)
    blocks?: [number, number, number, number][]  // [blocker, man, from, to]: on each other (indices; to 0.1 s)
    kick?: KickFlight      // kicks only
  }
  interface AnimEvent {
    t: number; kind: string; text?: string; who?: number
    on?: number            // hits: the player hit (the carrier, the quarterback)
    dir?: [number, number] // hits: the hitter's unit heading into him (field x, y)
    force?: number         // hits: 0–1, from the closing speed
  }
  interface KickFlight {
    kind: "kickoff" | "onside" | "punt" | "fg" | "xp"
    snap?: number; caught?: number  // the snap, and when the punter or holder has it
    hold?: number          // fg/xp: the holder has it down on its point
    drop?: number          // punt: he drops it toward his foot
    plant: number          // the plant foot lands
    contact: number        // the foot meets the ball (the "kick"/"punt" event)
    land: number           // it comes down: caught, landed, or reached the end line (fg/xp)
    blocked?: number       // blocked at this time (land is then the block)
    from: [number, number, number]  // x, y, h at contact
    to: [number, number, number]    // x, y, h at land
    apex: [number, number]          // [t, h] of the top of the arc
    gravity: number                 // yd/s²
  }
  ```

  Between `contact` and `land` the ball's height is `h0 + (h1 − h0)·k + gravity/2·(t − contact)(land − t)`,
  with `k = (t − contact)/(land − contact)`; it's the same as `bh` in the frames. On a fg/xp that clears
  the end line it carries on past the posts afterward (in the frames only).

  `who` (0–21, an index into `ids`) names the player an event is about: `sack` (the rusher who got
  there), `broken_tackle` (the defender who missed; text "missed tackle"), `big_hit` (the tackler on a
  stop for no gain or a loss, a forced fumble, or a receiver hit as he catches it), `interception` (the
  defender), `td` (the scorer), `pressure` (the rusher who got home), `plant`, `drop` and `kick`/`punt`
  (the kicker or punter), `hold` (the holder). The viewer's game feel hangs off these events (Viewer, "Big
  moments").

  **Hits** (`tackle`, `broken_tackle`, `sack`, `big_hit`, `qb_hit`) also carry `on`, `dir` and `force`.
  `who` is the hitter. A tackled carrier, a sacked quarterback and a quarterback hit as he throws go to
  the ground just after the hit. The tackler goes down with him for a moment. A man who missed a tackle
  is on the ground briefly while the carrier runs on. A `tackle` with no `on` means the carrier went
  down untouched. `down` lists every such interval, and a player doesn't move while he's down.
- **Nobody stands and watches while the ball's live** (`Scene.anim`; its numbers are `steer` in
  `choreo.yaml`). A man off his script steers, gathering speed and slowing as a man does, and keeps a
  yard or so from his teammates. Under 0.5% of the time does anyone on his feet go 0.7 s without moving
  (`test_nobody_stands_and_watches`); the exceptions are the holder, a kneeling quarterback, a foul before
  the snap, and everyone but the kicker until a kickoff is kicked (the NFL's: until it comes down).
  - **Blocks:** a blocker gets between his man and the ball and stays on him. The man is held up for 1 to
    2.8 seconds, working across his face, then sheds him. A blocker with nobody doubles the nearest rusher (a
    pass), climbs to a linebacker (a run), or looks for the nearest free man. On a run the line is moved off
    the ball by how well it's going; on a pass the rush is paced to close the pocket as the ball goes.
    `blocks` lists every stretch a blocker is on his man (within 1.5 yards when it starts).
  - **Tacklers with time** slide across the field with the carrier while they close, then burst to the
    spot (`Scene.angle`), after a read step (deep men back, the rest up).
  - **Zone defenders** drop to their landmark, shade with the ball and any receiver near it, then break.
  - **Waiting** (a quarterback in the pocket, a receiver sitting down, a returner under a kick) is short
    quick steps, back on the spot by the time it matters. A man whose part is over eases off to a walk.
  - After an interception the defense turns and blocks for the returner. After a field goal the line
    releases and covers. The lines clinch on a kneel or a spike.
- **Receivers never idle while the ball's live:**
  - Off the route against zone, they settle into the window between zone defenders and shuffle there.
  - Against man, they keep running and break back toward the quarterback.
  - When he scrambles, they work back to him.
  - After a catch by someone else, they block the nearest defender.
  - On runs, they block downfield.
  - The quarterback follows the play after a handoff or completion.
- **Separation:** when the quarterback looks at a read, its receiver and the defender on him are drawn
  as far apart as the engine's separation for that read.
- **Kicks:** the return team falls back from the kick into its return (a kickoff's wall of five, three
  and two in front of the returner; a punt's line holding up the rush, the jammers on the gunners, the
  rest in a wall), each blocker picking up the cover man on his side as he arrives; the coverage
  sprints from the kick; the returner settles under the ball and catches it. A field goal or try that
  clears the end line carries on past the posts before it drops.
  - The kicker (with one cover man) on kickoffs, or the punter with his personal protector on punts,
    hangs back as a safety and mirrors the returner.
  - On a long return they take pursuit angles. The engine's tackler makes the tackle, and that's the
    kicker when the return reaches him.
  - The returner cuts away from each man coming at him toward open grass. A cover man he beats misses
    (`broken_tackle`) or is a step late and gives chase.

- **The engine's Play carries what the choreographer needs.** That means the call, the ids, the
  yards, the result, and, for passes, the target, depth, time to throw and pressure.
  Add whatever else is missing to the Play's internal record. Choreography never changes it.
- **Movement rules:**
  - Players start aligned to the formation on the real hash.
  - Each one gets up to 6 timed waypoints by role, joined into smooth paths.
  - Nobody moves faster than his own speed rating allows (about 5.5–10 yd/s), so nobody teleports.
- **Roles:**
  - receivers run their routes;
  - man coverage trails at the resolved separation;
  - zone defenders drop, then break on the throw;
  - blockers engage;
  - the winning rusher arrives at the pressure time;
  - the ball carrier makes his cuts;
  - pursuit closes on the ball.
- **The play must match the result:** the tackle happens at the resolved yardline, by the named tacklers,
  at the resolved time.
- **Budget:** about 2 ms a snap.
- **Review:** `cfbcoach render-play --seed N --snap K` writes an SVG or HTML of a snap's paths, for checking.

## WebSocket `/api/live/{live_id}/ws` (JSON messages, each `{type, ...}`)

### Server to client

| type | payload |
|---|---|
| `init` | `live_id`, `key`, `league` (`ncaa` or `nfl`), `home`, `away` (ENGINE.md TeamLine without score/periods), `user_side`, `callers` (`{offense: 'ai'\|'user', defense: ...}` for the user's side), `ask` (`{fourth, try}`), `mode`, `roster` (`{id: {name, pos, jersey, side}}`), `state` |
| `state` | `period`, `clock`, `home`, `away` (scores), `offense` (side), `down`, `distance`, `ball_on`, `yardline`, `timeouts` (`{home, away}`), `snap`; the clocks for the coming down (null before a kickoff or a try, in overtime, at the end): `seconds` (the game clock), `play_clock` (40 or 25), `clock_mode` (`running`, `ready`, `stopped`), `next_used` (when the AI offense would snap); `stop_at` (the two-minute warning still to come: a running clock stops there); `phase` (`kickoff`, `down`, `try`, `end`: what the coming snap is); `overtime` (the NFL's, else null: `had` (who has had the ball), `note` ("Next score wins"), `timeouts` (what a team gets in it)) |
| `decision` | `Game.next_decision()`'s output plus `need: ('offense' \| 'defense' \| 'fourth' \| 'try' \| 'kickoff')[]`, the inputs the user owes. Sent after each play when the user calls something for the coming snap, and in answer to `caller` and `ask` (just `{need: []}` when those leave nothing owed, so the viewer drops the sheet it was showing). `play_clock`: `Game.play_clock_plan()` (ENGINE.md), or null. |
| `play` | `snap`, `play` (ENGINE.md Play), `anim` (Anim, or null when not animated), `highlight` (bool), `state` (after the play), `used` (the play clock used before the snap, or null when the clock waited for it; not on timeouts and period ends) |
| `drive` | an ENGINE.md Drive, when a drive ends |
| `end` | `report` (GameReport, plus `commands`), `game_id` (career) or null |
| `error` | `message` |

### Client to server

| type | payload |
|---|---|
| `next` | Resolve and send the next snap. Queued calls and choices apply to it; anything the user owes and hasn't given is filled by the AI's suggestion. |
| `call` | `offense: {play, formation}` and/or `defense: {front, coverage, blitz}` (keys from `decision`); `elapsed` (seconds of play clock the user took, in real time) and `delay` (the play clock ran out and delay of game is on). With `elapsed` or `delay` and no offense, the OC's call is snapped then. |
| `choice` | `kind: 'fourth' \| 'try' \| 'kickoff'`, `choice` (from the decision's options) |
| `timeout` | `side`, at most the team's remaining timeouts; `elapsed`: called that far into the play clock |
| `caller` | `offense` and `defense`, each `'ai' \| 'user'` |
| `ask` | `fourth` and `try` booleans: whether to ask the user on 4th downs and tries when the AI calls |
| `mode` | `'full' \| 'highlights' \| 'scores'` |
| `finish` | Play the rest instantly, with no more commands, then send `end`. |

### Modes

- **`full`:** every snap is animated.
- **`highlights`:** a `next` resolves snaps until a highlight. Skipped snaps come as `play` with `anim: null`
  (the log shows them), along with any `drive` cards. The highlight itself is animated.
  - **What's a highlight:**
    - plays tagged `score`, `turnover`, `blocked` or `safety`;
    - field goals of 40+ yards, and misses;
    - `big` plays;
    - sacks on 3rd or 4th down;
    - 4th-down tries and 2-point tries.
  - **Crunch time** (the last 3:00 of the 4th quarter or overtime in a one-score game) switches to full.
  - **Calls still count:** a snap the user has to call always stops the skipping and sends `decision`.
- **`scores`:** like highlights, but only scoring plays are animated.
- **The user's own calls are always shown:** a snap the user called (`offense`, `defense`, or a
  4th-down, try or kickoff choice) is animated in every mode.
- **Who calls at the start:** an exhibition with a side starts with the user calling the offense and the
  AI the defense; a career game starts with the AI calling both. The viewer shows "You call: Offense /
  Defense" beside the controls; the "ask me" switches fold away under it.

## Viewer (`/live/$id`)

- **Field:**
  - A canvas. By default the **side view** (below, "Side view"): the field across the screen from the
    sideline, in pixel art, its ends fixed by the quarter. The Camera setting's other choice, **Coach's
    view (overhead)**, is the classic drawing from above, described in the rest of this bullet and in
    "Players".
  - Overhead, it's drawn vertically on the phone with the offense attacking up. On the computer it can
    sit sideways or stay vertical.
  - The camera follows the ball. On a phone (the screen's short side under 500 px, either way up) it's
    zoomed in to 38 yards of the field's width, following the ball across the field too, so the players
    are big enough to read; a larger screen shows the whole width. Players are small figures seen from
    above (see "Players" below); the ball is drawn with its height (a shadow).
  - Yard lines and numbers, hashes, end zones in team colours, and a line of scrimmage and first-down line.
  - Goalposts on both end lines: 18 ft 6 in between the uprights, a crossbar and uprights drawn
    leaning away from the field with a shadow, so a kick reads as through or wide from above.
  - The ball is a college ball (brown, a white stripe near each end, white laces). Thrown, it points
    along its flight and spirals (the laces roll round); kicked, it tumbles end over end; carried, it
    points the way the carrier runs.
- **Big moments** (`lib/live/fx.ts`, presentation only): `sack` ("SACK!"), `broken_tackle` ("BROKE A
  TACKLE"), `big_hit` ("BIG HIT"), `interception` ("PICKED OFF"), `td` ("TOUCHDOWN"), `good` and
  `blocked` get a text pop in the team's colours. The hits also get a burst at the spot, a short camera
  shake sized by the closing speed, and a slow-motion beat (0.25 s before to 0.3 s after, at 0.35×). A
  tackler who makes a sack or big hit dives; the man who misses a tackle goes down and the carrier
  bursts away with speed lines. With `prefers-reduced-motion` there's no shake, slow motion or
  growing burst. In the iOS app a light tap plays through the `haptic` script-message handler
  (`window.webkit.messageHandlers.haptic.postMessage('light' | 'medium' | 'heavy' | 'success' |
  'warning')`; see "Sound and vibration").
- **Pacing** (divided by the speed 1/2/4/8×):
  - huddle 2.0 s (0.6 s with no huddle);
  - set 1.0 s;
  - the play in real time;
  - the result card 1.2 s.

  Touchdowns and turnovers hold 3 s at any speed. The next `next` goes out once the result card is done.
- **Scorebug:** abbr and score for both teams, the period, the game clock and (between snaps) the play
  clock, down & distance, ball on, and timeout pips. The possession arrow uses team colours.
- **Controls:** pause/resume, speed, mode, timeout (the user's team), "Finish game", "Watch highlights".
  Under them, "You call: Offense / Defense" (pressed when the user calls it), then "When the AI calls:
  ask me…" with the 4th-down and try switches.
- **Play-call sheet** (a bottom sheet on the phone), when `decision.need` has something. Every call is
  a picture card (`components/live/PlayPicker.tsx`, `PlayDiagram.tsx`); a card opens a bigger picture
  with what it is, what it's good against and **Call it**. A **Simple / All** switch sits at the top,
  Simple by default:
  - Offense, Simple: Run inside, Run outside, Short pass, Medium pass, Deep shot, Screen, Play-action,
    each card showing the OC's likeliest call of that kind now (`decision.offense.intents`).
  - Offense, All plays: the OC's top 3 with a short plain reason (the situation and what the play is
    good against), then the playbook by formation with RUN / PASS / RPO / PA / SCREEN / SHOT chips.
    Two cards across on a phone.
  - Defense, Simple: Stop the run, Balanced, Stop the pass, Blitz, each the DC's likeliest call of
    that kind (`decision.defense.intents`), drawn with plain words ("Safe: two deep safeties, 4 rush,
    zones underneath.").
  - Defense, All calls: the DC's call and his alternatives as cards, then "Your own call" (front,
    coverage and blitz) with its picture.
  - 4th down: Go / Punt / FG; try: Kick / Two; kickoff: Deep / Onside: each with a small icon and a
    line of plain words, the suggestion marked. **Snap it** sends the choice with the OC's play.
  - **AI call** (or closing the sheet) lets the coordinators call it.
- **Play diagrams** (`live/diagrams.py`). Yards from the ball: x across (negative to the offense's
  left), y downfield from the line, to 0.1.
  - `GET /api/live/diagrams/{offense_book}`: `{book, formations: {key: {name, spots[22], labels}},
    plays: {key: {name, tag, intent, text, good[]}}, diagrams: [{play, formation, routes, keep?,
    drop?, fake?, run?}]}`. Formations are lined up by the choreographer's own alignment
    (`choreo/align.py`) and routes run by its route shapes (`Down.route`), so the card matches the
    snap. `routes` are `[spot, primary, x1, y1, …]` (the first read is the primary); `run` is
    `{carrier, path, dir, blocks: reach|pull|drive, pull[], lead, pitch?}`, drawn to the right.
    About 30–45 KB a book (4 KB gzipped); fixed while the server runs, so the viewer fetches it once.
  - `intent` is the sheet's simple kind: runs by scheme (outside zone, sweep and the options are
    outside), SCREEN, PA, SHOT, and passes by the first read's depth (≤ 7 short, ≤ 15 medium).
  - In a `decision`: `offense.intents` `{intent: OffenseCall}` (the first of `top_offense`'s ranking
    of each kind); each `defense` call (`suggested`, `top`, `intents`) carries `picture` against the
    coming formation: `{spots, labels, off, rush: [[slot, tx, ty]], zones: [[slot, x, y, deep]],
    man: [[slot, spot]], intent, words}`. A defense is `blitz` with more rushers than its front's
    own, `pass` with two deep safeties or three rushers, `run` with eight or more in the box and one
    deep, else `balanced`.
  - `GET /api/live/{live_id}/defense?front=&coverage=&blitz=`: any call's picture against the coming
    formation (the sheet's own call).
- **Tabs under the field:** Box, Plays (live log), Drives. M6 adds Depth and Plan.
- **Where you start it:**
  - Home's next-game card: "Watch" or "Sim". Sim calls `advance {to: 'user_game'}`.
  - The exhibition page: "Watch" beside "Play".
  - A stored user game's page: "Watch again".
- **At the end:** the final report view (the exhibition components). For a career game, a "Continue" button.

## Clarifications (after the viewer was built)

- **`decision`** also carries the full menus when the user calls:
  - `offense.playbook`: `[{key, name, formation, formation_name, tags}]` (every play in the team's playbook);
  - `defense.options`: `{fronts: [{key, name}], coverages: [{key, name}], blitzes: [{key, name}]}`.
- **The end of a `next`:** every response to `next` ends with one `{type: 'done'}` message, after any `play`,
  `drive`, `decision` or `end` messages.
- **Tempo:** each `play` message has `tempo: 'huddle' | 'no_huddle'` for the snap that follows, from the coordinator's
  clock mode. The viewer's huddle time follows it.
- **Starting an exhibition:** `POST /api/live {exhibition: {...}, user_side: 'home' | 'away' | null}`.
  `user_side` is at the top level.
- **Message payloads:**
  - `{type: 'mode', mode}`;
  - `{type: 'caller', offense: 'ai' | 'user', defense: 'ai' | 'user'}`;
  - `{type: 'ask', fourth: bool, try: bool}`;
  - `{type: 'call', offense?: {play, formation}, defense?: {front, coverage, blitz}}`;
  - `{type: 'choice', kind, choice}`;
  - `{type: 'timeout', side}`.
- **The game plan (M6):** `{type: 'gameplan', run_pass?, tempo?, deep_shots?, blitz_rate?, shell?, man_zone?,
  press?, fourth_down?, two_point?}` changes the user's game plan from the next snap. Each slider is 0–100, or null for
  the playbook's own setting; sliders left out keep their value. It's logged as a command (the engine's
  `{type: 'gameplan', team, ...sliders}`), so watching again replays it. The server answers
  `{type: 'gameplan', ...sliders}` with every slider's value now (and a `decision` if one is owed: the AI's suggestion
  may have changed). `init` carries `gameplan`, the user's plan as it stands (null when just watching).
- **Who holds the career:** while the user's career game is open, the career is held (`session.hold_live`): advancing,
  loading, starting and deleting careers answer 409 until the game ends or is left. Exhibitions and replays hold
  nothing.
- **Watching again:** every user game the career stores (watched or simulated) keeps its setup with its report, so
  `POST /api/live {replay: game_id}` works for any of them. `GET /api/games/{id}` says `watchable: true` for those and
  doesn't send the setup itself.

## NFL games

`nfl/watch.py`, `nfl/replays.py`. Nobody coaches an NFL game: it's only watched (`user_side` is refused).

- **Which can be watched:** the games of the NFL's next game day, from 7 days before it
  (`watch.AHEAD`), as the user's own game can be watched any time in its week. The career's date doesn't
  move. `GET /api/nfl/scoreboard` marks them `watch: "live"` and gives that day as `coming`.
- **Same game:** it's played from the same setup, seed and key as the season loop would play it (the
  week's injury clocks first). `start` rolls everything back, so a game left unfinished changes nothing.
  When it ends, it's stored as the loop stores one: the score, box score and injuries, and when it was the
  day's last game, the end of the day too (headlines, the playoffs' next round, the champion). The rest of
  the day is left for the advance. Tests compare the whole database after a week with and without watching.
- **The career is held** while it's open, as for the user's own game.
- **Watching again:** `{league: "nfl", replay: id}`, for any NFL game the engine played this season or last,
  watched or not. College keeps a setup in each of the user's reports; the NFL has 285 games a season, so
  its setups are kept small, in `game_meta` rows named `bulk:nfl-...`: a team's players once for all its
  games while they're unchanged, and for each game the ids that dressed. `bulk:` rows are left out where
  a save's metadata is read as a whole (the slot summaries). `nfl.season.new_season` prunes them.
- **Not watchable:** a quick result (there are no plays behind it; `nfl_game.periods` says `quick`), a game
  older than last season, one from before setups were kept, and one the engine no longer plays the same way
  (the replay is played first and its score compared with the stored one). The game page says which
  (`watch_note`). The favourite team's games are never quick results.
- **The picture:**
  - The dynamic kickoff (`live/kickoff.py`): the kicker alone at his 35, ten men on the receiving 40, the
    receivers' front on their 35 and two returners in the landing zone. Only the kicker and the returners
    move until the ball lands. Onside kicks and free kicks after a safety line up the old way.
  - The two-minute warning has its own card before the next snap, and the clock stands at 2:00 for it
    (`stop_at`; college's timeout too); the clock runs after a first down.
  - Overtime reads "OT" with its clock, two timeouts a team in the regular season, and who still needs the
    ball. Two teams level at the end read "FINAL/OT TIE".
  - End zones and midfield carry a team's abbreviation: no logos, wordmarks or copied uniforms.
  - Both leagues: in the overhead view the home team keeps its colour and the visitors change theirs when the
    two are alike (white if need be), whoever has the ball; the scorebug's possession line and the words over
    a play use a team colour that shows. A warning or the end of a quarter comes with the score and the ball as
    they were before the next snap, so it doesn't give the play away.

## Clocks

The scorebug always shows the game clock, and between snaps a play clock (40, or 25 when the game clock
waits for the snap). The director runs both (`lib/live/director.ts`, `lib/live/clock.ts`); the server
says where they stand after each play (`state.seconds`, `play_clock`, `clock_mode`, `next_used`) and how
much of the play clock each snap used (`play.used`).

- **When the AI calls the snap** the clocks are only a picture. They tick down in the huddle, compressed
  into the huddle's pacing at the chosen speed, and the set lands them exactly on the snap's own clock.
  During the play the game clock runs to where it stopped.
- **When the user calls the offense** (the Clock setting "Real time", the default), the clocks run in real
  seconds while the sheet's open, from the moment the ball is spotted: one real second is one game
  second, whatever the speed.
  - The snap comes when the user calls it, at the play clock as it stands: the call carries `elapsed`.
    The server clamps it (0-60, then the engine to between when the offense can line up and the play
    clock). If the user calls before the offense could line up, the rest plays out at viewer speed.
  - If the play clock reaches 0, the OC's call is snapped at 0 (`{type: 'call', elapsed: 40}`). With
    Settings' "Delay of game" on (it's off by default) the user takes a 5-yard penalty instead
    (`delay: true`).
  - When the clock isn't running (after an incompletion, out of bounds, a change of possession), only the
    play clock runs.
- **When the user calls the defense,** the offense's AI has already decided when it will snap
  (`decision.play_clock.used`). The clocks run in real time down to it; the call must be in by then, or
  the DC's is used. A timeout can be called any time before that.
- **Timeout:** the sheet has its own Timeout button. It stops both clocks where they stand (the timeout
  carries `elapsed`, and the engine runs the game clock that long first), and the user then calls the
  play with the clock stopped.
- **Pausing** the viewer pauses the clocks.
- **"Stopped while I choose"** (the Clock setting beside "You call", and in Settings, kept on this
  device): the old way. The clocks wait while the sheet's open and the AI's pacing decides the runoff.
- **Determinism:** the seconds the user took are logged as commands (`clock`, and `timeout` with `used`,
  ENGINE.md), so a replay plays the same game, and a game with no user commands matches the instant
  result exactly.
- **Browser checks** run the clock faster: `window.__cfbcoachClockRate = 20` makes a 40-second play clock
  run out in two (`e2e/live.mjs`).

## Field view

The field alone, filling the screen (`components/live/FieldView.tsx`). It's the default on a phone,
either way up; a computer starts in the Detailed view (the scorebug, the field, the controls, the tabs).
Either view switches to the other at any time ("Field view" among the controls; "Detailed view" in
the Field view's menu) without losing anything: the director keeps the game. The choice is remembered
on the device (`lib/live/settings.ts`, also in Settings' "Watching games").

- **Before kickoff** (the user's own game, exhibition or career, once per game): the pre-game sheet.
  It asks what he calls (Offense / Defense / Both / Just watch), whether to ask him on 4th down and on
  tries when the AI calls the offense, the clock while he chooses, and whether to watch every play or
  the highlights. It starts from Settings' "Watching games" (else the game's own callers) and saves what
  he picks. Nothing is played until "Kick off" (the director holds the first `next`). All of it can be
  changed during the game.
- **On screen:** the field, inside the safe areas (the notch, the home indicator); a compact scorebug
  (scores, the quarter, the game clock, the play clock, down and distance, timeout pips); a menu button
  (pause, speed, mode, what I call, the clock, timeout, "Detailed view", "Finish game"). No tabs, no rows
  of controls.
- **Between snaps** both teams jog back to their huddles: the offense's 8½ yards behind the ball, the
  defense's 6½ beyond it (`lib/live/huddle.ts`). It starts from where the play left them, seen from the
  next snap's offense when the ball changed hands, at a jog (4.2 yd/s), while the clocks tick. With no
  huddle (the play's `tempo`) they stay where they are. When the snap comes, the huddle breaks and they
  run to the formation (6 yd/s or faster, never past a sprint, the set lasting up to 3.5 s), stand set,
  and the ball is snapped. Farther than 24 yards (a kickoff's line), they're simply in it. It's purely
  visual: the same snaps give the same picture, and nothing goes to the server.
- **A call that's his** slides up as a see-through panel over the lower field (along the right in
  landscape), with the huddles and the line of scrimmage still showing: the camera keeps the ball in the
  part the panel leaves (`director.setInset`). It has the picture cards and Simple mode, the running play
  clock and a Timeout button. After the pick it slides away, the huddle breaks and the snap follows.
  When the call isn't his, nothing pops up.
- **Landscape** (a phone on its side): the side view shows more of the field across the screen. In
  portrait the field is a band across the middle of the screen (the stadium above and below it) and a
  small "Rotate your phone for the best view" hint shows until it's dismissed. The iOS app allows both
  orientations; the page pads itself with the safe-area insets.
- **Less motion** (prefers-reduced-motion): no jogging or breaking (the players are simply in their
  huddles, then in the formation), and the panel appears without sliding.
- **Targets** are 44 px or more, and nothing scrolls sideways.
- **Browser checks** (`e2e/live.mjs`): the pre-game sheet, a call made in Field view (with screenshots
  of the huddle with the panel open and of the snap), switching views mid-game, and a landscape phone
  (932×430).

## Players

Both views draw the same men. `lib/live/bodies.ts` works out, each frame, which way each player faces and
what he's doing; `lib/live/rig/` gives him a body. It's all presentation: the same snaps give the same
picture, and nothing goes to the server.

- **The body** (`rig/`): a jointed figure in yards. `pose.ts` is where his joints are in each act (a run
  forward, back or sideways from one stride; stances; the drop, wind-up and throw; blocking; reaching for
  a ball, high or low; a carry with a stiff arm; kicking, kneeling, diving, falling, getting up,
  celebrating), `skeleton.ts` puts padded limbs, a jersey and a helmet on it for any camera angle,
  `raster.ts` paints it with light and depth in one of two finishes (pixels with an outline for the side
  view, smooth for the coach's), and `kit.ts` colours it from the uniform (`pixel/palette.ts`). The number
  is on his back and chest. Linemen are built wider than corners (`acts.ts`, `buildOf`).
- **Pictures** (`rig/sprites.ts`): each of the 22 has a cell in one small canvas, repainted 18 times a
  second (side view, 16 directions) or 26 (coach's view, any direction), a few men each frame, and at once
  when he starts something new. About 5 ms a frame for the whole picture on the Mac.
- **Facing:** a man faces his job, not just where he's moving.
  - Blockers and the men they block (`anim.blocks`: `[blocker, defender, from, to]`) face each other, even
    driven back, until one runs off (over 4.4 yd/s, away from the other).
  - The quarterback faces downfield while he drops, and turns to where he'll throw half a second before.
  - The ball carrier and anyone running (over 2.3 yd/s) look where they're going; a defender giving ground
    at under 5 yd/s faces the ball. Slower than that they shuffle, facing the ball.
  - At the set the offense faces downfield and the defense faces it; in the huddle, its middle. Heads turn
    toward the ball, up to about 65 degrees.
- **At the set** they line up by position: linemen with a hand (or two) down, linebackers and backs with
  hands on knees, receivers with a foot back, the quarterback ready for the ball.
- **After the whistle** nobody stops dead (`huddle.ts`, `WalkOff`): they ease off, the men on the ground get
  up, and they walk back toward the huddle; after a touchdown the scorer's team runs to him.
- **In the coach's view** (`draw.ts`) they're seen from well up behind the play, 1.8 times life size, with
  shadows on the grass and the carrier's yellow ring at his feet.
- **Going down** (`anim.down`: `[who, from, to]`): he falls and lies flat, the way he was hit (the hit's `dir`; otherwise the way he was going). He stays down
  after the whistle, then gets up (from about 0.35 s, over 0.6 s). A tackler lunges at the man he's hitting
  (`on`) just before the moment and dives through it. Without `down` (older pictures), a beaten defender
  on a broken tackle goes down for a second.
- **Piles:** a run stopped within 2 yards of the line, or a short-yardage run (2 to go or less) that
  just makes it, ends with up to five more men near the ball on the ground.
- **Turf:** a hard hit (`force` 0.5 or more; a sack or big hit without one) throws up a puff of turf where
  it lands, for about half a second.
- **With the big moments** (the burst, the shake, the pop and the slow motion above): a sack drops the
  quarterback under the pop, and a broken tackle leaves the beaten man on the ground.
- **Less motion** (prefers-reduced-motion): no stride, no swing, no lunge and no turf, and no turning
  (they simply face their way); they still go down, and are up again at the whistle.
- **Kicks** (`anim.kick`; the frames already carry the ball's flight and the run-up):
  - The long snap spirals back to the punter or holder. The punter takes it with his hands out, steps
    and drops it; the kicker draws his leg back as he plants and swings it through the ball, facing the
    way it goes. The holder is down on one knee from the catch, his hands on the ball until it's kicked.
  - A kickoff sits on an orange tee until the kicker, after his run-up, sends it off.
  - In the air the ball's height shows in its size (bigger the higher it goes) and in its shadow, which
    stays on the grass, smaller and fainter the higher it is. A punt of 38 yards or more spirals, a shorter
    one tumbles; kickoffs, field goals and tries go end over end.
  - A field goal or try carries away from the kicker: the ball gets smaller as it goes (from 1.25 to 0.65
    of its size), rising over the crossbar between the leaning uprights or past them.
- **Browser checks:** `window.__cfbcoachStopAt` (a list of `{name, event, play?, text?, after?}`) pauses
  the picture just after a moment, for screenshots; unset, it does nothing.

## Replay

The last play again, at full speed or in slow motion, with a scrub bar (`lib/live/replay.ts`,
`components/live/ReplayBar.tsx`). Presentation only: nothing goes to the server.

- **What's kept:** the last 10 animated snaps the viewer has shown (their `play` and `anim`, as they
  came), in the browser only.
- **Where:** a Replay button (44 px) beside the Field view's menu button, or among the Detailed view's
  controls; in the Detailed view's play log, "Replay" under each snap still kept; in the Field view's menu,
  the last five; on the call sheet (Detailed view), next to its title.
- **While it plays** the game waits exactly where it was: no `next`, the game and play clocks don't run
  (a real-time call's play clock too), and messages that arrive are queued. A call the user owes steps
  aside (the panel slides away) and comes back with **Back to live**.
- **The bar:** what's being replayed, play/pause, the scrub bar through the snap (dragging pauses it),
  1×, ½× or ¼×, and Back to live. The big moments pop and the hits thud again; at 1× the slow-motion beats
  play as live. Scrubbing settles the players' facing at the new spot.
- **The camera** cuts to the replay and cuts back to the game.

## Sound and vibration

Made in the browser with the Web Audio API, no audio files (`lib/live/sound.ts`; what plays when is
`lib/live/cues.ts`, pure).

- **The crowd** murmurs under the game, louder on 3rd and 4th down and late in a one-score game. It rises
  with a long throw, a broken tackle, a field goal in the air, and **cheers or groans** at the moment of a
  score, a pick or fumble, a blocked or missed kick, a sack, a big gain, a 3rd down made or stopped:
  heard as the user's fan (the home crowd when he's just watching). Whose points went up decides a score.
- **The whistle** blows at the end of each play (the `whistle` event), and **a thud** marks each hard hit
  (a sack or big hit always; others by their `force`). A replay has the thuds and the whistle only.
- **Taps** (`lib/live/haptics.ts`): the big moments' own (light, medium, heavy), and in the user's own
  game a success tap for his side's score or takeaway and a warning tap for the other side's. In the iOS
  app through the `haptic` script-message handler (impact or notification feedback); elsewhere
  `navigator.vibrate` where there is one; else nothing.
- **Nothing sounds before the first tap** on the page (the browser's autoplay rule): the first tap makes
  the audio and wakes it. The page going into the background suspends it; leaving the viewer fades the crowd.
- **iOS:** the app's audio session is `.ambient` (`GameViewController`), and the page asks for an ambient
  `navigator.audioSession` where Safari has it, so the sound keeps to the silent switch and mixes with
  the player's own music.
- **Settings** ("Watching games", kept on this device): Sound on/off, Volume (a whistle plays at the new
  volume), Vibration on/off.

## Side view

The default camera, portrait and landscape (`lib/live/pixel/`): the field across the screen, seen
from one sideline and raised, drawn in pixel art of our own. Presentation only: the same snaps give
the same picture, and nothing goes to the server.

- **Fixed ends** (`sideCamera.ts`): the end zones are at the left and right and don't flip with the
  ball, so a drive visibly goes left or right. The home team attacks right in the 1st and 3rd quarters
  and in overtime, left in the 2nd and 4th; the visitors the other way. The snap's offense frame maps to
  the fixed field as it is when the offense attacks right (u = y, v = x), and turned end for end when it
  attacks left (u = 100 − y, v = 53.3 − x), so a change of possession moves nobody on screen. At a quarter
  change the teams change ends and the camera cuts. Each end zone is painted in the colours of the team
  defending it, with its nickname (its abbreviation if that's too long).
- **Perspective:** a parallel view from the near sideline: 8 native pixels a yard along the field, the
  width foreshortened to 0.35 of that, height drawn upward at 0.85. Players are depth-sorted (the
  farther first), and so are the goalposts (the gooseneck behind the end line, the crossbar running
  across the field, the far upright a little toward the field for a hint of perspective).
- **Pixels:** each frame is drawn into a small native-resolution canvas and scaled up with smoothing off
  and an even number of device pixels per native pixel (the canvas uses the full device pixel ratio, up
  to 3); the picture scrolls by whole device pixels. The stadium (sky and light towers, the stands with
  the home school's name on the fascia, padded walls with both teams' names, the benches with players
  standing by them, the field) is painted once per game and quarter-orientation; each frame then draws a
  slice of it, the crowd, the down's lines and markers, about 22 sprites and the ball.
- **The field:** mowing stripes every 5 yards, white lines every 5, numbers every 10 in our pixel font
  (`font.ts`) with arrows toward the nearer goal, hashes, a logo at midfield, the line of scrimmage
  (blue), the first-down line (yellow), the drive's start (a dotted line), and on the near sideline the
  down marker and the chains.
- **Players** ("Players" above): drawn in pixels half the size of the stadium's (`FINE`), about 45 of them
  tall, in 16 directions. The home team in its primary, the visitors in white with their colours as trim
  (in colour if the home side is in white); the helmet, stripe, pants and socks from the school colours; a
  skin tone per player (from the team and jersey number). A shadow under each; a small yellow marker over
  the ball carrier while the ball's live. The men by the benches are painted once per game.
- **The ball:** a small pixel football with its shadow on the grass; a pass spirals and tips nose up or
  down with its arc, a kick tumbles end over end (a long punt spirals), and it's drawn in the carrier's
  arms while he runs with it. A kickoff sits on an orange tee.
- **The crowd:** painted in four frames (two still, the home fans up, the away fans up), mostly in home
  colours with a visitors' section. A big moment (a touchdown, a pick, a sack, a big hit) and the
  sound's cheers and groans (`cues.ts`) put that side's fans on their feet, bouncing for a couple of
  seconds. With less motion they stay still.
- **Big moments** in pixel style: hit bursts (a pixel star), turf kicked up, speed lines on a broken
  tackle, and the text pop in the pixel font in the team's colours, dropping in and blinking out.
- **Camera** (`SideRig`, from broadcast.ts's shots and easing): before the snap it frames the line with
  more of the field ahead of the offense (whichever way it's going); during the play it follows the
  ball once it leaves the middle of the view (15% either side), looking a little ahead of it, and eases
  (1 − e^(−rate·dt)). Shots: passes and kicks wide until the ball comes down, runs tight, else normal.
  Each shows 42/50/64 yards across a landscape screen and 22/27/36 upright, unless the screen is so wide
  and short that the field's depth wouldn't fit. A panel (the call, the replay bar) leaves the ball in
  the part still showing; a replay and a quarter change cut.
- **Settings:** Camera (in the game's menu and Settings → Watching games): Side view (the default) or
  Coach's view (overhead). Saved choices from before the side view (Auto, Overhead, Broadcast) move to
  the side view once; a choice made since is kept.
