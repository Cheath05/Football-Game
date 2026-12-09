// A stand-in for the live game's server (docs/LIVE.md), for developing the viewer and for e2e/live.mjs
// while the backend's live session doesn't exist yet. It answers POST /api/live and the game's
// WebSocket inside Playwright (page.route and page.routeWebSocket), playing a scripted first half
// from e2e/fixtures/live/game.json: each `next` resolves the next snap (in highlights or scores mode,
// up to the next highlight, the skipped ones without a picture), with frames made up for the snap's
// kind and yards (runs, passes, sacks, punts, kicks); decisions for the user's side by its callers and
// "ask me" choices; timeouts; `finish`; and the end report (e2e/fixtures/sample-report.json). It can
// drop the connection once, to check the viewer reconnects and resumes from `init`.
//
// installMockLive(page, { dropAfter }) → { requests, commands }: the POST bodies and the commands seen.
import { readFile } from 'node:fs/promises'

// The clocks between snaps (docs/LIVE.md, "Clocks"): every state says where the game clock stands
// in seconds and that a 40-second play clock runs with it; the AI would snap 30 seconds in, the
// offense can't before 21.3.
const seconds = (clock) => {
  const m = /^(\d+):(\d\d)$/.exec(clock ?? '')
  return m ? Number(m[1]) * 60 + Number(m[2]) : null
}
const clocked = (state) => ({ ...state, seconds: seconds(state.clock), play_clock: 40, clock_mode: 'running', next_used: 30 })
const PLAY_CLOCK = { play_clock: 40, mode: 'running', ready_delay: 7, min_used: 21.3, used: 30 }

const fixture = async (name) => JSON.parse(await readFile(new URL(`./fixtures/${name}`, import.meta.url), 'utf8'))

