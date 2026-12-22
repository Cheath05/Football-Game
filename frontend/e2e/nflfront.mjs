// The NFL's front offices (docs/NFL.md, N3) against the real backend, on a computer (1400×900) and a
// phone (440×900, touch). Starts a Classic career (a free slot, else slot 3), then:
// - in July: an NFL team's page (its cap, every contract, the roster's contract column), a pro's
//   contract card, the free agents (by position), the next draft (its order isn't set yet);
// - after the season's offseason (Continue through the draft, quick results on): the transactions by
//   kind, the draft by round with its clubs and colleges, the same picks on the college Draft page;
// - in the new season: "Your former players in the NFL", a former player's page (his contract, his
//   NFL and college seasons).
// On the phone nothing is wider than the screen and every tap target is at least 44 px.
// Needs a throwaway server (temporary saves; it refuses :8400): run one on :8472 with
//   CFBCOACH_SAVES_DIR=$(mktemp -d) uvicorn cfbcoach.api.app:app --port 8472
// Usage: node e2e/nflfront.mjs [base url] [screenshot dir]
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const [baseArg, outArg] = process.argv.slice(2).filter((a) => !a.startsWith('--'))
const base = await target(baseArg || 'http://127.0.0.1:8472')
const out = outArg || os.tmpdir()
const api = async (route, init) => {
  const response = await fetch(new URL(`/api${route}`, base), init)
  if (!response.ok) throw new Error(`${init?.method ?? 'GET'} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}
const send = (method) => (route, body) => api(route, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
const [post, put] = [send('POST'), send('PUT')]

const world = await api('/world')
if (!world.built || !world.teams_nfl) {
  console.log('the world has no NFL (cfbcoach build-world): skipping')
  process.exit(0)
}
const free = (await api('/saves')).slots.find((s) => !s.has_save) ?? { slot: 3 }
await post('/career/new', { slot: free.slot, mode: 'classic', team: 'ohio-state', coach: 'Riley Shaw' })
await put('/settings/quick-results', { on: true, followed: [] })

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
  const file = path.join(out, `nflfront-${name}.png`)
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
    [...document.querySelectorAll('main button, main a[href], main input, main select, main summary, main [role="button"], main [role="radio"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small.slice(0, 8)) errors.push(`phone, ${where}: ${problem}`)
}

const go = (page, route) => page.goto(new URL(route, base).href)
const TEAM = 'kansas-city-chiefs'

async function july(page, size, phone) {
  const at = phone ? (where) => fits(page, where) : async () => {}

  stage = 'a team’s cap'
  await go(page, `/teams/${TEAM}`)
  const cap = page.getByTestId('nfl-cap')
  await cap.waitFor()
  const books = await api(`/nfl/teams/${TEAM}/books`)
  check(books.cap.room >= 0, 'the Chiefs start over the cap')
  check(await cap.getByText('Room').isVisible(), `${size}: no cap room`)
  if (!phone) check(await page.locator('.cc-roster-cols').getByText('Contract').isVisible(), `${size}: the roster has no Contract column`)
  check((await page.locator('a.cc-roster-row').getByText(/\$[\d.]+[MK] to 20\d\d/).count()) > 60, `${size}: the roster's contracts aren't shown`)
  await at('an NFL team')
  await shoot(page, `${size}-team`)
  for (const fold of await cap.locator('summary').all()) await fold.click()
  check((await cap.locator('.cc-stat-table').first().locator('tbody tr').count()) === books.players.length, `${size}: not every contract is listed`)
  await at('an NFL team’s contracts')
  await shoot(page, `${size}-contracts`)

  stage = 'a contract'
  await go(page, `/players/${books.players[0].player.id}`)
  const card = page.getByTestId('nfl-contract')
  await card.waitFor()
  check(await card.getByText('2026 cap hit').isVisible(), `${size}: the contract card has no cap hit`)
  check((await card.locator('.cc-stat-table tbody tr').count()) === books.players[0].contract.years, `${size}: the contract's seasons aren't all listed`)
  await at('a pro’s page')
  await shoot(page, `${size}-contract`, !phone)

  stage = 'free agents'
  await go(page, '/nfl/free-agents')
  await page.getByRole('heading', { name: 'NFL free agents' }).waitFor()
  await page.locator('.cc-honours-list li').first().waitFor()
  await at('free agents')
  await shoot(page, `${size}-free-agents`)
  const position = (await api('/nfl/free-agents')).players[0].player.position
  await page.getByLabel('Position').selectOption(position)
  await page.waitForURL((url) => url.searchParams.get('position') === position)

  stage = 'the next draft'
  await page.getByRole('navigation', { name: 'NFL pages' }).getByRole('link', { name: 'Draft' }).click()
  await page.getByText(/Its order is set when free agency opens/).waitFor()
  await at('the next draft')
  console.log(`${size}: the cap, contracts, free agents: ok`)
}

async function spring(page, size, phone) {
  const at = phone ? (where) => fits(page, where) : async () => {}

  stage = 'transactions'
  await go(page, '/nfl/transactions')
  await page.getByRole('heading', { name: 'NFL transactions' }).waitFor()
  await page.locator('.cc-moves li').first().waitFor()
  await at('transactions')
  await shoot(page, `${size}-transactions`)
  await page.getByLabel('Moves', { exact: true }).selectOption('trades')
  await page.waitForURL((url) => url.searchParams.get('group') === 'trades')
  await page.locator('.cc-nfl-trade').first().waitFor()
  await at('trades')
  await shoot(page, `${size}-trades`)
  await page.getByLabel('Moves', { exact: true }).selectOption('retirements')
  await page.waitForURL((url) => url.searchParams.get('group') === 'retirements')
  await page.locator('.cc-moves li[data-kind="retired"]').first().waitFor()

  stage = 'the draft'
  await go(page, '/nfl/draft')
  await page.getByRole('heading', { name: '2027 NFL Draft' }).waitFor()
  check((await page.locator('.cc-nfl-pick').count()) === 32, `${size}: the first round hasn't 32 picks`)
  const drafted = await api('/nfl/draft?year=2027')
  const first = drafted.rounds[0].picks[0]
  check(await page.getByRole('link', { name: new RegExp(first.player.name) }).isVisible(), `${size}: the first pick isn't shown`)
  await at('the draft')
  await shoot(page, `${size}-draft`)
  await page.getByRole('radio', { name: 'Rd 7' }).click()
  await page.waitForURL((url) => url.searchParams.get('round') === '7')
  await go(page, '/draft?year=2027')
  await page.getByText(new RegExp(`Round 1, pick 1 · ${first.team.school} ${first.team.nickname}`)).first().waitFor()
  await at('the college Draft page')
  await shoot(page, `${size}-college-draft`)
  console.log(`${size}: transactions, trades, the draft in both leagues: ok`)
}

async function nextSeason(page, size, phone) {
  const at = phone ? (where) => fits(page, where) : async () => {}
  stage = 'former players'
  const former = (await api('/nfl/former')).players.filter((p) => p.yours)
  check(former.length > 0, 'nobody from Ohio State turned pro')
  await go(page, '/nfl/former')
  await page.getByRole('heading', { name: 'Your former players in the NFL' }).waitFor()
  await page.getByRole('list', { name: 'You coached them' }).getByRole('link').first().waitFor()
  await at('former players')
  await shoot(page, `${size}-former`)
  await page.getByRole('list', { name: 'You coached them' }).getByRole('link').first().click()
  await page.getByTestId('nfl-contract').waitFor()
  check(await page.getByRole('heading', { name: 'NFL seasons' }).isVisible(), `${size}: a rookie's page has no NFL seasons`)
  check(await page.getByText('College seasons').first().isVisible(), `${size}: a rookie's page lost his college seasons`)
  check(await page.getByTestId('player-college').isVisible(), `${size}: a rookie's page has no college`)
  await at('a former player')
  await shoot(page, `${size}-rookie`, !phone)
  console.log(`${size}: former players: ok`)
}

async function both(walk) {
  const desk = await open('desktop', { viewport: { width: 1400, height: 900 } })
  try {
    await walk(desk.page, 'desktop', false)
  } catch (e) {
    errors.push(`desktop (${stage}): ${e.message}`)
    await shoot(desk.page, 'desktop-failed').catch(() => undefined)
  } finally {
    await desk.browser.close()
  }
  const phone = await open('phone', { ...devices['iPhone 13'], viewport: { width: 440, height: 900 } })
  try {
    await walk(phone.page, 'phone', true)
  } catch (e) {
    errors.push(`phone (${stage}): ${e.message}`)
    await shoot(phone.page, 'phone-failed').catch(() => undefined)
  } finally {
    await phone.browser.close()
  }
}

await both(july)

let started = Date.now()
await post('/career/advance', { to: 'season_end' })
for (let i = 0; i < 20 && !(await api('/nfl/draft')).held; i++) await post('/career/advance', { to: 'week' })
console.log(`simmed to the draft in ${((Date.now() - started) / 1000).toFixed(1)} s`)
check((await api('/nfl/draft')).held, 'no draft after the offseason’s Continue')
await both(spring)

started = Date.now()
await post('/career/advance', { to: 'next_season' })
console.log(`the new season in ${((Date.now() - started) / 1000).toFixed(1)} s`)
await both(nextSeason)

console.log(`screenshots:\n${shots.join('\n')}`)
if (errors.length) {
  console.error(`ERRORS:\n${errors.join('\n')}`)
  process.exit(1)
}
console.log('NFL front office checks passed')
