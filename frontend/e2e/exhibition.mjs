// The exhibition screen (M2), on a computer (1400×900) and on a phone (375×812, touch): from the
// start page's "Exhibition game" to the setup; both teams picked with the searchable picker (the
// other side's team can't be picked), a playbook, the neutral-site switch and a seed; Play; then the
// scoreboard and line score and every tab (Box, Players with its team switch, Plays, Drives,
// Scoring); a player's page and back, which finds the game as it was left; Replay this game (the
// same seed), Play again (a new one) and Change teams. On the phone, at every step: nothing wider
// than the 375 px screen, and every tap target at least 44 px. Saves a screenshot of each step.
//
// Unless --real is given, no game is played by the server: POST /api/exhibition and GET
// /api/playbooks are answered from e2e/fixtures (sample-report.json, playbooks.json), so this runs
// whatever state the engine is in. With --real, real games are played, and a replay must give the
// very same game. Skipped, saying so, while the server's world isn't built.
// Usage: node e2e/exhibition.mjs [base url] [screenshot dir] [--real]
// (defaults: the throwaway server on :8465, and the system's temporary folder)
import { readFile } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
const real = args.includes('--real')
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const fixture = async (name) => JSON.parse(await readFile(new URL(`./fixtures/${name}`, import.meta.url), 'utf8'))
const sample = await fixture('sample-report.json')
const catalog = await fixture('playbooks.json')

// The teams the sample game is between, picked by name in the picker as a player would.
const HOME = { key: sample.home.key, option: `${sample.home.school} ${sample.home.nickname}`, search: sample.home.school }
const AWAY = { key: sample.away.key, option: `${sample.away.school} ${sample.away.nickname}`, search: sample.away.school }
const SEED = 20261202

const world = await (await fetch(new URL('/api/world', base))).json()
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping the exhibition screen")
  process.exit(0)
}
if (real) {
  // Real games need the engine: say so at once rather than time out on the page.
  const playbooks = await fetch(new URL('/api/playbooks', base))
  if (!playbooks.ok) {
    console.error(`ERRORS:\nthe server can't play games yet: GET /api/playbooks answered ${playbooks.status}: ${(await playbooks.text()).slice(0, 300)}`)
    process.exit(1)
  }
}

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const sizes = [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true],
]
for (const [size, options, phone] of sizes) {
  const browser = await chromium.launch()
  try {
    await walk(size, await browser.newContext(options), phone)
  } catch (e) {
    errors.push(e instanceof Error ? e.message : String(e))
  }
  await browser.close()
}
console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `exhibition screen OK on a computer and a phone (${real ? 'real games' : 'the sample game'}), no browser errors`)
if (errors.length) process.exit(1)