export async function installMockLive(page, { dropAfter = null } = {}) {
  const game = await fixture('live/game.json')
  const pictures = await fixture('live/pictures.json') // the defense's calls drawn against Gun Trips
  const report = { ...(await fixture('sample-report.json')), commands: [] }
  const requests = []
  const commands = []
  let userSide = 'home'
  const live = {
    index: 0, // the next snap of the script
    state: structuredClone(game.start),
    mode: 'full',
    callers: { offense: 'ai', defense: 'ai' },
    ask: { fourth: true, try: true },
    call: null, // the user's call for the coming snap
    timeouts: [], // timeouts called before the coming snap
    dropped: false,
    ended: false,
  }

  await page.route('**/api/live', async (route) => {
    const body = route.request().postDataJSON()
    requests.push(body)
    if ('user_side' in body) userSide = body.user_side
    // an exhibition with a side starts with the user calling the offense (career games: the AI)
    if (body.exhibition && body.user_side) live.callers = { offense: 'user', defense: 'ai' }
    await route.fulfill({ json: { live_id: 'mock-1' } })
  })

  // A defensive call's picture (the sheet's own call): from the fixture.
  await page.route(/\/api\/live\/mock-1\/defense\?/, async (route) => {
    const q = new URL(route.request().url()).searchParams
    const picture = pictures[`${q.get('front')}/${q.get('coverage')}/${q.get('blitz')}`]
    await route.fulfill(picture ? { json: picture } : { status: 400, json: { detail: 'unknown call' } })
  })

  await page.routeWebSocket(/\/api\/live\/[^/]+\/ws$/, (ws) => {
    const send = (message) => ws.send(JSON.stringify(message))
    send({ type: 'init', live_id: 'mock-1', key: 'exh-2026-montana-state@georgia', home: game.home, away: game.away, user_side: userSide,
      callers: live.callers, ask: live.ask, mode: live.mode, roster: game.roster, state: clocked(live.state) })
    if (live.ended) send({ type: 'end', report, game_id: null })
    else sendDecision(send)
    ws.onMessage((raw) => {
      const message = JSON.parse(String(raw))
      commands.push(message)
      switch (message.type) {
        case 'next':
          next(send, ws)
          return send({ type: 'done' }) // the end of the answer to `next` (LIVE.md, Clarifications)
        case 'call':
          live.call = message
          return
        case 'choice':
          return
        case 'timeout': {
          const side = message.side
          if (live.state.timeouts[side] > 0) {
            live.state = { ...live.state, timeouts: { ...live.state.timeouts, [side]: live.state.timeouts[side] - 1 } }
            live.timeouts.push(side)
            send({ type: 'state', ...clocked(live.state) })
          } else send({ type: 'error', message: 'No timeouts left' })
          return
        }
        case 'caller':
          live.callers = { offense: message.offense, defense: message.defense }
          return
        case 'ask':
          live.ask = { fourth: message.fourth, try: message.try }
          return
        case 'mode':
          live.mode = message.mode
          return
        case 'finish':
          live.ended = true
          return send({ type: 'end', report, game_id: null })
      }
    })
  })

  /** What the user owes for the coming snap: by his callers, and his "ask me" on 4th downs and tries. */
  function need(snap) {
    if (!snap || !userSide) return []
    const play = snap.play
    const mine = play.offense === userSide
    const out = []
    if (play.kind === 'kickoff') return []
    if (play.kind === 'xp' || play.kind === 'two_point') return mine && (live.callers.offense === 'user' || live.ask.try) ? ['try'] : []
    if (mine && play.down === 4 && (live.callers.offense === 'user' || live.ask.fourth)) out.push('fourth')
    if (mine && live.callers.offense === 'user' && ['run', 'pass', 'sack', 'scramble'].includes(play.kind)) out.push('offense')
    if (!mine && live.callers.defense === 'user' && ['run', 'pass', 'sack', 'scramble'].includes(play.kind)) out.push('defense')
    return out
  }

  function decision(snap, needs) {
    const p = snap.play
    const [suggested, ...rest] = game.playbook.filter((c) => c.formation === 'gun-trips')
    const named = (front, coverage, blitz) => {
      const name = (list, key) => list.find((x) => x.key === key).name
      return { front, coverage, blitz, front_name: name(game.defense.fronts, front), coverage_name: name(game.defense.coverages, coverage), blitz_name: name(game.defense.blitzes, blitz), picture: pictures[`${front}/${coverage}/${blitz}`] }
    }
    const def = named('nickel-4-2-5', 'cover-3', 'none')
    // the DC's pick for each simple intent, and the OC's (by the plays' types)
    const defIntents = {}
    for (const key of Object.keys(pictures)) {
      const intent = pictures[key].intent
      if (!defIntents[intent]) defIntents[intent] = named(...key.split('/'))
    }
    const kinds = { RUN: ['run_inside', 'run_outside'], RPO: ['run_inside'], PASS: ['short_pass', 'medium_pass', 'deep'], PA: ['play_action'], SCREEN: ['screen'], SHOT: ['deep'] }
    const offIntents = {}
    for (const c of game.playbook) {
      const intent = (kinds[c.tag] ?? []).find((k) => !offIntents[k])
      if (intent) offIntents[intent] = c
    }
    const kind = p.kind === 'xp' ? 'try' : p.down === 4 ? 'fourth' : 'play'
    return {
      type: 'decision', snap: live.index, kind, team: p.offense, period: p.period, clock: p.clock, down: p.down, distance: p.distance, yardline: p.yardline, ball_on: p.ball_on,
      ...(kind === 'try' ? { suggested: { choice: 'kick' }, options: ['kick', 'two'] } : {}),
      ...(kind === 'fourth' ? { suggested: { choice: p.kind === 'fg' ? 'fg' : 'punt' }, options: ['go', 'punt', 'fg'] } : {}),
      offense: {
        suggested,
        top: rest.slice(0, 3),
        playbook: game.playbook.map((c) => ({ key: c.play, name: c.play_name, formation: c.formation, formation_name: c.formation_name, tags: [c.tag] })),
        intents: offIntents,
      },
      defense: { suggested: def, top: [named('nickel-4-2-5', 'cover-4', 'none'), named('nickel-4-2-5', 'cover-1', 'mike')], options: game.defense, intents: defIntents },
      need: needs,
      play_clock: kind === 'try' ? null : { ...PLAY_CLOCK, seconds: seconds(p.clock) },
    }
  }

  function sendDecision(send) {
    const snap = game.snaps[live.index]
    const needs = need(snap)
    if (needs.length) send(decision(snap, needs))
    return needs.length > 0
  }

  /** Resolve snaps for a `next`: one in full mode; up to a highlight (or a call owed) otherwise. */
  function next(send, ws) {
    if (live.ended) return
    for (;;) {
      const snap = game.snaps[live.index]
      if (!snap) {
        live.ended = true
        return send({ type: 'end', report, game_id: null })
      }
      for (const side of live.timeouts) {
        const team = side === 'home' ? game.home.school : game.away.school
        send({ type: 'play', snap: live.index, play: { ...snap.play, n: 1000 + commands.length, kind: 'timeout', text: `Timeout ${team}, clock ${snap.play.clock}.`, tags: [], call: null, yards: 0 }, anim: null, highlight: false, state: clocked(live.state) })
      }
      live.timeouts = []
      const play = structuredClone(snap.play)
      if (live.call?.offense && play.offense === userSide) {
        const called = game.playbook.find((c) => c.play === live.call.offense.play && c.formation === live.call.offense.formation)
        if (called && play.call) play.call = { ...play.call, formation: called.formation_name, play: called.play_name }
      }
      // the user's real-time call: snapped when he called it, not before the offense could line up
      const elapsed = play.offense === userSide ? live.call?.elapsed : undefined
      const used = typeof elapsed === 'number' ? Math.min(40, Math.max(PLAY_CLOCK.min_used, elapsed)) : PLAY_CLOCK.used
      live.call = null
      const scored = play.tags.includes('td') || play.kind === 'fg' || play.kind === 'xp'
      const shownNow = live.mode === 'full' || (live.mode === 'highlights' ? snap.highlight : scored)
      live.state = { ...snap.state, timeouts: live.state.timeouts }
      send({ type: 'play', snap: live.index + 1, play, anim: shownNow ? animate(play, game, live.index) : null, highlight: snap.highlight, state: clocked(live.state), tempo: 'huddle', used })
      const drive = game.drives[String(live.index)]
      if (drive) send({ type: 'drive', ...drive })
      live.index += 1
      if (dropAfter !== null && live.index === dropAfter && !live.dropped) {
        live.dropped = true
        setTimeout(() => ws.close(), 0) // before `done`: the viewer reconnects, and `init` resumes it
        return
      }
      const owed = sendDecision(send)
      if (shownNow || owed) return
      if (!game.snaps[live.index]) {
        live.ended = true
        return send({ type: 'end', report, game_id: null })
      }
    }
  }

  return { requests, commands }
}

