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
    events: { t: number; kind: string; text?: string; who?: number }[]  // snap, handoff, pitch, throw, catch, contact, tackle, td, whistle ...
  }
  ```

  `who` (0–21, an index into `ids`) names the player an event is about: `sack` (the rusher who got
  there), `broken_tackle` (the defender who missed; text "missed tackle"), `big_hit` (the tackler on a
  stop for no gain or a loss, a forced fumble, or a receiver hit as he catches it), `interception` (the
  defender), `td` (the scorer). The viewer's game feel hangs off these events (Viewer, "Big moments").
- **Kicks:** the return team falls back from the kick into its return (a kickoff's wall of five, three
  and two in front of the returner; a punt's line holding up the rush, the jammers on the gunners, the
  rest in a wall), each blocker picking up the cover man on his side as he arrives; the coverage
  sprints from the kick; the returner settles under the ball and catches it. A field goal or try that
  clears the end line carries on past the posts before it drops.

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
- **Budget:** about 1 ms a snap.
- **Review:** `cfbcoach render-play --seed N --snap K` writes an SVG or HTML of a snap's paths, for checking.

## WebSocket `/api/live/{live_id}/ws` (JSON messages, each `{type, ...}`)

### Server to client

| type | payload |
|---|---|
| `init` | `live_id`, `key`, `home`, `away` (ENGINE.md TeamLine without score/periods), `user_side`, `callers` (`{offense: 'ai'\|'user', defense: ...}` for the user's side), `ask` (`{fourth, try}`), `mode`, `roster` (`{id: {name, pos, jersey, side}}`), `state` |
| `state` | `period`, `clock`, `home`, `away` (scores), `offense` (side), `down`, `distance`, `ball_on`, `yardline`, `timeouts` (`{home, away}`), `snap`; the clocks for the coming down (null before a kickoff or a try, in overtime, at the end): `seconds` (the game clock), `play_clock` (40 or 25), `clock_mode` (`running`, `ready`, `stopped`), `next_used` (when the AI offense would snap) |
| `decision` | `Game.next_decision()`'s output plus `need: ('offense' \| 'defense' \| 'fourth' \| 'try' \| 'kickoff')[]`, the inputs the user owes. Sent after each play when the user calls something for the coming snap. `play_clock`: `Game.play_clock_plan()` (ENGINE.md), or null. |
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
  - A canvas, drawn vertically on the phone with the offense attacking up. On the computer it can sit
    sideways or stay vertical.
  - The camera follows the ball. Players are dots in team colours with jersey numbers; the ball is drawn
    with its height (a shadow).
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
  (`window.webkit.messageHandlers.haptic.postMessage('light' | 'medium' | 'heavy')`).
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