async function walk(size, context, phone) {
  const page = await context.newPage()
  const where = (step) => `${size}, ${step}`
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  // With no career loaded, the page's request for one gets a 409, as intended.
  const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
  page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(`${size}: ${m.text()}`))

  if (!real) {
    let picked = 900_000 // the seeds the stand-in server "picks"
    await page.route('**/api/playbooks', (route) => route.fulfill({ json: catalog }))
    await page.route('**/api/exhibition', (route) => {
      const body = route.request().postDataJSON()
      const neutral = !!body.neutral
      return route.fulfill({ json: { ...sample, seed: body.seed ?? picked++, neutral, key: `exh-2026-${body.away}${neutral ? 'vs' : '@'}${body.home}` } })
    })
  }

  // Screenshots of the screen as it is; the whole page's come last (shootWhole), as in Chromium a
  // full-page screenshot turns off the phone's (pointer: coarse), which the touch sizes rely on.
  const shots = []
  const shoot = async (name, fullPage = false) => {
    // Let what's moving settle first (a dialog fading in, a switch sliding over).
    await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
    const file = path.join(out, `cfbcoach-exhibition-${size}-${name}.png`)
    await page.screenshot({ path: file, fullPage })
    shots.push(file)
  }
  // On the phone: the page never scrolls sideways, and everything tappable is at least 44 px.
  const at = async (step) => {
    if (!phone) return
    const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
    check(scroll <= inner, `${where(step)}: the page is ${scroll}px wide on a ${inner}px screen`)
    const small = await page.evaluate(() =>
      [...document.querySelectorAll('button, a[href], input, select, textarea, [role="button"], [role="tab"], [role="switch"]')]
        .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
        .map((el) => [el, el.getBoundingClientRect()])
        .filter(([, box]) => box.width < 44 || box.height < 44)
        .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${Math.round(box.width)}×${Math.round(box.height)}`),
    )
    for (const problem of small) errors.push(`${where(step)}: ${problem}`)
  }
  // Play a game with ``click`` and wait for its result: what was asked and what came back.
  const play = async (click) => {
    const [response] = await Promise.all([
      page.waitForResponse((r) => new URL(r.url()).pathname === '/api/exhibition' && r.request().method() === 'POST', { timeout: 30_000 }),
      click(),
    ])
    const request = response.request().postDataJSON()
    const report = await response.json()
    if (!response.ok()) throw new Error(`${size}: POST /api/exhibition answered ${response.status()}: ${JSON.stringify(report)}`)
    await page.locator('.cc-seed-value', { hasText: new RegExp(`^${report.seed}$`) }).waitFor()
    return { request, report }
  }
  const tab = (name) => page.getByRole('radiogroup', { name: 'Game report' }).getByRole('radio', { name, exact: true })

  // The start page's way in.
  await page.goto(new URL('/', base).href)
  await page.getByRole('heading', { name: 'CFB Coach', level: 1 }).waitFor()
  await page.getByRole('region', { name: 'The world' }).getByRole('button', { name: 'Exhibition game' }).click()
  await page.waitForURL((url) => url.pathname === '/exhibition')
  await page.getByRole('heading', { name: 'Exhibition', level: 1 }).waitFor()
  const playButton = page.getByRole('button', { name: 'Play', exact: true })
  await playButton.waitFor()
  check(await playButton.isDisabled(), `${where('setup')}: Play works before any team is picked`)
  await at('setup')
  await shoot('setup')

  // The teams: searched for by name in the picker, the visitors first.
  const pickTeam = async (side, team) => {
    await page.getByRole('button', { name: new RegExp(`^${side} team`) }).click()
    const dialog = page.getByRole('dialog')
    await dialog.waitFor()
    await at(`${side.toLowerCase()} team picker`)
    if (side === 'Away') await shoot('picker')
    const search = dialog.getByRole('textbox', { name: 'Search teams' })
    if (side === 'Home') {
      // The visitors' team is in the list, but can't play itself.
      await search.fill(AWAY.search)
      const taken = dialog.getByRole('button', { name: `${AWAY.option}: already the away team` })
      await taken.waitFor()
      check(await taken.isDisabled(), `${where('home team picker')}: the away team can be picked as the home team too`)
    }
    await search.fill(team.search)
    await dialog.getByRole('button', { name: team.option, exact: true }).click()
    await dialog.waitFor({ state: 'hidden' })
    await page.getByRole('button', { name: new RegExp(`^${side} team: ${team.option}`) }).waitFor()
  }
  await pickTeam('Away', AWAY)
  await pickTeam('Home', HOME)

  // A playbook for the home offense (the other three stay the teams' own), a neutral site, a seed.
  const offense = page.getByRole('combobox', { name: 'Home offense playbook' })
  await page.waitForFunction(() => !document.querySelector('select[aria-label="Home offense playbook"]')?.disabled)
  await offense.selectOption({ index: 1 })
  const playbook = await offense.inputValue()
  check(playbook !== '', `${where('setup')}: no playbook could be picked for the home offense`)
  const neutral = page.getByRole('switch', { name: /^Neutral site/ })
  await neutral.click()
  check((await neutral.getAttribute('aria-checked')) === 'true', `${where('setup')}: the neutral-site switch didn't turn on`)
  await page.getByRole('textbox', { name: 'Seed' }).fill(String(SEED))
  check(await playButton.isEnabled(), `${where('setup')}: Play is still off with both teams picked`)
  await at('setup, filled in')
  await shoot('setup-filled')

  // Play: the game asked for, and its result.
  let game = await play(() => playButton.click())
  const asked = { home: HOME.key, away: AWAY.key, neutral: true, seed: SEED, home_offense: playbook }
  check(JSON.stringify(game.request) === JSON.stringify(asked), `${where('play')}: asked for ${JSON.stringify(game.request)}, not ${JSON.stringify(asked)}`)
  check(game.report.seed === SEED, `${where('play')}: played with seed ${game.report.seed}, not ${SEED}`)
  await checkResult(game.report, 'result')
  await shoot('result')

  // Every tab of the report.
  check((await tab('Box').getAttribute('aria-checked')) === 'true', `${where('result')}: the Box tab isn't the first shown`)
  await checkBox(game.report)
  await at('box')
  await shoot('box')

  await tab('Players').click()
  for (const side of ['away', 'home']) {
    await page.getByRole('radiogroup', { name: 'Team' }).getByRole('radio', { name: game.report[side].abbr, exact: true }).click()
    await checkPlayers(game.report, side)
    await at(`players (${side})`)
    await shoot(`players-${side}`)
  }

  await tab('Plays').click()
  await checkPlays(game.report)
  await at('plays')
  await shoot('plays')

  await tab('Drives').click()
  const driveRows = page.locator('.cc-stat-table tbody tr')
  await driveRows.first().waitFor()
  check((await driveRows.count()) === game.report.drives.length, `${where('drives')}: ${await driveRows.count()} rows for ${game.report.drives.length} drives`)
  await at('drives')
  await shoot('drives')

  await tab('Scoring').click()
  const scores = page.locator('.cc-score-row')
  await scores.first().waitFor()
  check((await scores.count()) === game.report.scoring.length, `${where('scoring')}: ${await scores.count()} rows for ${game.report.scoring.length} scores`)
  await at('scoring')
  await shoot('scoring')

  // A player's page, and back: the game is still there, on the same tab.
  await tab('Players').click()
  const side = ['home', 'away'].find((s) => Object.values(game.report.players[s]).flat().some((p) => p.id > 0))
  if (side) {
    await page.getByRole('radiogroup', { name: 'Team' }).getByRole('radio', { name: game.report[side].abbr, exact: true }).click()
    const link = page.locator('a.cc-pl').first()
    const name = (await link.locator('.cc-pl-name').innerText()).trim()
    await link.click()
    await page.waitForURL((url) => url.pathname.startsWith('/players/'))
    await page.locator('.cc-player-head, .cc-hero').first().waitFor()
    if (real) {
      const heading = (await page.getByRole('heading', { level: 2 }).first().innerText()).replace(/\s+/g, ' ').trim()
      check(heading.toLowerCase() === name.toLowerCase(), `${where('player link')}: "${name}" leads to the page of "${heading}"`)
    }
    await page.getByRole('button', { name: 'Back' }).click()
    await page.waitForURL((url) => url.pathname === '/exhibition')
    await page.locator('.cc-seed-value', { hasText: String(game.report.seed) }).waitFor()
    check((await tab('Players').getAttribute('aria-checked')) === 'true', `${where('back from a player')}: the Players tab wasn't kept`)
  }

  // Replay this game: the same seed, and with a real engine the very same game.
  const replay = await play(() => page.getByRole('button', { name: 'Replay this game' }).click())
  check(replay.request.seed === game.report.seed, `${where('replay')}: replayed with seed ${replay.request.seed}, not ${game.report.seed}`)
  check(JSON.stringify(replay.report) === JSON.stringify(game.report), `${where('replay')}: the replay isn't the same game`)

  // Play again: a new seed, picked by the server.
  const again = await play(() => page.getByRole('button', { name: 'Play again' }).click())
  check(!('seed' in again.request), `${where('play again')}: asked for seed ${again.request.seed} rather than a new one`)
  check(again.report.seed !== game.report.seed, `${where('play again')}: the same seed (${again.report.seed}) again`)
  game = again
  await checkResult(game.report, 'play again')

  // Change teams: the setup again, as it was left, with the last game a tap away.
  await page.getByRole('button', { name: 'Change teams' }).click()
  await page.getByRole('button', { name: new RegExp(`^Home team: ${HOME.option}`) }).waitFor()
  check(await page.getByRole('button', { name: new RegExp(`^Away team: ${AWAY.option}`) }).isVisible(), `${where('change teams')}: the away team wasn't kept`)
  // Swapping puts each team on the other side; swapped back for the last game.
  await page.getByRole('button', { name: 'Swap home and away' }).click()
  await page.getByRole('button', { name: new RegExp(`^Home team: ${AWAY.option}`) }).waitFor()
  await page.getByRole('button', { name: 'Swap home and away' }).click()
  await page.getByRole('button', { name: new RegExp(`^Home team: ${HOME.option}`) }).waitFor()
  await at('change teams')
  await page.getByRole('button', { name: /^Last game/ }).click()
  await page.locator('.cc-seed-value', { hasText: String(game.report.seed) }).waitFor()

  // Last, with every check done: each tab of the report as a whole page.
  for (const name of ['Box', 'Players', 'Plays', 'Drives', 'Scoring']) {
    await tab(name).click()
    await page.locator('.cc-game-tab > *').first().waitFor()
    await shoot(`${name.toLowerCase()}-whole`, true)
  }

  console.log(`${size}: ${game.report.away.abbr} ${game.report.away.score} at ${game.report.home.abbr} ${game.report.home.score} (${game.report.plays.length} plays); screenshots: ${shots.join(' ')}`)
  await context.close()

  async function checkResult(report, step) {
    const board = page.locator('.cc-scoreboard')
    const label = (await board.getAttribute('aria-label')) ?? ''
    for (const s of ['away', 'home']) {
      check(label.includes(`${report[s].school} ${report[s].score}`), `${where(step)}: the scoreboard says "${label}", not ${report[s].school} ${report[s].score}`)
      check(await board.locator(`.cc-sb-team[data-side="${s}"] .cc-sb-score`).innerText().then((t) => t.trim() === String(report[s].score)), `${where(step)}: ${s}'s score isn't ${report[s].score}`)
    }
    check((await board.locator('.cc-sb-team[data-won]').getAttribute('data-side')) === report.winner, `${where(step)}: the winner isn't marked`)
    const status = report.overtimes === 0 ? 'FINAL' : report.overtimes === 1 ? 'FINAL/OT' : `FINAL/${report.overtimes}OT`
    check((await board.locator('.cc-sb-final').innerText()).trim() === status, `${where(step)}: the scoreboard doesn't say ${status}`)
    const periods = await page.locator('.cc-linescore thead th').count()
    check(periods === 4 + report.overtimes + 2, `${where(step)}: ${periods - 2} periods in the line score for ${4 + report.overtimes}`)
    await at(step)
  }

  async function checkBox(report) {
    const box = page.locator('.cc-box-table')
    await box.waitFor()
    const row = async (label) => (await box.locator('tr', { has: page.getByRole('rowheader', { name: label, exact: true }) }).locator('td').allInnerTexts()).map((t) => t.trim())
    const yards = await row('Total yards')
    check(yards.join(' ') === `${report.team_stats.away.total_yards} ${report.team_stats.home.total_yards}`, `${where('box')}: total yards read ${yards.join(' | ')}`)
    const passing = await row('Passing (comp-att-yds)')
    const s = report.team_stats.home
    check(passing[1] === `${s.pass_comp}-${s.pass_att}-${s.pass_yds}`, `${where('box')}: the home team's passing reads ${passing[1]}`)
    const clock = await row('Possession')
    check(clock.every((t) => /^\d+:\d\d$/.test(t)), `${where('box')}: possession reads ${clock.join(' | ')}`)
    for (const label of ['First downs', 'Yards per play', 'Rushing (att-yds)', 'Passing TD-INT', 'Sacks taken (no.-yds)', '3rd down', '4th down', 'Red zone (TD-trips)', 'Penalties (no.-yds)', 'Turnovers']) {
      check((await row(label)).length === 2, `${where('box')}: no "${label}" row`)
    }
  }

  async function checkPlayers(report, side) {
    const lines = report.players[side]
    const sections = page.locator('.cc-players .cc-stat-section')
    await sections.first().waitFor()
    check((await sections.count()) === 7, `${where(`players (${side})`)}: ${await sections.count()} tables, not 7`)
    const rows = Object.values(lines).flat()
    const linked = rows.filter((p) => p.id > 0).length
    check((await page.locator('a.cc-pl').count()) === linked, `${where(`players (${side})`)}: ${await page.locator('a.cc-pl').count()} links for ${linked} lines of players with a page`)
    check((await page.locator('span.cc-pl').count()) === rows.length - linked, `${where(`players (${side})`)}: FCS players (no page) aren't plain names`)
    const hrefs = await page.locator('a.cc-pl').evaluateAll((links) => links.map((a) => a.getAttribute('href')))
    check(hrefs.every((h) => /^\/players\/[1-9]\d*$/.test(h ?? '')), `${where(`players (${side})`)}: player links ${hrefs.slice(0, 3).join(', ')}`)
    if (lines.passing.length) {
      const first = (await sections.first().locator('tbody tr').first().locator('.cc-pl-name').innerText()).trim()
      check(first === lines.passing[0].name, `${where(`players (${side})`)}: the passing table starts with ${first}, not ${lines.passing[0].name}`)
    }
    const sticky = await page.locator('.cc-stat-table .cc-sticky').first().evaluate((el) => getComputedStyle(el).position)
    check(sticky === 'sticky', `${where(`players (${side})`)}: the name column isn't pinned (${sticky})`)
  }

  async function checkPlays(report) {
    const rows = page.locator('[data-play]')
    await rows.first().waitFor()
    check((await rows.count()) === report.plays.length, `${where('plays')}: ${await rows.count()} rows for ${report.plays.length} plays`)
    let previous = [0, 0]
    const scored = report.plays.filter((p) => {
      const changed = p.home !== previous[0] || p.away !== previous[1]
      previous = [p.home, p.away]
      return changed
    }).length
    check((await page.locator('[data-play][data-scoring]').count()) === scored, `${where('plays')}: ${await page.locator('[data-play][data-scoring]').count()} scoring plays marked, not ${scored}`)
    const turnovers = report.plays.filter((p) => p.tags.includes('turnover')).length
    check((await page.locator('[data-play][data-turnover]').count()) === turnovers, `${where('plays')}: turnovers marked ${await page.locator('[data-play][data-turnover]').count()}, not ${turnovers}`)
    const periods = new Set(report.plays.map((p) => p.period)).size
    check((await page.locator('.cc-pbp-period').count()) === periods, `${where('plays')}: ${await page.locator('.cc-pbp-period').count()} periods shown, not ${periods}`)
    const first = report.plays.find((p) => p.down !== null)
    if (first) {
      const situation = (await page.locator(`[data-play="${first.n}"] .cc-play-sit`).innerText()).trim().toLowerCase()
      check(situation.includes(first.ball_on.toLowerCase()), `${where('plays')}: the first down's spot reads "${situation}", not ${first.ball_on}`)
    }
    const badges = await page.locator('[data-play] .cc-tag').count()
    check(badges === report.plays.reduce((n, p) => n + p.tags.length, 0), `${where('plays')}: ${badges} tag badges for the plays' ${report.plays.reduce((n, p) => n + p.tags.length, 0)} tags`)
  }
}
