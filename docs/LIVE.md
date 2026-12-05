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
    events: { t: number; kind: string; text?: string }[]  // snap, handoff, throw, catch, contact, tackle, td, whistle ...
  }
  ```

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
| `state` | `period`, `clock`, `home`, `away` (scores), `offense` (side), `down`, `distance`, `ball_on`, `yardline`, `timeouts` (`{home, away}`), `snap` |
| `decision` | `Game.next_decision()`'s output plus `need: ('offense' \| 'defense' \| 'fourth' \| 'try' \| 'kickoff')[]`, the inputs the user owes. Sent after each play when the user calls something for the coming snap. |
| `play` | `snap`, `play` (ENGINE.md Play), `anim` (Anim, or null when not animated), `highlight` (bool), `state` (after the play) |
| `drive` | an ENGINE.md Drive, when a drive ends |
| `end` | `report` (GameReport, plus `commands`), `game_id` (career) or null |
| `error` | `message` |

### Client to server

| type | payload |
|---|---|
| `next` | Resolve and send the next snap. Queued calls and choices apply to it; anything the user owes and hasn't given is filled by the AI's suggestion. |
| `call` | `offense: {play, formation}` and/or `defense: {front, coverage, blitz}` (keys from `decision`) |
| `choice` | `kind: 'fourth' \| 'try' \| 'kickoff'`, `choice` (from the decision's options) |
| `timeout` | `side`, at most the team's remaining timeouts |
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

## Viewer (`/live/$id`)

- **Field:**
  - A canvas, drawn vertically on the phone with the offense attacking up. On the computer it can sit
    sideways or stay vertical.
  - The camera follows the ball. Players are dots in team colours with jersey numbers; the ball is drawn
    with its height (a shadow).
  - Yard lines and numbers, hashes, end zones in team colours, and a line of scrimmage and first-down line.
- **Pacing** (divided by the speed 1/2/4/8×):
  - huddle 2.0 s (0.6 s with no huddle);
  - set 1.0 s;
  - the play in real time;
  - the result card 1.2 s.

  Touchdowns and turnovers hold 3 s at any speed. The next `next` goes out once the result card is done.
- **Scorebug:** abbr and score for both teams, the period and clock, down & distance, ball on, and
  timeout pips. The possession arrow uses team colours.
- **Controls:** pause/resume, speed, mode, timeout (the user's team), "Finish game", "Watch highlights".
- **Play-call sheet** (a bottom sheet on the phone), when `decision.need` has something:
  - Offense: "OC suggests" with the top-3 picks, then the playbook by formation, with RUN / PASS / RPO /
    PA / SCREEN / SHOT chips.
  - Defense: front, coverage and blitz, with the DC's suggestion.
  - 4th down: Go / Punt / FG, with the suggestion. Try: Kick / Two.
  - Kickoff: Deep / Onside.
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
