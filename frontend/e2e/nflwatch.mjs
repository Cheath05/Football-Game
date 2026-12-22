// Watching the NFL (docs/LIVE.md, "NFL games") against the real backend, on a phone (440×900, touch)
// and a computer (1400×900). Starts a Classic career (a free slot, else slot 3), then:
// - Settings: picks the Chiefs as the favorite team; Continue's menu offers their next game and the
//   Super Bowl under "Sim to the morning of";
// - NFL → Scores: the week's best game is picked out first; no Watch until the week before the opener,
//   then one on each game of the coming game day;
// - watches the opener on the phone (side view, then from above), finishes it, goes back to the NFL;
//   the score is the one on the Scores page and its page offers Watch again, which ends the same;
// - Home: the Around the NFL card has the favorite's next game; after its game, the last result too;
// - quick results on: a quick game's page says why it can't be watched, and the favorite's game can be.
// With --bowl, sims on to the Super Bowl's morning (a whole season: minutes) and watches it.
// On the phone nothing is wider than the screen and every tap target is at least 44 px.
// Needs a throwaway server (temporary saves; it refuses :8400): run one on :8473 with
//   CFBCOACH_SAVES_DIR=$(mktemp -d) uvicorn cfbcoach.api.app:app --port 8473
// Usage: node e2e/nflwatch.mjs [base url] [screenshot dir] [--bowl]
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const [baseArg, outArg] = process.argv.slice(2).filter((a) => !a.startsWith('--'))
const base = await target(baseArg || 'http://127.0.0.1:8473')
const out = outArg || os.tmpdir()
const api = async (route, init) => {
  const response = await fetch(new URL(`/api${route}`, base), init)
  if (!response.ok) throw new Error(`${init?.method ?? 'GET'} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}
const send = (method) => (route, body) => api(route, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
const post = send('POST')
const put = send('PUT')
const today = async () => (await api('/career')).meta.career.game_date

const world = await api('/world')
if (!world.built || !world.teams_nfl) {
  console.log('the world has no NFL (cfbcoach build-world): skipping')
  process.exit(0)
}
const free = (await api('/saves')).slots.find((s) => !s.has_save) ?? { slot: 3 }
await post('/career/new', { slot: free.slot, mode: 'classic', team: 'ohio-state', coach: 'Riley Shaw' })

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []
let stage = 'starting'

async function open(size, options) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  page.on('console', (m) => m.type() === 'error' && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  return { browser, page }
}
const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
async function shoot(page, name, full = false) {
  const file = path.join(out, `nflwatch-${name}.png`)
  await settle(page)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}
/** On a phone: the page never scrolls sideways; every tap target is at least 44 px. */
async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('main button, main a[href], main input, main select, main summary, main [role="radio"], .cc-fv button')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}
const go = (page, route) => page.goto(new URL(route, base).href)

/** The live game on screen, finished from its controls; returns the final score as shown. */
async function finishGame(page, field) {
  if (field) await page.getByRole('button', { name: 'Game menu' }).click()
  await page.getByRole('button', { name: 'Finish game' }).click()
  await page.locator('.cc-live-final .cc-sb-score').first().waitFor({ timeout: 60_000 })
  return page.locator('.cc-live-final .cc-sb-score').allTextContents()
}

const phone = await open('phone', { ...devices['iPhone 13'], viewport: { width: 440, height: 900 } })
try {
  const { page } = phone
  stage = 'settings'
  await go(page, '/settings')
  await page.getByLabel('Favorite NFL team').selectOption('kansas-city-chiefs')
  await page.waitForFunction(async () => (await (await fetch('/api/nfl/favorite')).json()).team === 'kansas-city-chiefs')
  await fits(page, 'Settings')
  await page.getByLabel('Favorite NFL team').scrollIntoViewIfNeeded()
  await shoot(page, 'phone-settings')

  stage = 'too early'
  await go(page, '/nfl')
  await page.locator('.cc-gc').first().waitFor()
  check((await page.getByRole('button', { name: /^Watch / }).count()) === 0, 'a Watch button in July')
  check(/Game of the week/.test(await page.locator('.cc-gc').first().textContent()), 'the game of the week isn’t first')
  await fits(page, 'NFL scores before the season')

  stage = 'sim to the favorite'
  await page.getByRole('button', { name: 'More ways to continue' }).click()
  await page.getByRole('menuitem', { name: /Chiefs’ next game|Chiefs' next game/ }).waitFor()
  check(await page.getByRole('menuitem', { name: /Super Bowl LXI/ }).isVisible(), 'no Super Bowl in Sim to')
  await shoot(page, 'phone-sim-to')
  await page.keyboard.press('Escape')

  stage = 'the opener'
  await post('/career/advance', { to: 'date', date: '2026-09-08' })
  await go(page, '/nfl')
  const watch = page.getByRole('button', { name: /^Watch / })
  await watch.first().waitFor()
  check((await watch.count()) === 1, `${await watch.count()} games to watch on the opener's day`)
  await fits(page, 'NFL scores with a game to watch')
  await shoot(page, 'phone-scores')
  await watch.first().click()
  await page.waitForURL(/\/live\//)
  await page.locator('.cc-fv-bug').waitFor()
  await page.waitForTimeout(6000)
  await fits(page, 'the live game')
  await shoot(page, 'phone-live-side')
  await page.getByRole('button', { name: 'Game menu' }).click()
  await fits(page, 'the game menu')
  await page.getByRole('radio', { name: /overhead/ }).click()
  await page.getByRole('radio', { name: '4×' }).click()
  await page.getByRole('button', { name: 'Game menu' }).click()
  await page.waitForTimeout(5000)
  await shoot(page, 'phone-live-overhead')
  const score = await finishGame(page, true)
  await fits(page, 'the final report')
  await page.getByRole('button', { name: 'Back to the NFL' }).click()
  await page.waitForURL((url) => url.pathname === '/nfl')
  const card = page.locator('a.cc-gc').first()
  await card.waitFor()
  const shown = await card.locator('.cc-gc-score').allTextContents()
  check(shown.join() === score.join(), `the scoreboard has ${shown}, the watched game ended ${score}`)

  stage = 'watch again'
  await card.click()
  await page.getByRole('button', { name: 'Watch again' }).waitFor()
  await fits(page, 'the NFL game’s page')
  await shoot(page, 'phone-game')
  await page.getByRole('button', { name: 'Watch again' }).click()
  await page.waitForURL(/\/live\//)
  await page.locator('.cc-fv-bug').waitFor()
  const again = await finishGame(page, true)
  check(again.join() === score.join(), `watched again it ended ${again}, not ${score}`)
  await page.getByRole('button', { name: 'Back to the NFL' }).click()
  await page.waitForURL((url) => url.pathname === '/nfl')

  stage = 'quick results'
  await put('/settings/quick-results', { on: true, followed: [] })
  await post('/career/advance', { to: 'date', date: '2026-09-15' })
  const board = await api('/nfl/scoreboard?week=1')
  const mine = board.games.find((g) => [g.home.key, g.away.key].includes('kansas-city-chiefs'))
  const quick = board.games.find((g) => g.status === 'final' && g.watch === null)
  check(mine?.watch === 'again', 'the favorite’s game can’t be watched again with quick results on')
  if (!quick) errors.push('no quick result in week 1')
  else {
    await go(page, `/nfl/games/${quick.game_id}`)
    await page.getByText(/This game was a quick result/).waitFor()
    check((await page.getByRole('button', { name: 'Watch again' }).count()) === 0, 'a quick result offers Watch again')
    await fits(page, 'a quick result')
    await shoot(page, 'phone-quick')
  }

  stage = 'home'
  await go(page, '/')
  const around = page.locator('details.cc-nfl-around')
  await around.locator('summary').click()
  await around.getByText('Last game').waitFor()
  check(await around.getByText('Next game').isVisible(), 'no next game for the favorite on Home')
  await fits(page, 'Home (Around the NFL)')
  await around.scrollIntoViewIfNeeded()
  await shoot(page, 'phone-home')

  stage = 'the other NFL pages'
  for (const route of ['/nfl', '/nfl/standings', '/nfl/standings?view=power', '/nfl/playoffs', '/nfl/awards', '/teams/kansas-city-chiefs', '/leaders?league=nfl', '/calendar']) {
    await go(page, route)
    await page.waitForLoadState('networkidle')
    await fits(page, route)
    await shoot(page, `phone${route.replace(/\W+/g, '-')}`)
  }
  console.log('phone: favorite, Sim to, the opener watched and watched again, a quick result, Home: ok')
} catch (e) {
  errors.push(`phone (${stage}): ${e.message}`)
  await shoot(phone.page, 'phone-failed').catch(() => undefined)
}
await phone.browser.close()

const desk = await open('desktop', { viewport: { width: 1400, height: 900 } })
try {
  const { page } = desk
  stage = 'a full game day'
  await go(page, '/nfl') // opens on week 1, the latest with a result: the coming games are a tap away
  await page.getByRole('button', { name: /^Games to watch: Week 2/ }).click()
  await page.getByRole('button', { name: /^Watch / }).first().waitFor()
  await shoot(page, 'desktop-scores', true)
  check(!(await page.getByText(/^Los Angeles$/).count()), 'two teams are just "Los Angeles" on the Scores page')
  await page.getByRole('button', { name: /^Watch / }).first().click()
  await page.waitForURL(/\/live\//)
  await page.locator('.cc-bug').waitFor()
  await page.waitForTimeout(5000)
  await shoot(page, 'desktop-live')
  await finishGame(page, false)
  await page.getByRole('button', { name: 'Back to the NFL' }).click()
  await page.waitForURL((url) => url.pathname === '/nfl')
  if (process.argv.includes('--bowl')) {
    stage = 'the Super Bowl'
    const began = Date.now()
    for (let i = 0; i < 40 && (await today()) < '2027-02-14'; i++) await post('/career/advance', { to: 'date', date: '2027-02-14' })
    console.log(`simmed to the Super Bowl's morning in ${((Date.now() - began) / 1000).toFixed(0)} s`)
    check((await today()) === '2027-02-14', `the sim to the Super Bowl stopped on ${await today()}`)
    await go(page, '/nfl')
    await page.getByRole('button', { name: /^Games to watch: Super Bowl LXI/ }).click()
    await page.getByRole('button', { name: /^Watch / }).click()
    await page.waitForURL(/\/live\//)
    await page.locator('.cc-bug').waitFor()
    await page.waitForTimeout(6000)
    await shoot(page, 'desktop-super-bowl')
    await finishGame(page, false)
    check((await api('/nfl/playoffs?season=2026')).champion, 'the watched Super Bowl has no champion')
    await go(page, '/nfl/playoffs?season=2026')
    await page.getByText(/Super Bowl LXI champions/).waitFor()
    await shoot(page, 'desktop-champion')
  }
  console.log('desktop: ok')
} catch (e) {
  errors.push(`desktop (${stage}): ${e.message}`)
  await shoot(desk.page, 'desktop-failed').catch(() => undefined)
}
await desk.browser.close()

console.log(`screenshots:\n${shots.join('\n')}`)
if (errors.length) {
  console.error(`ERRORS:\n${errors.join('\n')}`)
  process.exit(1)
}
console.log('watching the NFL: checks passed')