// --- Made-up pictures: each player gets a few waypoints, joined at 10 Hz --------------------------

/** The formation: the offense in the shotgun, the defense in a nickel, around the line ``los``. */
function formation(los) {
  const o = [[26.65, los - 0.6], [24.6, los - 0.8], [28.7, los - 0.8], [22.5, los - 1], [30.8, los - 1], [33.2, los - 1.2], [29.2, los - 5], [26.65, los - 5], [4.5, los - 1], [48.8, los - 1], [40, los - 1.5]]
  const d = [[25.5, los + 1], [28, los + 1], [21.5, los + 1.2], [32, los + 1.2], [26.65, los + 5], [21, los + 5.5], [40, los + 5], [4.5, los + 7], [48.8, los + 7], [19, los + 13], [35, los + 13]]
  return [...o, ...d]
}

function animate(play, game, index) {
  const los = play.yardline
  const side = play.offense
  const ids = [...game.ids[side].slice(0, 11), ...game.ids[side === 'home' ? 'away' : 'home'].slice(11, 22)]
  const roles = ['C', 'LG', 'RG', 'LT', 'RT', 'TE', 'RB', 'QB', 'X', 'Z', 'SLOT', 'DT', 'DT', 'EDGE', 'EDGE', 'MIKE', 'WILL', 'NB', 'CB1', 'CB2', 'FS', 'SS']
  const kick = ['kickoff', 'punt', 'fg', 'xp'].includes(play.kind)
  const start = kick && play.kind === 'kickoff' ? kickoffLine(los) : formation(los)
  const end = play.kind === 'kickoff' ? Math.min(110, los + play.yards) : los + play.yards
  const paths = start.map((p) => [{ t: 0, x: p[0], y: p[1] }])
  let ball = [{ t: 0, x: 26.65, y: los, h: 0.3, c: 0 }]
  let length = 4
  const carrier = (i, t, x, y) => ball.push({ t, x, y, h: 1, c: i })
  const go = (i, t, x, y) => paths[i].push({ t, x, y })
  if (play.kind === 'run' || play.kind === 'scramble') {
    const runner = play.kind === 'run' ? 6 : 7
    length = 3 + Math.min(4, Math.abs(play.yards) * 0.12)
    carrier(7, 0.3, 26.65, los - 5)
    carrier(runner, 0.8, 27.5, los - 4)
    go(runner, 0.8, 27.5, los - 4)
    go(runner, length * 0.5, 24 + (index % 5), los + play.yards * 0.5)
    go(runner, length, 22 + (index % 7), end)
    for (let i = 0; i < 5; i++) go(i, length * 0.6, start[i][0], los + 1.5)
    for (let i = 11; i < 22; i++) go(i, length, 22 + (index % 7) + ((i % 3) - 1) * 1.5, end + 0.6 + (i % 4) * 0.4)
    ball.push({ t: length, x: 22 + (index % 7), y: end, h: 1, c: runner })
  } else if (play.kind === 'pass' || play.kind === 'sack') {
    const target = 8 + (index % 3)
    const caught = play.kind === 'pass' && !/incomplete|intercepted/.test(play.text)
    carrier(7, 0.3, 26.65, los - 5)
    go(7, 1.2, 26.65, los - 7)
    const depth = Math.max(4, play.kind === 'pass' ? (caught ? Math.min(play.yards, 25) : 14) : 10)
    go(target, 2.2, start[target][0] + (target === 8 ? 6 : -6), los + depth)
    for (let i = 17; i < 22; i++) go(i, 2.4, start[target][0] + (i - 19), los + depth + 1)
    if (play.kind === 'sack') {
      length = 3.2
      go(13, 2.6, 26, los - 7)
      go(7, 2.6, 26.65, los + play.yards)
      ball.push({ t: 2.6, x: 26.65, y: los + play.yards, h: 1, c: 7 })
      ball.push({ t: length, x: 26.65, y: los + play.yards, h: 0.4, c: 7 })
    } else {
      const air = 0.9 + depth * 0.03
      const [tx, ty] = [start[target][0] + (target === 8 ? 6 : -6), los + depth]
      ball.push({ t: 2.2, x: 26.65, y: los - 7, h: 2, c: 7 })
      ball.push({ t: 2.2 + air / 2, x: (26.65 + tx) / 2, y: (los - 7 + ty) / 2, h: 4 + depth * 0.25, c: -1 })
      ball.push({ t: 2.2 + air, x: tx, y: ty, h: caught ? 1.2 : 0.1, c: caught ? target : -1 })
      length = 2.2 + air + (caught ? Math.min(4, Math.max(0.5, (play.yards - depth) * 0.12)) : 0.4)
      if (caught) {
        go(target, 2.2 + air, tx, ty)
        go(target, length, tx + 2, Math.min(103, end))
        ball.push({ t: length, x: tx + 2, y: Math.min(103, end), h: 1, c: target })
      }
    }
  } else if (play.kind === 'punt' || play.kind === 'kickoff' || play.kind === 'fg' || play.kind === 'xp') {
    const kicker = play.kind === 'punt' ? 7 : 0
    const from = play.kind === 'kickoff' ? los : play.kind === 'punt' ? los - 14 : los - 7
    if (play.kind !== 'kickoff') go(kicker, 0.4, 26.65, from)
    const to = play.kind === 'fg' || play.kind === 'xp' ? 112 : end
    length = play.kind === 'fg' || play.kind === 'xp' ? 2.8 : 5
    ball = [{ t: 0, x: 26.65, y: play.kind === 'kickoff' ? los : los, h: 0.3, c: kicker }, { t: 1.2, x: 26.65, y: from, h: 1, c: kicker }]
    ball.push({ t: 1.2 + (length - 1.2) / 2, x: 26.65, y: (from + to) / 2, h: play.kind === 'punt' ? 22 : 14, c: -1 })
    ball.push({ t: length, x: 26.65, y: to, h: play.kind === 'fg' || play.kind === 'xp' ? 4 : 1, c: play.kind === 'fg' || play.kind === 'xp' ? -1 : 21 })
    for (let i = 0; i < 11; i++) go(i, length, start[i][0], Math.min(105, start[i][1] + (play.kind === 'kickoff' || play.kind === 'punt' ? 30 : 1)))
    if (play.kind === 'kickoff' || play.kind === 'punt') go(21, length, 26.65, to)
  }
  const frames = []
  for (let t = 0; t <= length + 1e-6; t += 0.1) {
    const b = along(ball, t)
    const row = [Number(t.toFixed(2)), b.x, b.y, b.h, b.c]
    for (const path of paths) {
      const p = along(path, t)
      row.push(p.x, p.y)
    }
    frames.push(row)
  }
  return { hz: 10, ids, roles, pre: start.flat(), frames, events: [{ t: 0, kind: 'snap' }, { t: length, kind: 'whistle' }] }
}

function kickoffLine(los) {
  const kicking = Array.from({ length: 11 }, (_, i) => [3 + i * 4.7, los - 1])
  kicking[0] = [26.65, los - 5]
  const receiving = Array.from({ length: 11 }, (_, i) => [5 + (i % 6) * 8.5, los + 12 + Math.floor(i / 6) * 10])
  receiving[10] = [26.65, Math.min(105, los + 62)]
  return [...kicking, ...receiving]
}

/** A point along timed waypoints, eased between them (holding before the first and after the last). */
function along(points, t) {
  if (t <= points[0].t) return points[0]
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1]
    const b = points[i]
    if (t <= b.t) {
      const k = (t - a.t) / Math.max(1e-6, b.t - a.t)
      const e = k * k * (3 - 2 * k)
      return { x: a.x + (b.x - a.x) * e, y: a.y + (b.y - a.y) * e, h: (a.h ?? 0) + ((b.h ?? 0) - (a.h ?? 0)) * e, c: k < 1 ? a.c ?? -1 : b.c ?? -1 }
    }
  }
  return points[points.length - 1]
}
